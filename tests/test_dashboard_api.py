"""Integration tests for the Subdomain-ready Approval Desk FastAPI app."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from dashboard.api.main import create_app


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "api_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    with TestClient(app) as client:
        yield client
    eng.dispose()
    get_settings.cache_clear()


def test_dashboard_api_full_workflow(api_client: TestClient) -> None:
    root = api_client.get("/")
    assert root.status_code == 200

    health = api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Trigger deterministic fixture scan
    scan = api_client.post("/api/pillar3/scan", json={"fixtures_only": True})
    assert scan.status_code == 200
    assert scan.json()["drafted_count"] == 5

    # Inspect pending queue
    approvals = api_client.get("/api/approvals?status=pending&entity_id=humble_solutions")
    assert approvals.status_code == 200
    items = approvals.json()["items"]
    assert len(items) == 5

    first_id = items[0]["id"]
    second_id = items[1]["id"]

    # Edit and approve first item
    patched = api_client.patch(f"/api/approvals/{first_id}", json={"edited_text": "Custom operator-polished advice."})
    assert patched.status_code == 200

    # Approve first item -> copy_ready, then verify Undo restores it, then re-approve
    approved = api_client.post(f"/api/approvals/{first_id}/approve", json={"publish_now": False})
    assert approved.status_code == 200
    assert approved.json()["status"] == "copy_ready"

    undone_copy = api_client.post(f"/api/approvals/{first_id}/reopen")
    assert undone_copy.status_code == 200
    assert undone_copy.json()["status"] == "pending"

    re_approved = api_client.post(f"/api/approvals/{first_id}/approve", json={"publish_now": False})
    assert re_approved.status_code == 200
    assert re_approved.json()["status"] == "copy_ready"

    # Reject second item, then Undo/Reopen back to pending
    rejected = api_client.post(f"/api/approvals/{second_id}/reject", json={"reason": "Not ICP fit"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    reopened = api_client.post(f"/api/approvals/{second_id}/reopen")
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "pending"

    # Capture manual Quora thread
    cap = api_client.post(
        "/api/pillar3/capture",
        json={
            "platform": "quora",
            "title": "Need SEO agency and website redesign in Canada",
            "body": "Our Toronto firm gets clicks from Google Ads but zero conversions.",
            "url": "https://quora.com/test",
            "channel_label": "Quora Marketing",
        },
    )
    assert cap.status_code == 200
    assert cap.json()["drafted"] is True

    # Manual Composer draft creation
    composed = api_client.post(
        "/api/approvals",
        json={
            "pillar": "pillar2_content",
            "entity_id": "humble_solutions",
            "platform": "linkedin",
            "channel_label": "LinkedIn Founder",
            "title": "Why Slow Mobile LCP Kills Paid ROAS",
            "draft_text": "Audit mobile LCP before increasing ad budgets.",
        },
    )
    assert composed.status_code == 201
    assert composed.json()["status"] == "pending"

    # Generate Substack digest & check analytics
    digest = api_client.post("/api/pillar3/digests/generate", json={"week_label": "2026-W52"})
    assert digest.status_code == 200
    assert "2026-W52" in digest.json()["title"]

    overview = api_client.get("/api/analytics/overview")
    assert overview.status_code == 200
    data = overview.json()
    assert data["funnel"]["total_opportunities"] >= 7
    assert len(data["llm_breakdown"]) >= 1
    assert len(data["llm_by_pillar"]) >= 1
    assert data["savings_summary"]["savings_pct"] >= 0
    assert len(data["recent_llm_runs"]) >= 1


def test_subdomain_auth_enforcement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "auth_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_ADMIN_PASSWORD", "super-secret-gtm-pass")
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-1234567890")
    monkeypatch.setenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver,gtm.humblesolutions.example")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/api/approvals?entity_id=humble_solutions").status_code == 401
        bad = client.post("/api/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401

        ok = client.post("/api/auth/login", json={"password": "super-secret-gtm-pass"})
        assert ok.status_code == 200
        assert client.get("/api/approvals?entity_id=humble_solutions").status_code == 200

    eng.dispose()
    get_settings.cache_clear()


def test_pillar3_workbench_endpoints(api_client: TestClient) -> None:
    # Seed fixture opportunities (including a filtered_out noise item)
    scan = api_client.post("/api/pillar3/scan", json={"fixtures_only": True})
    assert scan.status_code == 200

    radar = api_client.get("/api/pillar3/radar")
    assert radar.status_code == 200
    radar_data = radar.json()
    assert len(radar_data["channels"]) == 6
    assert len(radar_data["watchlists"]) >= 4

    patched_cfg = api_client.patch("/api/pillar3/settings", json={"min_intent_score": 8, "daily_post_cap": 4})
    assert patched_cfg.status_code == 200
    assert patched_cfg.json()["min_intent_score"] == 8

    kw = api_client.post("/api/pillar3/watchlists", json={"service_line": "tech_amc", "keyword": "slow lcp"})
    assert kw.status_code == 201
    assert api_client.delete(f"/api/pillar3/watchlists/{kw.json()['id']}").status_code == 200

    dirs = api_client.get("/api/pillar3/directories")
    assert dirs.status_code == 200
    assert len(dirs.json()) >= 3
    new_dir = api_client.post(
        "/api/pillar3/directories",
        json={"platform": "quora", "name": "Quora SaaS Perf", "url": "https://www.quora.com", "check_cadence": "daily"},
    )
    assert new_dir.status_code == 201
    assert api_client.post(f"/api/pillar3/directories/{new_dir.json()['id']}/checked").status_code == 200

    # SSRF guard blocks local addresses
    ssrf = api_client.post("/api/pillar3/capture/fetch-url", json={"url": "http://127.0.0.1:8000/api/health"})
    assert ssrf.status_code == 400

    # Preview fixture source live without inserting duplicate rows
    sources = api_client.get("/api/pillar3/sources").json()
    fixture_src = next(s for s in sources if s["ingestion_mode"] == "fixture")
    prev = api_client.post(f"/api/pillar3/sources/{fixture_src['id']}/preview")
    assert prev.status_code == 200
    assert prev.json()["count"] >= 1

    # Dry-run Gemini triage sandbox
    dry = api_client.post(
        "/api/pillar3/triage/dry-run",
        json={
            "platform": "reddit",
            "channel_label": "r/ecommerce",
            "title": "Shopify store slow LCP and need monthly maintenance retainer in UK",
            "body": "Looking for reliable developers in UK for ongoing speed maintenance.",
        },
    )
    assert dry.status_code == 200
    assert dry.json()["intent_score"] >= 7

    # Promote a filtered_out opportunity into AI Scripting Studio
    opps = api_client.get("/api/pillar3/opportunities").json()
    filtered_opp = next((o for o in opps if o["status"] == "filtered_out"), opps[0])
    promoted = api_client.post(f"/api/pillar3/opportunities/{filtered_opp['id']}/promote", json={"angle": "Diagnostic Checklist"})
    assert promoted.status_code == 200
    approval_id = promoted.json()["id"]

    # Rewrite draft, get 3 variations, draft Step-2 OP follow-up, and log outcome
    rewritten = api_client.post(
        f"/api/pillar3/drafts/{approval_id}/regenerate",
        json={"platform_preset": "reddit", "angle": "Tech AMC Stability", "cta_mode": "no_link", "tone_modifier": "concise"},
    )
    assert rewritten.status_code == 200
    assert len(rewritten.json()["draft_text"]) >= 40

    vars_res = api_client.post(f"/api/pillar3/opportunities/{filtered_opp['id']}/variations")
    assert vars_res.status_code == 200
    assert len(vars_res.json()["variations"]) == 3

    follow = api_client.post(
        f"/api/pillar3/drafts/{approval_id}/followup",
        json={"op_reply_text": "Thanks! Can you check our checkout speed?", "booking_url": "https://humblesolutions.example.com/book"},
    )
    assert follow.status_code == 200
    assert "humblesolutions" in follow.json()["followup_text"].lower()

    outcome = api_client.post(
        "/api/pillar3/outcomes",
        json={"approval_id": approval_id, "opportunity_id": filtered_opp["id"], "platform": "reddit", "outcome_stage": "op_replied", "notes": "OP asked for audit"},
    )
    assert outcome.status_code == 201
    assert len(api_client.get("/api/pillar3/outcomes").json()) >= 1
