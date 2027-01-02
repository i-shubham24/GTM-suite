"""Job trap scoring, source labelling, dedupe and Upwork/Fiverr alert ingest."""

from __future__ import annotations

import pytest
from jobs_helpers import CID, OTHER, UPWORK_FIVERR, alert_messages, scanned
from sqlalchemy.orm import Session

from core.db.models import FindRecord, OpportunityRecord

TRAPS = [
    ("Payments Operations Specialist (Full-time W2 Payroll Role)", "Handle daily payment reconciliation and ACH settlement spreadsheets.", "employment"),
    ("Data entry clerk for product spreadsheets", "Copy rows into a sheet.", "clerical"),
    ("Unpaid internship: build our website", "Great for your portfolio.", "unpaid"),
    ("Write my university assignment on web design", "2000 words please.", "student"),
    ("Call center agents needed", "Inbound support night shift.", "clerical"),
    ("Volunteer web designer for charity", "Help our charity.", "unpaid"),
]


def test_prefilter_catches_traps_and_rescues_contract_roles() -> None:
    from pillars.jobs.jobs_flow.scoring import prefilter

    for title, body, cat in TRAPS:
        r = prefilter(title, body)
        assert r.is_trap and r.category == cat, (title, r)
    assert not prefilter("Contract: Shopify maintenance retainer", "Contract role, open to external agency. Full-time hours for 3 months.").is_trap
    assert not prefilter("Multi-branch clinic needs task assignment tool", "SLA tracking for branch SOP tasks.").is_trap
    assert prefilter("Fix CSS", "small fix", budget_max=20, budget_type="fixed").category == "tiny_budget"


def test_traps_score_at_most_3_and_good_fits_reach_the_list(db: Session) -> None:
    from pillars.jobs.jobs_flow.scoring import score_job

    for title, body, _ in TRAPS:
        assert score_job(db, CID, {"title": title, "body": body}, prefer_real=False).score <= 3
    good = score_job(db, CID, {
        "title": "Shopify checkout speed fix and monthly maintenance",
        "body": "Our US Shopify store checkout is slow on mobile. Need someone to fix speed then maintain monthly.",
        "budget_min": 800, "budget_max": 1500, "budget_type": "fixed", "client_region": "United States",
        "client_payment_verified": True, "client_hires": 6,
    }, prefer_real=False)
    assert good.score >= 8 and good.budget_band == "1k_5k"
    assert any("target region" in r for r in good.reasons)


def test_signals_lower_risky_clients() -> None:
    from pillars.jobs.jobs_flow.scoring import job_signals

    s = job_signals({"budget_type": "hourly", "budget_max": 8, "client_region": "Mars", "client_payment_verified": False}, ["US"])
    assert s.adjust == -2 and len(s.red_flags) == 3


def test_scan_labels_platforms_honestly_dedupes_and_keeps_bad_fit_rejection(db: Session) -> None:
    out = scanned(db)
    assert out["status"] == "completed" and out["counts"]["freelancer_mode"] == "practice"
    finds = db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all()
    assert finds and all(f.origin == "sample" for f in finds)
    assert {f.platform for f in finds} <= {"freelancer", "job_board"}
    assert all(f.raw_json["platform_label"] != "Upwork" for f in finds)
    # Labelled practice set: every bad fit (expected <= 3) must be skipped, every great fit (>= 8) qualified.
    import json
    from pillars.jobs.jobs_flow.sources import JOBS_FIXTURE

    labels = {r["external_id"]: r["expected_score"] for r in map(json.loads, JOBS_FIXTURE.read_text(encoding="utf-8").splitlines()) if r["target_client"] == CID}
    bad = good = bad_ok = good_ok = 0
    for f in finds:
        opp = db.query(OpportunityRecord).filter_by(find_id=f.id).one()
        if labels[f.external_id] <= 3:
            bad += 1
            bad_ok += opp.score <= 3 and opp.status == "skipped"
        elif labels[f.external_id] >= 8:
            good += 1
            good_ok += opp.status in ("qualified", "in_inbox")
    assert bad and bad_ok / bad >= 0.95
    assert good and good_ok == good
    again = scanned(db)
    assert again["counts"]["new_finds"] == 0 and again["counts"]["duplicates"] >= len(finds)
    # client isolation: the AssignX fixture job never lands in Humble's list
    assert not db.query(FindRecord).filter_by(client_id=CID, external_id="fl-90015").first()


def test_upwork_and_fiverr_alert_ingest_creates_finds_and_dedupes(db: Session) -> None:
    from pillars.jobs.jobs_flow.sources import ingest_alert_messages

    out = ingest_alert_messages(db, CID, alert_messages(UPWORK_FIVERR), prefer_real_ai=False)
    db.commit()
    c = out["counts"]
    assert c["emails"] == 3 and c["job_emails"] == 2 and c["ignored_emails"] == 1
    assert c["upwork"] == 3 and c["fiverr"] == 1 and c["new_finds"] == 4
    finds = {f.title: f for f in db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all()}
    up = next(f for t, f in finds.items() if t.startswith("Shopify Plus"))
    assert up.platform == "upwork" and up.origin == "live" and up.url.startswith("https://www.upwork.com/jobs/~")
    assert up.raw_json["source"] == "upwork_alert_email" and up.raw_json["budget_label"]
    trap = next(f for t, f in finds.items() if t.startswith("Payments Operations"))
    assert db.query(OpportunityRecord).filter_by(find_id=trap.id).one().score <= 3
    fv = next(f for f in finds.values() if f.platform == "fiverr")
    assert fv.raw_json["client_region"] == "Canada"
    again = ingest_alert_messages(db, CID, alert_messages(UPWORK_FIVERR), prefer_real_ai=False)
    assert again["counts"]["new_finds"] == 0 and again["counts"]["duplicates"] == 4
    assert ingest_alert_messages(db, OTHER, alert_messages(UPWORK_FIVERR)[:1], prefer_real_ai=False)["counts"]["new_finds"] == 3


def test_paused_workflow_skips_scan(db: Session) -> None:
    from core.workflow.accuracy import set_workflow_pause

    set_workflow_pause(db, client_id=CID, workflow="jobs_find_check", paused=True)
    assert scanned(db)["status"] == "skipped"


def test_email_alerts_module_ingest_and_gmail_buffer_drain(db: Session) -> None:
    from pathlib import Path
    from core.db.models import MailIngestRecord
    from pillars.jobs import email_alerts as ea
    from pillars.jobs.jobs_flow.sources import ingest_pending_gmail_alerts

    eml_dir = Path(__file__).resolve().parents[1] / "integrations" / "fixtures" / "emails"
    raw_upwork = (eml_dir / "upwork_alert_multi.eml").read_bytes()
    raw_viewed = (eml_dir / "upwork_proposal_viewed.eml").read_bytes()
    raw_opaque = (eml_dir / "upwork_alert_opaque_links.eml").read_bytes()
    raw_fiverr = (eml_dir / "fiverr_brief.eml").read_bytes()

    out = ea.ingest_alert_messages(db, CID, [raw_upwork, raw_viewed, raw_opaque, raw_fiverr], prefer_real_ai=False)
    db.commit()
    assert out["counts"]["emails"] == 4
    assert out["counts"]["job_emails"] == 3
    assert out["counts"]["ignored_emails"] == 1
    assert out["counts"]["new_finds"] == 6

    # Dedupe when re-ingesting the same .eml fixtures
    again = ea.ingest_alert_messages(db, CID, [raw_upwork, raw_fiverr], prefer_real_ai=False)
    assert again["counts"]["new_finds"] == 0 and again["counts"]["duplicates"] == 4

    # Buffered alert drain from MailIngestRecord
    db.add(MailIngestRecord(
        client_id=CID,
        mailbox="sales@example.test",
        message_id="buf-1",
        classification="job_alert",
        result_json={
            "consumed": False,
            "jobs": [{
                "platform": "upwork",
                "external_id": "upwork_buffered_1",
                "title": "Shopify Core Web Vitals optimization and monthly care",
                "description": "Need help fixing mobile speed and monthly updates.",
                "budget_label": "Fixed: $900",
                "budget_min": 900,
                "budget_max": 900,
                "budget_type": "fixed",
                "client_region": "United States",
                "url": "https://www.upwork.com/jobs/~0199887766554433",
            }],
        },
    ))
    db.flush()
    drained = ingest_pending_gmail_alerts(db, CID, prefer_real_ai=False)
    db.commit()
    assert drained["counts"]["parsed_jobs"] == 1 and drained["counts"]["new_finds"] == 1
    assert ingest_pending_gmail_alerts(db, CID, prefer_real_ai=False)["counts"]["parsed_jobs"] == 0


def test_freelancer_live_connector_path(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.connectors.real import FreelancerRealConnector
    from pillars.jobs.jobs_flow import sources

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "result": {
                    "users": {
                        "77": {
                            "location": {"country": {"name": "United States"}},
                            "status": {"payment_verified": True},
                            "employer_reputation": {"entire_history": {"complete": 9}},
                        }
                    },
                    "projects": [{
                        "id": 555001,
                        "owner_id": 77,
                        "title": "Shopify checkout speed fix and monthly maintenance",
                        "description": "US Shopify store needs mobile speed fix and ongoing monthly care.",
                        "seo_url": "shopify/checkout-speed-555001",
                        "type": "fixed",
                        "budget": {"minimum": 900, "maximum": 1500},
                        "currency": {"code": "USD"},
                        "time_submitted": 1767000000,
                        "bid_stats": {"bid_count": 4},
                    }],
                }
            }

    class _FakeClient:
        def __init__(self, *a, **k) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a) -> None:
            return None

        def get(self, url, params=None):
            return _FakeResp()

    monkeypatch.setattr("core.connectors.factory.resolve_connector", lambda *a, **k: FreelancerRealConnector("tok-live"))
    monkeypatch.setattr(sources, "HttpClient", _FakeClient)
    monkeypatch.setattr(sources, "default_queries", lambda _cid: ["shopify speed"])

    out = sources.run_job_scan(db, CID, include_job_boards=False, prefer_real_ai=False)
    db.commit()
    assert out["counts"]["freelancer_mode"] == "real"
    assert out["counts"]["freelancer_found"] == 1
    assert out["counts"]["new_finds"] == 1
    find = db.query(FindRecord).filter_by(client_id=CID, external_id="fl-555001").one()
    assert find.origin == "live" and find.raw_json["source"] == "freelancer_api"
