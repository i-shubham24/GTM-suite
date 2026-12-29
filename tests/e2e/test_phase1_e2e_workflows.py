"""End-to-end Phase 1 workflow tests covering all 6 pillars, client isolation, QR SVG, and API routes."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord
from core.jobs.runner import UnifiedJobRunner
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from dashboard.api.main import create_app


def test_all_6_pillars_end_to_end_workflows_and_client_isolation(isolated_db: Session) -> None:
    humble_runner = UnifiedJobRunner(isolated_db, "humble_solutions")
    assignx_runner = UnifiedJobRunner(isolated_db, "assignxperts")

    # Run Humble Solutions active workflows cleanly
    for wf in (
        "jobs_find_check",
        "communities_find_check",
        "content_competitor_watch",
        "offline_shop_scan",
        "inbound_desk",
        "daily_planner",
    ):
        run = humble_runner.run_workflow(wf, trigger="button", limit=8)
        assert run.status == "completed"
        assert run.client_id == "humble_solutions"

    # Out-of-scope AssignXperts workflows are skipped for Humble Solutions
    for inactive_wf in ("outbound_reply_sorter", "tenders_find_read"):
        skipped = humble_runner.run_workflow(inactive_wf, trigger="button", limit=5)
        assert skipped.status == "skipped"

    # Competitor watcher must NOT flag all videos (true >= 2.5x median yields ~15% of 100 videos)
    content_opps = isolated_db.scalars(
        scoped_select(OpportunityRecord, "humble_solutions", OpportunityRecord.pillar == "content")
    ).all()
    qualified_outliers = [o for o in content_opps if o.score >= 7]
    skipped_videos = [o for o in content_opps if o.status == "skipped"]
    assert 1 <= len(qualified_outliers) < len(content_opps)
    assert len(skipped_videos) > len(qualified_outliers)

    # Verify two-client isolation: AssignXperts sees ZERO Humble Solutions rows
    assignx_finds = isolated_db.scalars(scoped_select(FindRecord, "assignxperts")).all()
    assert len(assignx_finds) == 0
    humble_finds = isolated_db.scalars(scoped_select(FindRecord, "humble_solutions")).all()
    assert len(humble_finds) > 0

    # Verify AssignXperts run stays completely isolated
    ax_run = assignx_runner.run_workflow("outbound_lead_find", trigger="button", limit=5)
    assert ax_run.status == "completed"
    ax_inbox = isolated_db.scalars(scoped_select(InboxItemRecord, "assignxperts")).all()
    assert len(ax_inbox) >= 1
    assert all(i.client_id == "assignxperts" for i in ax_inbox)

    # Verify workflow state transitions & Rule 1 on Send (`sent` requires live_url or confirmed API ID)
    eng = WorkflowEngine(isolated_db, "assignxperts")
    first_inbox = ax_inbox[0]
    first_opp = isolated_db.get(OpportunityRecord, first_inbox.opportunity_id)
    assert first_opp is not None and first_opp.status == "in_inbox"

    eng.decide_inbox_item(first_inbox, decision="approved", edited_text="Updated approved outbound email.")
    assert first_opp.status in ("approved", "handed_off")

    practice_send = eng.record_send(first_opp, channel="instantly", send_mode="practice", inbox_item=first_inbox)
    assert practice_send.send_mode == "practice"
    assert first_opp.status == "handed_off"

    manual_sent = eng.record_send(
        first_opp,
        channel="instantly",
        send_mode="manual",
        inbox_item=first_inbox,
        live_url="https://app.instantly.ai/thread/123",
    )
    assert manual_sent.live_url.endswith("/123")
    assert first_opp.status == "sent"

    # Empty client_id must raise ValueError
    try:
        require_client_id("")
        assert False, "Expected ValueError on empty client_id"
    except ValueError:
        pass


def test_core_v1_api_endpoints_and_qr_svg(isolated_db: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: isolated_db
    client = TestClient(app)

    conn_res = client.get("/api/connections?entity_id=humble_solutions")
    assert conn_res.status_code == 200
    assert conn_res.json()["banner"]["in_practice"] is True

    run_res = client.post(
        "/api/runs/trigger",
        json={"entity_id": "humble_solutions", "workflow": "jobs_find_check", "limit": 6},
    )
    assert run_res.status_code == 200
    assert "Job Finder checked" in run_res.json()["summary"]

    today_res = client.get("/api/today?entity_id=humble_solutions")
    assert today_res.status_code == 200
    assert today_res.json()["count"] >= 1

    act_res = client.get("/api/activity?entity_id=humble_solutions")
    assert act_res.status_code == 200
    assert len(act_res.json()["runs"]) >= 1

    qr_res = client.get("/api/tools/qr?url=https://humblesolutions.example.com/?partner=DEMO")
    assert qr_res.status_code == 200
    assert "image/svg+xml" in qr_res.headers["content-type"]
    assert "<svg" in qr_res.text
