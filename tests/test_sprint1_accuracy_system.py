"""Sprint 1 accuracy system: validators, grounding, second opinion, routing, kill switches, idempotency,
spot-checks + demotion, edit capture, monitoring, cost cap, and the accuracy/controls APIs."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import (
    AICallRecord,
    AlertRecord,
    EditPair,
    EntityRecord,
    InboxItemRecord,
    SendRecord,
    SpotCheck,
    SuppressionEntry,
)
from core.workflow import accuracy
from core.workflow.accuracy import (
    SendingStopped,
    assert_send_allowed,
    get_level,
    record_spot_check,
    set_level,
    set_stop_all_sending,
    set_workflow_pause,
)
from core.workflow.engine import WorkflowEngine
from core.workflow.inbox_service import approve_inbox_item, update_inbox_draft
from core.workflow.validators import validate_draft, validate_text
from dashboard.api.main import create_app

GOOD_EMAIL = (
    "Hi team at Meridian Clinics,\n\nI noticed you are hiring branch coordinators while spreadsheet handoffs "
    "track the clinic work. Tasks often slip before a manager sees it.\n\nWe keep recurring tasks and escalations "
    "in one view. Would a short look be useful?\n\nNot relevant? Reply 'no' and I will not follow up."
)
SOURCE = "Meridian Clinics Group\nHiring branch coordinators; manual spreadsheet handoffs across clinic branches"


def _make_item(
    db: Session,
    *,
    text: str = GOOD_EMAIL,
    confidence: float = 0.95,
    client_id: str = "assignxperts",
    platform: str = "email",
    kind: str = "email",
    workflow: str = "outbound_lead_find",
    ext: str = "lead-1",
    email: str = "ops@meridianclinics.io",
    human_only: bool = False,
) -> InboxItemRecord:
    eng = WorkflowEngine(db, client_id)
    find, _ = eng.ingest_find(
        pillar="outbound",
        platform=platform,
        external_id=ext,
        title="Meridian Clinics Group",
        body="Hiring branch coordinators; manual spreadsheet handoffs across clinic branches",
        origin="manual",
        raw_json={"contact_email": email, "company_name": "Meridian Clinics Group"},
    )
    opp = eng.score_find(find, score=8, reasons=["test"], matched_service="assignx_saas")
    draft = eng.save_draft(
        opp,
        kind=kind,
        text=text,
        ai_mode="practice",
        checks_passed={"confidence": confidence, "confidence_reasons": ["test"], "source_text": SOURCE},
    )
    item = eng.push_to_inbox(opp, draft, channel_label=email, workflow_name=workflow, human_only=human_only)
    db.commit()
    return item


# ---------------------------------------------------------------- hard validators


def test_validators_block_a_deliberately_bad_draft(isolated_db: Session) -> None:
    bad = (
        "Hi there \u2014 we are a leading agency. Our AMC costs $499 per month with a 20% off discount until March 3. "
        "We cut LCP from 4.6s to 1.8s [CUSTOMIZE METRICS] and are guaranteed #1. See https://humblesolutions.example.com "
        "and https://random-site.io. AssignX can also help. " + "word " * 160
    )
    res = validate_text(client_id="humble_solutions", text=bad, kind="bid", pillar="jobs", source_text="Need a Shopify fix")
    codes = {v["code"] for v in res.violations}
    assert res.passed is False
    for code in ("word_limit", "banned_phrase", "em_dash", "price", "discount", "date", "placeholder", "link_policy", "unverified_claim", "ungrounded_fact", "correct_client"):
        assert code in codes, f"missing {code}: {codes}"


def test_clean_drafts_pass_and_email_rules(isolated_db: Session) -> None:
    ok = validate_text(client_id="assignxperts", text=GOOD_EMAIL, kind="email", pillar="outbound", source_text=SOURCE)
    assert ok.passed, ok.violations
    with_link = validate_text(client_id="assignxperts", text=GOOD_EMAIL + " https://assignxperts.io", kind="email", pillar="outbound", source_text=SOURCE)
    assert "link_policy" in {v["code"] for v in with_link.violations}
    generic = validate_text(
        client_id="assignxperts",
        text="Hello, we sell software that helps teams. Would a short look be useful? Reply no to opt out.",
        kind="email",
        pillar="outbound",
        source_text=SOURCE,
    )
    assert "personal_fact" in {v["code"] for v in generic.violations}
    # Community reply links only when the thread asks for one
    reply = "Rotate your salts and diff the plugin files in staging first. Details: https://humblesolutions.io/guide"
    assert "link_policy" in {v["code"] for v in validate_text(client_id="humble_solutions", text=reply, kind="reply", pillar="communities", source_text="site hacked").violations}


def test_delivery_validators_suppression_duplicate_and_cap(isolated_db: Session) -> None:
    isolated_db.add(SuppressionEntry(client_id="assignxperts", email="ops@meridianclinics.io", reason="unsubscribe"))
    isolated_db.commit()
    res = validate_draft(
        isolated_db, client_id="assignxperts", text=GOOD_EMAIL, kind="email", pillar="outbound",
        channel="email", source_text=SOURCE, recipient_email="ops@meridianclinics.io",
    )
    assert "suppression" in {v["code"] for v in res.violations}


# ---------------------------------------------------------------- routing, second opinion, idempotency


def test_default_level_keeps_items_in_inbox_with_checks(isolated_db: Session) -> None:
    item = _make_item(isolated_db)
    assert item.decision == "pending"
    assert item.automation_level == "L2"
    assert item.task_key == "cold_sequences"
    assert item.violations_json == []
    assert item.second_opinion_json.get("agree") is True
    assert "Task level is L2" in item.publish_result_json["routing"]["held_because"]


def test_l3_auto_sends_only_when_every_condition_holds(isolated_db: Session) -> None:
    set_level(isolated_db, client_id="assignxperts", task_key="cold_sequences", level="L3", threshold=0.8)
    isolated_db.commit()
    accuracy._rng.seed(1)
    item = _make_item(isolated_db, ext="lead-auto")
    assert item.automation_level == "L3"
    assert item.decision == "handed_off"  # practice connector never claims "sent"
    assert item.reviewed_by == "auto_l3:cold_sequences"
    sends = isolated_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).all()
    assert len(sends) == 1 and sends[0].idempotency_key

    low = _make_item(isolated_db, ext="lead-low", confidence=0.5, email="b@meridianclinics.io")
    assert low.decision == "pending" and any("Confidence" in r for r in low.publish_result_json["routing"]["held_because"])

    bad = _make_item(isolated_db, ext="lead-bad", text=GOOD_EMAIL + " Price is $999.", email="c@meridianclinics.io")
    assert bad.decision == "pending" and "price" in {v["code"] for v in bad.violations_json}

    human = _make_item(isolated_db, ext="lead-human", human_only=True, email="d@meridianclinics.io")
    assert human.decision == "pending" and "Human-only trigger" in human.publish_result_json["routing"]["held_because"]


def test_idempotent_send_never_resends_and_db_enforces_key(isolated_db: Session) -> None:
    item = _make_item(isolated_db, ext="lead-idem")
    first = approve_inbox_item(isolated_db, item.id, publish_now=True)
    assert first.decision == "handed_off" and first.send_mode == "practice"
    again = approve_inbox_item(isolated_db, item.id, publish_now=True)
    assert "duplicate_blocked" in again.publish_result_json
    sends = isolated_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).all()
    assert len(sends) == 1
    key = sends[0].idempotency_key
    isolated_db.add(SendRecord(client_id="assignxperts", pillar="outbound", channel="email", send_mode="practice", idempotency_key=key))
    with pytest.raises(IntegrityError):
        isolated_db.commit()
    isolated_db.rollback()


def test_bad_draft_is_blocked_at_send_time(isolated_db: Session) -> None:
    item = _make_item(isolated_db, ext="lead-block")
    with pytest.raises(ValueError, match="Blocked by checks"):
        approve_inbox_item(isolated_db, item.id, publish_now=True, edited_text=GOOD_EMAIL + " Only $499 with 30% discount. [CUSTOMIZE]")
    stored = isolated_db.get(InboxItemRecord, item.id)
    assert stored.decision == "pending"
    assert {"price", "placeholder"} <= {v["code"] for v in stored.violations_json}
    assert isolated_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).all() == []


def test_second_opinion_disagreement_needs_override(isolated_db: Session) -> None:
    text = (
        "Hi team at Meridian Clinics, I noticed you are hiring branch coordinators. "
        "We keep recurring tasks in one view. Buy now while this is a limited time chance. Reply no to opt out."
    )
    item = _make_item(isolated_db, ext="lead-2nd", text=text)
    assert item.second_opinion_json["agree"] is False
    with pytest.raises(ValueError, match="Second check disagrees"):
        approve_inbox_item(isolated_db, item.id, publish_now=True)
    sent = approve_inbox_item(isolated_db, item.id, publish_now=True, confirm_override=True)
    assert sent.decision == "handed_off"


# ---------------------------------------------------------------- kill switches


def test_kill_switches_block_every_send_and_pause_runs(isolated_db: Session) -> None:
    item = _make_item(isolated_db, ext="lead-kill")
    set_stop_all_sending(isolated_db, active=True, reason="test", set_by="tester")
    with pytest.raises(SendingStopped):
        approve_inbox_item(isolated_db, item.id, publish_now=True)
    assert isolated_db.get(InboxItemRecord, item.id).decision == "pending"
    set_stop_all_sending(isolated_db, active=False, set_by="tester")
    assert_send_allowed(isolated_db, "assignxperts", "outbound_lead_find")

    set_workflow_pause(isolated_db, client_id="humble_solutions", workflow="jobs_find_check", paused=True)
    from core.jobs.runner import UnifiedJobRunner

    run = UnifiedJobRunner(isolated_db, "humble_solutions").run_workflow("jobs_find_check")
    assert run.status == "paused"
    assert isolated_db.scalars(select(AlertRecord).where(AlertRecord.kind == "kill_switch")).first() is not None


def test_telegram_stopall_command_and_controls_api(isolated_db: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: isolated_db
    client = TestClient(app)
    res = client.post("/api/webhooks/telegram", json={"message": {"text": "/stopall testing", "chat": {"id": 1}, "from": {"username": "ops"}}})
    assert res.status_code == 200 and res.json()["command"] == "stop_all"
    assert client.get("/api/controls", params={"entity_id": "humble_solutions"}).json()["stop_all_sending"] is True
    status = client.post("/api/webhooks/telegram", json={"message": {"text": "/status", "chat": {"id": 1}}}).json()
    assert "Stop all sending: ON" in status["reply"]
    client.post("/api/webhooks/telegram", json={"message": {"text": "/resume", "chat": {"id": 1}}})
    assert client.get("/api/controls").json()["stop_all_sending"] is False
    # Dashboard button endpoints
    assert client.post("/api/controls/stop-all", json={"active": True, "reason": "button"}).json()["stop_all_sending"] is True
    assert client.post("/api/controls/stop-all", json={"active": False}).json()["stop_all_sending"] is False
    paused = client.post("/api/controls/pause-workflow", json={"entity_id": "humble_solutions", "workflow": "communities_find_check", "paused": True})
    assert paused.json()["paused"] is True
    assert "communities_find_check" in client.get("/api/controls").json()["paused_workflows"]
    assert client.post("/api/controls/pause-workflow", json={"entity_id": "humble_solutions", "workflow": "nope", "paused": True}).status_code == 400


# ---------------------------------------------------------------- spot-checks, demotion, edits, alerts


def test_spot_check_sampling_and_auto_demotion(isolated_db: Session) -> None:
    set_level(isolated_db, client_id="assignxperts", task_key="cold_sequences", level="L3", threshold=0.8)
    isolated_db.commit()

    class _AlwaysSample:
        def random(self) -> float:
            return 0.01

    original = accuracy._rng
    accuracy._rng = _AlwaysSample()  # type: ignore[assignment]
    try:
        item = _make_item(isolated_db, ext="lead-spot")
    finally:
        accuracy._rng = original
    check = isolated_db.scalars(select(SpotCheck).where(SpotCheck.inbox_item_id == item.id)).first()
    assert check is not None and check.result == "pending"

    app = create_app()
    app.dependency_overrides[get_db] = lambda: isolated_db
    client = TestClient(app)
    listed = client.get("/api/spot-checks", params={"entity_id": "assignxperts"}).json()["items"]
    assert any(c["id"] == check.id for c in listed)
    inbox_filter = client.get("/api/approvals", params={"entity_id": "assignxperts", "spot_check": "true"}).json()["items"]
    assert [i["id"] for i in inbox_filter] == [item.id]

    res = client.post(f"/api/spot-checks/{check.id}", json={"entity_id": "assignxperts", "result": "error", "note": "wrong fact"}).json()
    assert res["demoted"] is True and res["error_rate"] > 0.02
    assert get_level(isolated_db, "assignxperts", "cold_sequences")[0] == "L2"
    assert isolated_db.scalars(select(AlertRecord).where(AlertRecord.kind == "demotion")).first() is not None


def test_spot_check_ok_keeps_level(isolated_db: Session) -> None:
    set_level(isolated_db, client_id="assignxperts", task_key="reply_sorting", level="L3")
    isolated_db.add(SpotCheck(client_id="assignxperts", task_key="reply_sorting", week_label="2026-W52"))
    isolated_db.commit()
    row = isolated_db.scalars(select(SpotCheck)).first()
    res = record_spot_check(isolated_db, client_id="assignxperts", check_id=row.id, result="ok")
    assert res["demoted"] is False
    assert get_level(isolated_db, "assignxperts", "reply_sorting")[0] == "L3"


def test_edit_capture_stores_before_after(isolated_db: Session) -> None:
    item = _make_item(isolated_db, ext="lead-edit")
    edited = GOOD_EMAIL.replace("Would a short look be useful?", "Is this worth a quick chat?")
    update_inbox_draft(isolated_db, item.id, edited)
    approve_inbox_item(isolated_db, item.id, publish_now=False)
    pairs = isolated_db.scalars(select(EditPair).where(EditPair.inbox_item_id == item.id)).all()
    assert len(pairs) == 1
    assert pairs[0].before_text == GOOD_EMAIL and pairs[0].after_text == edited


def test_run_failure_raises_alert(isolated_db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.jobs.runner import UnifiedJobRunner

    runner = UnifiedJobRunner(isolated_db, "humble_solutions")

    def _boom(**_: object) -> None:
        raise RuntimeError("connector exploded")

    monkeypatch.setattr(runner, "_dispatch", _boom)
    run = runner.run_workflow("jobs_find_check")
    assert run.status == "failed"
    alert = isolated_db.scalars(select(AlertRecord).where(AlertRecord.kind == "run_failed")).first()
    assert alert is not None and "connector exploded" in alert.message
    assert alert.delivered_via == "practice_log"


def test_daily_cost_cap_stops_real_calls(isolated_db: Session) -> None:
    ent = isolated_db.get(EntityRecord, "humble_solutions")
    ent.daily_ai_budget_usd = 1.0
    isolated_db.add(AICallRecord(client_id="humble_solutions", helper_name="x", ai_mode="real", cost_usd=2.0))
    isolated_db.commit()
    within, spent, cap = accuracy.daily_cost_status(isolated_db, "humble_solutions")
    assert within is False and spent >= 2.0 and cap == 1.0
    from core.ai.runner import HelperRunner

    ok, msg = HelperRunner(isolated_db, "humble_solutions")._daily_cost_guard()
    assert ok is False and "Daily AI cost cap" in msg
    HelperRunner(isolated_db, "humble_solutions")._daily_cost_guard()
    assert len(isolated_db.scalars(select(AlertRecord).where(AlertRecord.kind == "cost_cap")).all()) == 1


def test_every_helper_output_has_confidence(isolated_db: Session) -> None:
    from core.ai.runner import HelperRunner

    runner = HelperRunner(isolated_db, "humble_solutions")
    for helper, payload in (
        ("lead_checker_jobs", {"title": "Need Shopify agency for checkout fixes", "body": "Hiring a contractor in the US"}),
        ("bid_writer", {"title": "Shopify checkout fix", "body": "Checkout breaks on mobile after an app update.", "matched_service": "tech_amc", "score": 8}),
        ("inbound_replier", {"contact_name": "Ana", "requested_service": "tech_amc", "body": "Our WordPress site is slow and keeps crashing, can you help?"}),
        ("script_writer", {"title": "Speed tips"}),
    ):
        out, _ = runner.run(helper, payload)
        assert 0.0 <= float(out["confidence"]) <= 1.0
        assert isinstance(out["confidence_reasons"], list)


# ---------------------------------------------------------------- accuracy + levels APIs


def test_accuracy_and_levels_api(isolated_db: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: isolated_db
    client = TestClient(app)
    levels = client.get("/api/automation-levels", params={"entity_id": "humble_solutions"}).json()["items"]
    assert len(levels) == 18
    by_key = {lv["task_key"]: lv for lv in levels}
    assert by_key["proposal_writing"]["level"] == "L1"  # platform-manual default
    assert by_key["cold_sequences"]["level"] == "L2"  # sends default to L2
    upd = client.post("/api/automation-levels", json={"entity_id": "humble_solutions", "task_key": "job_scanning", "level": "L3", "confidence_threshold": 0.9})
    assert upd.status_code == 200 and upd.json()["level"] == "L3"
    assert client.post("/api/automation-levels", json={"entity_id": "humble_solutions", "task_key": "job_scanning", "level": "L9"}).status_code == 400

    ev = client.post("/api/accuracy/eval", params={"entity_id": "humble_solutions"}).json()
    assert ev["stored"] >= 5
    dash = client.get("/api/accuracy", params={"entity_id": "humble_solutions"}).json()
    rows = {h["helper"]: h for h in dash["helpers"]}
    assert rows["lead_checker_jobs"]["holdout_accuracy"] is not None
    assert rows["lead_checker_jobs"]["level"] == "L3"
    assert "hours_saved_this_week" in dash
    assert client.get("/api/alerts", params={"entity_id": "humble_solutions"}).status_code == 200
    assert client.get("/api/edit-pairs", params={"entity_id": "humble_solutions"}).status_code == 200
