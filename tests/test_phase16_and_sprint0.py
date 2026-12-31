"""Phase 1.6 gap fixes + Sprint 0 tooling: gates, prompts, placeholders, health checks, legacy migration,
calendar link, sample fixtures, time audit, golden-set labelling and eval set selection."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from core.ai.practice import score_text_honestly
from core.connectors.practice.client import load_fixture_records
from core.db.connection import get_db, init_db
from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord, OutcomeRecord, RunRecord
from core.knowledge_base import KnowledgeBase
from core.workflow.gates import evaluate_lead_gates
from core.workflow.offer_check import evaluate_offer_check
from dashboard.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ("bid_writer", "email_writer", "reply_writer", "inbound_replier", "script_writer", "call_prep", "case_study_writer", "profile_writer", "call_summary")
SCORERS = ("lead_checker_jobs", "lead_checker_threads", "lead_checker_companies")


def _client(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


# ---------------------------------------------------------------- Gate 2 / Gate 3


def test_gate3_blocks_tier1_and_human_only_inquiry_types(isolated_db: Session) -> None:
    for inq in ("partnership", "pricing", "support", "complaint", "legal"):
        g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Hello, can you help with our website?", score=8, inquiry_type=inq)
        assert g.may_ai_speak is False, inq
        assert inq in g.ai_block_reason
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Need a new website build plus AMC afterwards", score=8, inquiry_type="demo")
    assert g.tier == 1 and g.may_ai_speak is False and "Tier 1" in g.ai_block_reason
    std = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Our Shopify checkout is slow, can you look?", score=8, inquiry_type="demo")
    assert std.tier == 2 and std.may_ai_speak is True


def test_gate2_tier1_only_on_explicit_signals_with_word_boundaries(isolated_db: Session) -> None:
    # Score 9 alone, or the substring "amc" inside another word, is NOT Tier 1
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Our camcorder shop site needs speed fixes", score=9)
    assert g.tier == 2
    # Budget above the default line (5,000 USD)
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Budget is $12k for checkout speed fixes", score=7)
    assert g.tier == 1 and any("Budget" in s for s in g.tier_signals)
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Budget is $900 for a small fix", score=8)
    assert g.tier == 2

    client = _client(isolated_db)
    res = client.patch(
        "/api/entities/humble_solutions/settings",
        json={"tier1_budget_line_usd": 20000, "tier1_target_accounts": ["Acme Retail"], "tier1_partner_agencies": ["BrightAgency UK"]},
    )
    assert res.status_code == 200 and res.json()["tier1_budget_line_usd"] == 20000
    assert client.get("/api/entities/humble_solutions/settings").json()["tier1_target_accounts"] == ["Acme Retail"]
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Budget is $12k for checkout speed fixes", score=7)
    assert g.tier == 2  # now under the client's own line
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Need help with our store", company_name="Acme Retail", score=7)
    assert g.tier == 1 and any("target account" in s for s in g.tier_signals)
    g = evaluate_lead_gates(isolated_db, client_id="humble_solutions", body="Overflow build work", company_name="BrightAgency UK", score=7)
    assert g.tier == 1 and "Known partner agency" in g.tier_signals


def test_partnership_inbound_fixture_goes_to_a_person(isolated_db: Session) -> None:
    rows = {r["external_id"]: r for r in load_fixture_records("inbound_messages.jsonl")}
    assert rows["inb-02"]["expects_human_handoff"] is True
    from core.jobs.runner import UnifiedJobRunner

    UnifiedJobRunner(isolated_db, "humble_solutions").run_workflow("inbound_desk", limit=10)
    find = isolated_db.scalars(select(FindRecord).where(FindRecord.external_id == "inb-02")).first()
    opp = isolated_db.scalars(select(OpportunityRecord).where(OpportunityRecord.find_id == find.id)).first()
    item = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.opportunity_id == opp.id)).first()
    assert item is not None
    assert item.ai_mode == "none" and item.draft_text.startswith("[HUMAN HANDOFF REQUIRED]")
    assert item.decision == "pending"


def test_inbound_capture_api_partnership_is_human_only(isolated_db: Session) -> None:
    client = _client(isolated_db)
    res = client.post(
        "/api/inbound/capture",
        json={"entity_id": "humble_solutions", "contact_name": "Priya", "contact_email": "priya@brightagency.co.uk", "company_name": "BrightAgency UK", "requested_service": "tech_outsourcing", "inquiry_type": "partnership", "body": "We are an agency looking for a 20% partner share on overflow builds."},
    ).json()
    assert res["may_ai_speak"] is False
    assert res["reply_text"].startswith("[HUMAN HANDOFF REQUIRED]")


# ---------------------------------------------------------------- prompts + practice scoring


def test_writer_prompts_are_unique_and_specific() -> None:
    bodies = {}
    for name in WRITERS + SCORERS:
        txt = (ROOT / "helpers" / name / "prompt.md").read_text(encoding="utf-8")
        n = len(txt.splitlines())
        assert 40 <= n <= 120, (name, n)
        assert "\u2014" not in txt and "cal.com" not in txt and "example.com" not in txt
        bodies[name] = txt
    assert len(set(bodies.values())) == len(bodies)
    assert "180" in bodies["bid_writer"] and "110" in bodies["email_writer"] and "120" in bodies["inbound_replier"]
    assert "confidence" in bodies["bid_writer"]


def test_catalog_builder_never_overwrites_hand_written_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import helpers.catalog_builder as cb

    for name in ("bid_writer", "job_finder"):
        shutil.copytree(ROOT / "helpers" / name, tmp_path / name)
    before = (tmp_path / "bid_writer" / "prompt.md").read_text(encoding="utf-8")
    monkeypatch.setattr(cb, "HELPERS_ROOT", tmp_path)
    cb.build_all_helpers()
    assert (tmp_path / "bid_writer" / "prompt.md").read_text(encoding="utf-8") == before
    assert (tmp_path / "email_writer" / "prompt.md").exists()  # missing helper scaffolded


@pytest.mark.parametrize(
    "title,body",
    [
        ("Why does my Vue computed property return undefined?", "I tried watchers but it still fails."),
        ("Help with homework on linked lists", "Teacher wants it in C by Monday."),
        ("Launching my side project today, feedback welcome", "Show HN style post about my app."),
        ("Shopify announces new checkout extensibility features", "According to the press release, merchants get more apps."),
        ("Getting TypeError in my Next.js API route", "how do i fix this error?"),
    ],
)
def test_novel_coding_homework_selfpromo_news_score_at_most_3(title: str, body: str) -> None:
    assert score_text_honestly(title, body)["score"] <= 3


def test_real_buyer_thread_still_scores_high() -> None:
    res = score_text_honestly("Looking for an agency to fix our Shopify checkout", "We have budget and need a contractor in the US.")
    assert res["score"] >= 7


# ---------------------------------------------------------------- placeholders + calendar + fixtures


def test_placeholder_facts_excluded_and_warned(isolated_db: Session) -> None:
    kb = KnowledgeBase()
    ctx = kb.build_prompt_context("humble_solutions")
    assert "[CUSTOMIZE" not in ctx and "example.com" not in ctx
    assert "CALENDAR LINK: not set" in ctx
    offer = evaluate_offer_check(isolated_db, "humble_solutions")
    assert offer["ready_for_live"] is False
    assert offer["placeholder_facts"] and any("cs_amc_stability" in w for w in offer["warnings"])
    assert any("calendar link" in w.lower() for w in offer["warnings"])


def test_practice_never_invents_calendar_link_and_uses_profile_one(isolated_db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.ai.runner import HelperRunner

    out, _ = HelperRunner(isolated_db, "humble_solutions").run(
        "inbound_replier", {"contact_name": "Ana", "requested_service": "tech_amc", "body": "Our store is slow, can you help?"}
    )
    assert "cal.com" not in out["reply_text"] and "http" not in out["reply_text"]
    assert out["booked_confirmed"] is False and out["quoted_price"] is False

    for f in (ROOT / "config" / "entities").glob("*.yaml"):
        (tmp_path / f.name).write_text(
            f.read_text(encoding="utf-8").replace('calendar_url: ""', 'calendar_url: "https://book.humblesolutions.io/intro"'),
            encoding="utf-8",
        )
    import core.ai.runner as runner_mod

    monkeypatch.setattr(runner_mod, "KnowledgeBase", lambda: KnowledgeBase(entities_dir=tmp_path))
    out2, _ = HelperRunner(isolated_db, "humble_solutions").run(
        "inbound_replier", {"contact_name": "Ana", "requested_service": "tech_amc", "body": "Our store is slow, can you help?"}
    )
    assert "https://book.humblesolutions.io/intro" in out2["reply_text"]


def test_fixtures_are_clearly_sample_data() -> None:
    for name in ("jobs.jsonl", "threads.jsonl", "inbound_messages.jsonl", "apollo_leads.jsonl", "gem_tenders.jsonl", "local_shops.jsonl"):
        rows = load_fixture_records(name)
        assert rows and all(r.get("origin") == "sample" and r.get("sample_data") is True for r in rows), name
    assert len(load_fixture_records("jobs.jsonl")) == 12  # no new template-cloned rows


# ---------------------------------------------------------------- live health checks (httpx mocked)


class _Resp:
    def __init__(self, status: int, payload: dict | None = None) -> None:
        self.status_code = status
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


def _fake_client(status: int, payload: dict | None = None, calls: list | None = None):
    class _C:
        def __init__(self, *a, **k) -> None: ...

        def __enter__(self):
            return self

        def __exit__(self, *a) -> None: ...

        def request(self, method, url, **kwargs):
            if calls is not None:
                calls.append((method, url))
            return _Resp(status, payload)

    return _C


def test_real_connectors_healthy_only_after_live_call(monkeypatch: pytest.MonkeyPatch) -> None:
    import core.connectors.live_health as lh
    from core.connectors.real import (
        ApolloRealConnector,
        EmailVerifierRealConnector,
        FreelancerRealConnector,
        GeMRealConnector,
        InstantlyRealConnector,
        PlacesRealConnector,
        PostizRealConnector,
        TelegramRealConnector,
        WebSearchRealConnector,
        YouTubeRealConnector,
    )

    conns = [
        ApolloRealConnector("k"), EmailVerifierRealConnector("k"), FreelancerRealConnector("k"), GeMRealConnector("k"),
        InstantlyRealConnector("k"), PlacesRealConnector("k"), PostizRealConnector("https://p.local", "k"),
        TelegramRealConnector("t", "1"), WebSearchRealConnector("k"), YouTubeRealConnector("k"),
    ]
    calls: list = []
    monkeypatch.setattr(lh, "_HttpClient", _fake_client(200, {"ok": True, "is_logged_in": True}, calls))
    for c in conns:
        h = c.health()
        assert h.healthy is True and h.status == "healthy", c.service
    assert len(calls) == len(conns)
    monkeypatch.setattr(lh, "_HttpClient", _fake_client(401))
    for c in conns:
        h = c.health()
        assert h.healthy is False and h.status == "error", c.service
    # No key: no call at all
    calls.clear()
    monkeypatch.setattr(lh, "_HttpClient", _fake_client(200, {}, calls))
    assert ApolloRealConnector("").health().status == "missing_key" and calls == []


def test_upwork_healthy_only_with_reachable_gmail_label(monkeypatch: pytest.MonkeyPatch) -> None:
    import core.connectors.live_health as lh
    from core.connectors.real import UpworkRealConnector

    monkeypatch.setattr(lh, "_HttpClient", _fake_client(200, {"labels": [{"name": "Upwork Alerts"}]}))
    assert UpworkRealConnector("client-id-only").health().status == "not_configured"
    assert UpworkRealConnector(gmail_label="Upwork Alerts", gmail_token="tok").health().healthy is True
    assert UpworkRealConnector(gmail_label="Other Label", gmail_token="tok").health().status == "not_configured"
    monkeypatch.setattr(lh, "_HttpClient", _fake_client(401))
    assert UpworkRealConnector(gmail_label="Upwork Alerts", gmail_token="bad").health().status == "not_configured"


def test_check_connection_runs_live_test_and_caches(isolated_db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    import core.connectors.live_health as lh
    from core.connectors.registry import check_connection_health, toggle_connection_mode

    calls: list = []
    monkeypatch.setattr(lh, "_HttpClient", _fake_client(200, {"ok": True}, calls))
    res = toggle_connection_mode(isolated_db, client_id="humble_solutions", service="telegram", mode="real", config_updates={"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"})
    assert res["healthy"] is True and len(calls) == 1
    assert check_connection_health(isolated_db, client_id="humble_solutions", service="telegram").healthy is True
    assert len(calls) == 1  # fresh live result reused, no extra call


# ---------------------------------------------------------------- legacy migration


def test_legacy_tables_migrate_into_core_tables(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    eng = create_engine(url, future=True)
    init_db(target_engine=eng, seed_defaults=True)
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE qa_opportunities (id INTEGER PRIMARY KEY, entity_id VARCHAR, source_id INTEGER, external_id VARCHAR, platform VARCHAR, url VARCHAR, author VARCHAR, title VARCHAR, body TEXT, intent_score INTEGER, intent_category VARCHAR, matched_service VARCHAR, matched_case_study_id VARCHAR, triage_rationale TEXT, region_match VARCHAR, origin VARCHAR, status VARCHAR, discovered_at DATETIME, raw_json JSON)"))
        conn.execute(text("INSERT INTO qa_opportunities (id, entity_id, external_id, platform, url, author, title, body, intent_score, matched_service, triage_rationale, region_match, origin, status, raw_json) VALUES (7, 'humble_solutions', 'legacy-thread-1', 'reddit', 'https://reddit.com/x', 'op', 'Need Shopify help', 'Checkout broken', 8, 'tech_amc', 'buyer', 'US', 'live', 'filtered_out', '{}')"))
        conn.execute(text("CREATE TABLE qa_outcomes (id INTEGER PRIMARY KEY, approval_id INTEGER, opportunity_id INTEGER, platform VARCHAR, outcome_stage VARCHAR, utm_link VARCHAR, notes TEXT, deal_id INTEGER, logged_at DATETIME)"))
        conn.execute(text("INSERT INTO qa_outcomes (id, opportunity_id, platform, outcome_stage, notes) VALUES (3, 7, 'reddit', 'call_booked', 'OP booked')"))
        conn.execute(text("CREATE TABLE pipeline_runs (id INTEGER PRIMARY KEY, pillar VARCHAR, entity_id VARCHAR, trigger VARCHAR, ingested_count INTEGER, triaged_count INTEGER, qualified_count INTEGER, drafted_count INTEGER, status VARCHAR, summary TEXT, started_at DATETIME, finished_at DATETIME)"))
        conn.execute(text("INSERT INTO pipeline_runs (id, pillar, entity_id, ingested_count, status, summary) VALUES (1, 'pillar3_qa', 'humble_solutions', 4, 'completed', 'old scan')"))

    from core.db.legacy_migration import migrate_legacy_tables

    report = migrate_legacy_tables(eng)
    assert report["copied"] == {"qa_opportunities": 1, "qa_outcomes": 1, "pipeline_runs": 1}
    again = migrate_legacy_tables(eng)
    assert again["copied"] == {"qa_opportunities": 0, "qa_outcomes": 0, "pipeline_runs": 0}

    with Session(eng) as db:
        find = db.scalars(select(FindRecord).where(FindRecord.external_id == "legacy-thread-1")).one()
        opp = db.scalars(select(OpportunityRecord).where(OpportunityRecord.find_id == find.id)).one()
        assert opp.status == "skipped" and opp.score == 8 and find.pillar == "communities"
        out = db.scalars(select(OutcomeRecord).where(OutcomeRecord.opportunity_id == opp.id)).one()
        assert out.call_booked is True and out.metadata_json["outcome_stage"] == "call_booked"
        assert db.scalars(select(RunRecord).where(RunRecord.summary.like("%legacy pipeline_run 1%"))).first() is not None

    dropped = migrate_legacy_tables(eng, drop=True)
    assert set(dropped["dropped"]) == {"qa_opportunities", "qa_outcomes", "pipeline_runs"}
    assert not inspect(eng).has_table("qa_opportunities")
    eng.dispose()


def test_communities_scan_writes_only_core_tables(isolated_db: Session) -> None:
    from pillars.communities.pipeline import Pillar3Pipeline

    Pillar3Pipeline(force_llm_mode="mock").run_scan(isolated_db, fixtures_only=True)
    assert not inspect(isolated_db.get_bind()).has_table("qa_opportunities")
    client = _client(isolated_db)
    opps = client.get("/api/pillar3/opportunities", params={"entity_id": "humble_solutions"}).json()
    assert len(opps) >= 5 and {"intent_score", "title", "triage_rationale"} <= set(opps[0])
    radar = client.get("/api/pillar3/radar", params={"entity_id": "humble_solutions"})
    assert radar.status_code == 200
    out = client.post("/api/pillar3/outcomes", json={"opportunity_id": opps[0]["id"], "outcome_stage": "op_replied", "notes": "replied"})
    assert out.status_code == 201 and out.json()["outcome_stage"] == "op_replied"
    assert any(o["id"] == out.json()["id"] for o in client.get("/api/pillar3/outcomes", params={"entity_id": "humble_solutions"}).json())


# ---------------------------------------------------------------- Sprint 0: time audit


def test_time_audit_api_and_summary(isolated_db: Session) -> None:
    client = _client(isolated_db)
    tasks = client.get("/api/time-audit/tasks").json()["tasks"]
    assert len(tasks) == 18 and tasks[0]["key"] == "job_scanning"
    for day, mins in (("2026-12-21", 60), ("2026-12-22", 90), ("2026-12-27", 30)):
        r = client.post("/api/time-audit", json={"entity_id": "humble_solutions", "teammate": "Asha", "task_key": "job_scanning", "minutes": mins, "tool_used": "Upwork", "date": day})
        assert r.status_code == 201
    client.post("/api/time-audit", json={"entity_id": "humble_solutions", "teammate": "Ravi", "task_key": "proposal_writing", "minutes": 120, "date": "2026-12-22"})
    assert client.post("/api/time-audit", json={"entity_id": "humble_solutions", "teammate": "X", "task_key": "nope", "minutes": 5}).status_code == 400
    assert client.post("/api/time-audit", json={"entity_id": "assignxperts", "teammate": "Z", "task_key": "crm_logging", "minutes": 15}).status_code == 201

    items = client.get("/api/time-audit", params={"entity_id": "humble_solutions"}).json()["items"]
    assert len(items) == 4  # AssignXperts entry stays separate
    summary = client.get("/api/time-audit/summary", params={"entity_id": "humble_solutions"}).json()
    assert summary["weeks_covered"] == 1.0
    by_task = {t["task_key"]: t for t in summary["by_task"]}
    assert by_task["job_scanning"]["hours_per_week"] == 3.0
    assert by_task["proposal_writing"]["hours_per_week"] == 2.0
    assert {p["teammate"] for p in summary["by_person"]} == {"Asha", "Ravi"}
    assert summary["total_hours_per_week"] == 5.0


# ---------------------------------------------------------------- Sprint 0: golden-set labelling + eval


def test_label_export_import_and_eval_prefers_human_rows(isolated_db: Session, tmp_path: Path) -> None:
    from core.ai.eval import pick_eval_rows
    from core.ai.golden import export_csv, export_rows, import_csv
    from core.workflow.engine import WorkflowEngine

    eng = WorkflowEngine(isolated_db, "humble_solutions")
    for i in range(6):
        f, _ = eng.ingest_find(pillar="jobs", platform="upwork", external_id=f"real-{i}", title=f"Real job {i} Shopify fix", body=f"Contract work number {i}", origin="live")
        eng.score_find(f, score=7, reasons=["r"], matched_service="tech_amc")
    f, _ = eng.ingest_find(pillar="jobs", platform="upwork", external_id="sample-x", title="Sample job", body="x", origin="sample")
    eng.score_find(f, score=7, reasons=["r"])
    isolated_db.commit()

    assert len(export_rows(isolated_db, "lead_checker_jobs")) == 6  # sample rows excluded by default
    csv_path = tmp_path / "jobs.csv"
    assert export_csv(isolated_db, "lead_checker_jobs", csv_path) == 6
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for i, r in enumerate(rows):
        r["label_score"] = str(2 if i % 2 else 8)
        r["label_notes"] = "checked by owner"
    rows[0]["label_score"] = ""  # unlabelled rows are skipped
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    hdir = tmp_path / "helpers"
    shutil.copytree(ROOT / "helpers" / "lead_checker_jobs", hdir / "lead_checker_jobs")
    res = import_csv("lead_checker_jobs", csv_path, helpers_dir=hdir)
    assert res["imported"] == 5 and res["holdout_added"] == 1 and res["examples_added"] == 4 and res["skipped"] == 1
    again = import_csv("lead_checker_jobs", csv_path, helpers_dir=hdir)
    assert again["imported"] == 0  # no duplicates

    def _load(p: Path) -> list[dict]:
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    ex = _load(hdir / "lead_checker_jobs" / "examples.jsonl")
    ho = _load(hdir / "lead_checker_jobs" / "holdout.jsonl")
    assert sum(1 for r in ex if r.get("source") == "human_labelled") == 4
    assert sum(1 for r in ho if r.get("source") == "human_labelled") == 1
    picked, eval_set, source = pick_eval_rows(ex, ho)
    assert (eval_set, source) == ("holdout+examples", "human_labelled") and len(picked) == 5  # 1 holdout + 4 unseen examples
    picked, eval_set, source = pick_eval_rows([r for r in ex if r.get("source") != "human_labelled"], [r for r in ho if r.get("source") != "human_labelled"])
    assert source == "author_written"


def test_eval_report_names_the_set_used(isolated_db: Session) -> None:
    from core.ai.eval import evaluate_all_helpers

    report = evaluate_all_helpers(isolated_db, client_id="humble_solutions")
    jobs = next(h for h in report["helpers"] if h["helper"] == "lead_checker_jobs")
    assert jobs["evaluated_set"] == "holdout+examples" and jobs["label_source"] == "author_written"
    assert jobs["count"] >= 10 and jobs["enough_rows"] is True
    assert report["all_passed"] is True
