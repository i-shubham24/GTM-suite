"""Platform support tests: new alert-email platforms, live feeds, the Upwork API, scan sources, platform status.

Every real HTTP call is blocked (conftest); feeds are driven by fake clients that answer by URL.
Sample emails in tests/jobs/fixtures/emails are hand-written, not real platform emails.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jobs_helpers import CID, OTHER, alert_messages
from sqlalchemy.orm import Session

from core.db.models import ConnectionRecord, FindRecord, OpportunityRecord
from core.integrations.gmail_client import PracticeGmailClient
from pillars.jobs import email_alerts as ea

EMAILS = Path(__file__).parent / "fixtures" / "emails"


@pytest.fixture(scope="module")
def mailbox() -> PracticeGmailClient:
    return PracticeGmailClient(EMAILS)


def _parse(mailbox: PracticeGmailClient, name: str) -> ea.ParsedAlert:
    return ea.parse_gmail_message(mailbox.get_message(name))


# ---------------------------------------------------------------------------- fake HTTP


class _Resp:
    def __init__(self, data: Any, status: int = 200) -> None:
        self._data, self.status_code = data, status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._data


def fake_client(routes: dict[str, Any], calls: list[dict[str, Any]] | None = None) -> type:
    """An httpx.Client stand-in answering GET/POST by URL prefix; records every call."""
    log = calls if calls is not None else []

    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            self.headers = dict(k.get("headers") or {})

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def _answer(self, method: str, url: str, **kw: Any) -> _Resp:
            log.append({"method": method, "url": url, "headers": self.headers, **kw})
            for prefix, data in routes.items():
                if url.startswith(prefix):
                    return data(kw) if callable(data) else _Resp(data)
            raise AssertionError(f"Unexpected URL {url}")

        def get(self, url: str, params: Any = None) -> _Resp:
            return self._answer("GET", url, params=params)

        def post(self, url: str, json: Any = None) -> _Resp:
            return self._answer("POST", url, json=json)

    return _Client


def _set_real(db: Session, service: str, cid: str = CID, healthy: bool = True, config: dict[str, Any] | None = None) -> None:
    """Mark a connection Real with a fresh passed live check (what 'Real' + 'Check' does in Connections)."""
    from core.connectors.registry import sync_client_connections, utcnow

    sync_client_connections(db, cid)
    row = db.query(ConnectionRecord).filter_by(client_id=cid, service=service).one()
    row.mode = "real"
    row.config_json = config or {}
    row.health_status = "healthy" if healthy else "error"
    row.health_detail = "live test passed" if healthy else "live test failed"
    row.last_live_ok_at = utcnow() if healthy else None
    row.last_checked_at = utcnow()
    db.flush()


REMOTIVE_JOBS = {"jobs": [
    {"id": 101, "url": "https://remotive.com/remote-jobs/software-dev/shopify-contract-101", "title": "Shopify developer (contract)",
     "company_name": "Acme", "job_type": "contract", "publication_date": "2026-12-30T10:00:00", "candidate_required_location": "USA",
     "salary": "$60-$80/hr", "tags": ["shopify", "liquid"], "description": "<p>Contract Shopify theme work and monthly <b>maintenance</b>.</p>"},
    {"id": 102, "url": "https://remotive.com/remote-jobs/software-dev/backend-102", "title": "Senior Backend Engineer",
     "company_name": "Beta", "job_type": "full_time", "publication_date": "2026-12-30T11:00:00", "candidate_required_location": "Worldwide",
     "salary": "", "tags": ["shopify"], "description": "<p>Full-time role with benefits.</p>"},
    # Remotive's loose search returns unrelated roles: this one never mentions the query and is dropped.
    {"id": 103, "url": "https://remotive.com/remote-jobs/customer-service/csr-103", "title": "Customer Service Representative",
     "company_name": "Gamma", "job_type": "contract", "publication_date": "2026-12-30T12:00:00", "candidate_required_location": "USA",
     "salary": "$14 - $20/hour", "tags": ["support"], "description": "<p>Answer customer chats.</p>"},
]}
HN_STORIES = {"hits": [
    {"objectID": "4200", "title": "Ask HN: Who wants to be hired? (January 2027)"},
    {"objectID": "4100", "title": "Ask HN: Who is hiring? (January 2027)"},
]}
HN_COMMENTS = {"hits": [
    {"objectID": "4101", "parent_id": 4100, "created_at": "2027-01-01T12:00:00Z",
     "comment_text": "Gamma Labs | Shopify contractor | REMOTE | Contract<p>We need a Shopify speed expert for 3 months, then monthly support."},
    {"objectID": "4102", "parent_id": 4100, "created_at": "2027-01-01T12:05:00Z",
     "comment_text": "Delta | Staff Engineer | NYC | Full-time<p>Onsite full-time role working on shopify integrations."},
    {"objectID": "4103", "parent_id": 4101, "created_at": "2027-01-01T12:10:00Z",
     "comment_text": "Is this shopify role open to agencies? (a reply, not a job)"},
    {"objectID": "4104", "parent_id": 4100, "created_at": "2027-01-01T12:20:00Z",
     "comment_text": "Epsilon | Rust developer | Remote | Contract<p>Embedded Rust firmware."},
    # Seen on the live thread: a job seeker, a closed role, and a role that names no type (usually full-time on HN).
    {"objectID": "4105", "parent_id": 4100, "created_at": "2027-01-01T12:30:00Z",
     "comment_text": "Hi there, I&#x27;m a Senior Shopify dev looking for contract work<p>Email me."},
    {"objectID": "4106", "parent_id": 4100, "created_at": "2027-01-01T12:40:00Z",
     "comment_text": "APPLICATIONS CLOSED<p>Zeta | Shopify contractor | Remote"},
    {"objectID": "4107", "parent_id": 4100, "created_at": "2027-01-01T12:50:00Z",
     "comment_text": "Eta | Shopify engineer | SF onsite<p>Great team."},
]}


def job_board_routes() -> dict[str, Any]:
    return {
        "https://remotive.com/api/remote-jobs": REMOTIVE_JOBS,
        "https://hn.algolia.com/api/v1/search_by_date": HN_STORIES,
        "https://hn.algolia.com/api/v1/search": HN_COMMENTS,
    }


UPWORK_NODE = {
    "id": "1777", "title": "Next.js site with monthly maintenance", "description": "US startup needs a Next.js rebuild and an AMC.",
    "ciphertext": "~01ABCDEF1234567890", "createdDateTime": "2027-01-01T09:00:00Z", "engagement": "Less than 30 hrs/week",
    "amount": {"rawValue": "2500", "currency": "USD"}, "hourlyBudgetMin": None, "hourlyBudgetMax": None,
    "skills": [{"name": "Next.js"}, {"name": "React"}], "totalApplicants": 7,
    "client": {"location": {"country": "United States"}, "verificationStatus": "VERIFIED", "totalHires": 12},
}


# ---------------------------------------------------------------------------- email alerts: new platforms


def test_platform_table_drives_detection() -> None:
    assert {"upwork", "fiverr", "peopleperhour", "contra", "wellfound"} <= set(ea.EMAIL_PLATFORMS)
    assert ea.detect_platform("PeoplePerHour <noreply@mail.peopleperhour.com>", "", "", "") == "peopleperhour"
    assert ea.detect_platform("Wellfound <jobs@angel.co>", "", "", "") == "wellfound"
    assert ea.detect_platform("someone@example.test", "hi", "no links here", "") is None
    # Upwork / Fiverr behaviour is unchanged.
    assert ea.detect_platform("x@upwork.com", "", "", "") == "upwork"
    assert ea.classify_link("https://www.upwork.com/jobs/~01aa11bb22cc33dd44").platform == "upwork"


def test_peopleperhour_alert(mailbox: PracticeGmailClient) -> None:
    res = _parse(mailbox, "pph_alert")
    assert res.platform == "peopleperhour" and res.kind == "peopleperhour_job_alert" and res.strategy == "html_links"
    first, second = res.jobs
    assert first["title"] == "WordPress site speed fix and monthly care plan"
    assert first["url"].startswith("https://www.peopleperhour.com/freelance-jobs/") and "utm_" not in first["url"]
    assert first["budget_max"] == 400 and first["client_region"] == "United Kingdom"
    assert first["channel_label"] == "PeoplePerHour project alert (email)" and first["job_type"] == "contract"
    assert second["title"] == "Data entry from PDF invoices"
    # The "Send proposal" link to the same job collapses into one job.
    assert len({j["external_id"] for j in res.jobs}) == 2
    text_only = ea.parse_alert_email(subject="New projects matching your skills", from_addr="noreply@peopleperhour.com",
                                     text_body=mailbox.get_message("pph_alert").text_body)
    assert [j["external_id"] for j in text_only.jobs] == [j["external_id"] for j in res.jobs]


def test_contra_and_wellfound_alerts(mailbox: PracticeGmailClient) -> None:
    contra = _parse(mailbox, "contra_opportunity")
    assert contra.kind == "contra_job_alert" and [j["title"] for j in contra.jobs] == [
        "Next.js landing page for a fintech startup", "Logo illustration for a bakery",
    ]
    assert contra.jobs[0]["budget_min"] == 2000 and contra.jobs[0]["budget_max"] == 3500
    wf = _parse(mailbox, "wellfound_alert")
    assert wf.kind == "wellfound_job_alert"
    by_title = {j["title"]: j for j in wf.jobs}
    assert by_title["Contract Shopify developer (3 months)"]["job_type"] == "contract"
    assert by_title["Senior Backend Engineer"]["job_type"] == "full_time"


@pytest.mark.parametrize("name", ["pph_payment", "contra_payment", "wellfound_application"])
def test_non_job_emails_are_ignored(mailbox: PracticeGmailClient, name: str) -> None:
    res = _parse(mailbox, name)
    assert res.kind == "not_a_job_alert" and res.jobs == []


def test_forwarded_alert_detected_by_its_links(mailbox: PracticeGmailClient) -> None:
    res = _parse(mailbox, "forwarded_pph_alert")
    assert res.platform == "peopleperhour" and len(res.jobs) == 1
    assert res.jobs[0]["title"] == "Shopify theme fixes with monthly support"
    assert ea.to_job_listing(res.jobs[0]).platform == "peopleperhour"


def test_new_platform_alerts_ingest_score_and_trap(db: Session, mailbox: PracticeGmailClient) -> None:
    from pillars.jobs.jobs_flow.sources import ingest_alert_messages

    names = ["pph_alert", "contra_opportunity", "wellfound_alert", "pph_payment"]
    out = ingest_alert_messages(db, CID, [mailbox.get_message(n) for n in names], prefer_real_ai=False)
    db.commit()
    c = out["counts"]
    assert (c["emails"], c["job_emails"], c["ignored_emails"]) == (4, 3, 1)
    assert (c["peopleperhour"], c["contra"], c["wellfound"]) == (2, 2, 2) and c["new_finds"] == 6
    finds = {f.title: f for f in db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all()}
    opp = {t: db.query(OpportunityRecord).filter_by(find_id=f.id).one() for t, f in finds.items()}
    # Traps are capped at 3 by rule: clerical data entry, out-of-scope illustration, full-time employment.
    assert opp["Data entry from PDF invoices"].score <= 3
    assert opp["Logo illustration for a bakery"].score <= 3
    assert opp["Senior Backend Engineer"].score <= 3
    assert finds["WordPress site speed fix and monthly care plan"].raw_json["platform_label"] == "PeoplePerHour"
    assert finds["Contract Shopify developer (3 months)"].raw_json["platform_label"] == "Job board (Wellfound)"
    assert finds["Next.js landing page for a fintech startup"].raw_json["source"] == "contra_alert_email"
    # Client isolation: the other client sees none of it.
    assert db.query(FindRecord).filter_by(client_id=OTHER, pillar="jobs").count() == 0


def test_practice_alert_button_covers_every_email_platform(db: Session) -> None:
    from pillars.jobs.jobs_flow.sources import ingest_practice_alerts

    ids = {m["id"].split("-")[1] for m in alert_messages()}
    assert {"upwork", "fiverr", "peopleperhour", "contra", "wellfound"} <= ids
    out = ingest_practice_alerts(db, CID, prefer_real_ai=False)
    assert all(out["counts"][p] >= 1 for p in ("upwork", "fiverr", "peopleperhour", "contra", "wellfound"))
    assert all(f.origin == "sample" for f in db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all())


# ---------------------------------------------------------------------------- feeds


def test_feed_normalisers() -> None:
    from pillars.jobs.jobs_flow import feeds

    r = feeds.normalise_remotive(REMOTIVE_JOBS["jobs"][0])
    assert r["platform"] == "remotive" and r["job_type"] == "contract" and r["external_id"] == "remotive-101"
    assert "<" not in r["body"] and "maintenance" in r["body"] and r["title"] == "Shopify developer (contract) at Acme"
    assert feeds.normalise_remotive(REMOTIVE_JOBS["jobs"][1])["job_type"] == "full_time"
    h = feeds.normalise_hn(HN_COMMENTS["hits"][0])
    assert h["platform"] == "hn" and h["job_type"] == "contract" and h["client_region"] == "Remote"
    assert h["url"] == "https://news.ycombinator.com/item?id=4101"
    assert feeds.normalise_hn(HN_COMMENTS["hits"][1])["job_type"] == "full_time"
    # The header line wins: "Full-Time" in the header is full-time even if "contract" appears later.
    assert feeds.hn_job_type("Acme | Engineer | Full-Time | REMOTE\nWe serve contract clients") == "full_time"
    assert feeds.hn_job_type("Acme | Engineer (full-time or fractional) | REMOTE") == "contract"
    assert feeds.hn_job_type("Acme | Engineer | SF") == "unspecified" and "unspecified" not in feeds.TAKEABLE_TYPES
    # Job seekers who post in the hiring thread (formats seen on the live thread) are not jobs.
    for seeker in (
        "SEEKING WORK | Remote (CET) | Async-first\nPython, data engineering",
        "Location: Abuja, Nigeria (UTC+1)\nRemote: Yes\nWilling to relocate: Yes\nTechnologies: React",
        "Hi James,\nI came across your Hacker News post and was interested.",
        "Hi there, I'm a Senior React dev",
    ):
        assert not feeds.is_hn_job_post(seeker), seeker
    assert feeds.is_hn_job_post("Acme | Shopify contractor | Remote | Contract\nHi! We need help; I'm the CTO.")
    u = feeds.normalise_upwork_node(UPWORK_NODE)
    assert u["platform"] == "upwork" and u["budget_type"] == "fixed" and u["budget_max"] == 2500
    assert u["client_payment_verified"] is True and u["client_hires"] == 12 and u["client_region"] == "United States"
    # Same job id as the alert-email parser would give it, so API + email never double-count.
    link = ea.classify_link("https://www.upwork.com/jobs/Next-js-site_~01ABCDEF1234567890/?referrer_url_path=x")
    assert u["external_id"] == ea.stable_id("upwork", link.key)


def test_job_boards_practice_until_switched_to_real(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.jobs.jobs_flow import sources

    jobs, mode, warnings = sources.fetch_job_boards(db, CID)
    assert mode == "practice" and all(j["origin"] == "sample" for j in jobs) and "Real" in warnings[0]

    _set_real(db, "job_boards")
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(sources, "HttpClient", fake_client(job_board_routes(), calls))
    monkeypatch.setattr(sources, "default_queries", lambda _cid: ["shopify"])
    jobs, mode, warnings = sources.fetch_job_boards(db, CID)
    assert mode == "real"
    ids = {j["external_id"] for j in jobs}
    # Contract-only: full-time Remotive + HN roles dropped; the HN reply and the non-matching Rust post are not jobs.
    assert ids == {"remotive-101", "hn-4101"}
    assert any("left out" in w for w in warnings)
    assert any(c["url"].endswith("/search") and c["params"]["tags"] == "comment,story_4100" for c in calls)

    from pillars.jobs.jobs_flow.common import save_settings

    save_settings(db, CID, {"job_board_contract_only": False})
    jobs, _, _ = sources.fetch_job_boards(db, CID)
    ids = {j["external_id"] for j in jobs}
    assert {"remotive-102", "hn-4102", "hn-4107"} <= ids and "remotive-103" not in ids
    # Seekers and closed roles are never jobs, whatever the filter says.
    assert not ids & {"hn-4105", "hn-4106"}


def test_job_board_feed_failure_is_a_warning_not_a_crash(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.jobs.jobs_flow import sources

    _set_real(db, "job_boards")
    routes = job_board_routes()
    routes["https://remotive.com/api/remote-jobs"] = lambda kw: _Resp({}, 503)
    monkeypatch.setattr(sources, "HttpClient", fake_client(routes))
    monkeypatch.setattr(sources, "default_queries", lambda _cid: ["shopify"])
    jobs, mode, warnings = sources.fetch_job_boards(db, CID)
    assert mode == "real" and [j["external_id"] for j in jobs] == ["hn-4101"]
    assert any(w.startswith("Remotive failed") for w in warnings)


def test_freelancer_public_search_without_token(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.jobs.jobs_flow import sources

    _set_real(db, "freelancer")  # Real, no token saved
    calls: list[dict[str, Any]] = []
    project = {"id": 9001, "owner_id": None, "title": "Fix WordPress speed", "description": "Slow site, monthly care wanted.",
               "seo_url": "wordpress/fix-9001", "type": "fixed", "budget": {"minimum": 300, "maximum": 600}, "currency": {"code": "USD"}}
    monkeypatch.setattr(sources, "HttpClient", fake_client({"https://www.freelancer.com/api/": {"result": {"projects": [project], "users": {}}}}, calls))
    monkeypatch.setattr(sources, "default_queries", lambda _cid: ["wordpress"])
    backend = sources.resolve_freelancer(db, CID)
    assert backend.mode == "real" and backend.token == "" and "public search" in backend.detail
    jobs, mode, warnings = sources.fetch_freelancer(db, CID)
    assert mode == "real" and [j["external_id"] for j in jobs] == ["fl-9001"]
    assert "freelancer-oauth-v1" not in calls[0]["headers"]
    assert any("Add a token" in w for w in warnings)


def test_upwork_api_off_until_key_then_live(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.jobs.jobs_flow import sources

    assert sources.fetch_upwork_api(db, CID) == ([], "off", [])
    _set_real(db, "upwork_api", config={"UPWORK_API_ACCESS_TOKEN": "tok-up"})
    calls: list[dict[str, Any]] = []
    body = {"data": {"marketplaceJobPostingsSearch": {"edges": [{"node": UPWORK_NODE}]}}}
    monkeypatch.setattr(sources, "HttpClient", fake_client({"https://api.upwork.com/graphql": body}, calls))
    monkeypatch.setattr(sources, "default_queries", lambda _cid: ["nextjs"])
    jobs, mode, warnings = sources.fetch_upwork_api(db, CID)
    assert mode == "real" and len(jobs) == 1 and warnings == []
    assert calls[0]["headers"]["Authorization"] == "Bearer tok-up"
    assert calls[0]["json"]["variables"]["filter"]["searchExpression_eq"] == "nextjs"

    errors = {"errors": [{"message": "Field 'engagement' not found"}]}
    monkeypatch.setattr(sources, "HttpClient", fake_client({"https://api.upwork.com/graphql": errors}))
    jobs, mode, warnings = sources.fetch_upwork_api(db, CID)
    assert jobs == [] and "Field 'engagement' not found" in warnings[0]


# ---------------------------------------------------------------------------- scan sources + settings


def test_scan_runs_every_switched_on_source(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.jobs.jobs_flow import sources
    from pillars.jobs.jobs_flow.common import get_settings, save_settings

    assert get_settings(db, CID)["sources"] == {"freelancer": True, "job_boards": True, "upwork_api": True}
    out = sources.run_job_scan(db, CID, prefer_real_ai=False)
    c = out["counts"]
    assert (c["freelancer_mode"], c["job_board_mode"], c["upwork_api_mode"]) == ("practice", "practice", "off")

    save_settings(db, CID, {"sources": {"freelancer": False}})
    c = sources.run_job_scan(db, CID, prefer_real_ai=False)["counts"]
    assert c["freelancer_mode"] == "off" and "freelancer_found" not in c and c["job_board_mode"] == "practice"
    c = sources.run_job_scan(db, CID, sources=["job_boards"], prefer_real_ai=False)["counts"]
    assert c["job_board_mode"] == "practice" and c["upwork_api_mode"] == "off"
    with pytest.raises(ValueError, match="Unknown job source"):
        save_settings(db, CID, {"sources": {"linkedin_scraper": True}})


# ---------------------------------------------------------------------------- connectors


def test_connector_catalog_and_health(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    import core.connectors.live_health as lh
    from core.connectors.real import FreelancerRealConnector, JobBoardsRealConnector, UpworkApiRealConnector
    from core.connectors.registry import CATALOG_BY_SERVICE, list_client_connections

    assert {"job_boards", "upwork_api"} <= set(CATALOG_BY_SERVICE)
    conns = {c["service"]: c for c in list_client_connections(db, CID)}
    assert conns["freelancer"]["mode"] == "practice" and conns["freelancer"]["optional_env_vars"] == ["FREELANCER_OAUTH_TOKEN"]
    assert conns["job_boards"]["requires_env_vars"] == []

    calls: list[dict[str, Any]] = []

    class _Probe:
        def __init__(self, *a: Any, **k: Any) -> None: ...
        def __enter__(self) -> _Probe:
            return self
        def __exit__(self, *a: Any) -> None: ...
        def request(self, method: str, url: str, **kw: Any) -> _Resp:
            calls.append({"method": method, "url": url, **kw})
            if "graphql" in url:
                return _Resp({"data": {"user": {"id": "u1"}}})
            return _Resp({"ok": True})

    monkeypatch.setattr(lh, "_HttpClient", _Probe)
    fl = FreelancerRealConnector("").health()
    assert fl.healthy and "no token" in fl.detail and "projects/active" in calls[-1]["url"]
    assert JobBoardsRealConnector().health().healthy
    assert UpworkApiRealConnector("").health().status == "not_configured"
    up = UpworkApiRealConnector("tok").health()
    assert up.healthy and calls[-1]["headers"]["Authorization"] == "Bearer tok"
    for conn in (FreelancerRealConnector(""), JobBoardsRealConnector(), UpworkApiRealConnector("tok")):
        assert conn.send(client_id=CID, payload={}).send_mode == "manual"


def test_toggle_job_boards_to_real_uses_live_check(db: Session) -> None:
    from core.connectors.factory import resolve_connector
    from core.connectors.real import JobBoardsRealConnector
    from core.connectors.registry import toggle_connection_mode

    res = toggle_connection_mode(db, client_id=CID, service="job_boards", mode="real")
    assert res["healthy"] and res["health_status"] == "healthy"
    assert isinstance(resolve_connector(db, CID, "job_boards"), JobBoardsRealConnector)
    # Per-client: the other client is still in practice.
    assert not isinstance(resolve_connector(db, OTHER, "job_boards"), JobBoardsRealConnector)


# ---------------------------------------------------------------------------- platform status


def test_platform_status_moves_from_practice_to_live(db: Session) -> None:
    from core.connectors.registry import utcnow
    from core.workflow.engine import WorkflowEngine
    from pillars.jobs.jobs_flow.common import save_settings
    from pillars.jobs.jobs_flow.platforms import PLATFORMS, platform_status

    def status() -> dict[str, dict[str, Any]]:
        return {p["key"]: p for p in platform_status(db, CID)}

    s = status()
    assert len(s) == len(PLATFORMS) and {"freelancer", "upwork", "peopleperhour", "contra", "wellfound", "designrush"} <= set(s)
    assert s["remotive"]["status"] == "practice" and "no account needed" in s["remotive"]["next_steps"][0]
    assert s["upwork"]["status"] == "practice" and any("Gmail" in n for n in s["upwork"]["next_steps"])
    assert s["toptal"]["status"] == "needs_setup" and s["toptal"]["profile"]["status"] == "not_started"
    assert all(p["can"] and p["cannot"] and p["alternative"] and p["setup"] for p in s.values())

    _set_real(db, "job_boards")
    assert status()["remotive"]["status"] == "ready"
    WorkflowEngine(db, CID).ingest_find(pillar="jobs", platform="remotive", external_id="remotive-1", url="", title="t", body="b", origin="live", raw_json={})
    db.flush()
    s = status()
    assert s["remotive"]["status"] == "live" and s["remotive"]["live_jobs_recent"] == 1 and s["hn"]["status"] == "ready"
    # Old live jobs do not count as live.
    later = {p["key"]: p for p in platform_status(db, CID, now=utcnow() + timedelta(days=30))}
    assert later["remotive"]["status"] == "ready"

    save_settings(db, CID, {"sources": {"job_boards": False}})
    assert status()["hn"]["status"] == "off"

    _set_real(db, "gmail")
    s = status()
    assert s["peopleperhour"]["status"] == "ready" and any("first alert" in n for n in s["peopleperhour"]["next_steps"])


def test_profile_only_platform_status_follows_the_profile(db: Session) -> None:
    from pillars.jobs.jobs_flow.platforms import platform_status
    from pillars.jobs.jobs_flow.profiles import approve_profile, draft_profile, mark_pasted

    def clutch() -> str:
        return next(p for p in platform_status(db, CID) if p["key"] == "clutch")["status"]

    draft_profile(db, CID, "clutch", prefer_real=False)
    assert clutch() == "needs_setup"
    approve_profile(db, CID, "clutch")
    assert clutch() == "ready"
    mark_pasted(db, CID, "clutch")
    assert clutch() == "live"


@pytest.mark.parametrize("platform", ["peopleperhour", "contra", "designrush"])
def test_new_profile_drafts_fit_their_limits(db: Session, platform: str) -> None:
    from pillars.jobs.jobs_flow.profiles import PLATFORM_SPECS, draft_profile

    prof = draft_profile(db, CID, platform, prefer_real=False)
    assert prof["violations"] == [] and prof["status"] == "draft" and "estimate" in prof["limit_note"]
    for fs in PLATFORM_SPECS[platform]["fields"]:
        assert prof["counts"][fs["key"]] <= fs["limit"]
        assert prof["fields"][fs["key"]]


# ---------------------------------------------------------------------------- API


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    from core.db.connection import get_db
    from dashboard.api.routes.jobs_v2 import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c


def test_platforms_and_settings_routes(client: TestClient) -> None:
    from pillars.jobs.jobs_flow.platforms import PLATFORMS

    body = client.get(f"/api/jobs/platforms?client_id={CID}").json()
    assert len(body["platforms"]) == len(PLATFORMS) and sum(body["totals"].values()) == len(PLATFORMS)
    assert client.get("/api/jobs/platforms").status_code == 400
    put = client.put(f"/api/jobs/settings?client_id={CID}", json={"sources": {"upwork_api": False}, "job_board_limit": 500})
    assert put.status_code == 200 and put.json()["sources"]["upwork_api"] is False and put.json()["job_board_limit"] == 100
    assert client.put(f"/api/jobs/settings?client_id={CID}", json={"sources": {"nope": True}}).status_code == 400
    run = client.post(f"/api/jobs/scan?client_id={CID}", json={"sources": ["freelancer"]}).json()
    assert run["counts"]["freelancer_mode"] == "practice" and run["counts"]["job_board_mode"] == "off"
    over = client.get(f"/api/jobs/overview?client_id={CID}").json()
    assert over["sources"]["job_boards"]["mode"] == "practice" and over["sources"]["upwork_api"]["mode"] == "off"
    assert "PeoplePerHour" in over["sources"]["upwork_fiverr_alerts"]["detail"]
