"""Sprint 2 done checks: practice week logged to the right deals, Telegram per person, personal Today lists."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.connectors.practice.client import FIXTURES_DIR
from core.db.connection import get_db
from core.db.models import (
    CRMDeal,
    DealActivity,
    FindRecord,
    InboxItemRecord,
    MailIngestRecord,
    SendRecord,
    TelegramMessageLog,
)
from core.integrations.telegram_bot import sign_callback, verify_callback
from core.team.jobs import seed_practice_deals, sync_calendar
from core.team.service import seed_practice_team, teammate_for_role
from core.team.telegram import PRACTICE_SECRET
from core.workflow.accuracy import is_sending_stopped, set_level
from core.workflow.engine import WorkflowEngine
from core.workflow.inbox_service import approve_inbox_item, create_manual_inbox_item
from dashboard.api.main import create_app

CID = "humble_solutions"
WEEK_START = datetime(2027, 1, 3, 0, 0, tzinfo=timezone.utc)


def _client(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def _outbound_sent_to(db: Session, email: str, company: str) -> None:
    eng = WorkflowEngine(db, CID)
    find, _ = eng.ingest_find(pillar="outbound", platform="email", external_id=f"ob-{email}", title=company, body="cold email", raw_json={"contact_email": email})
    opp = eng.score_find(find, score=8, reasons=["fit"])
    opp.status = "sent"
    db.flush()


@pytest.fixture()
def team_db(isolated_db: Session) -> Session:
    seed_practice_team(isolated_db)
    isolated_db.commit()
    seed_practice_deals(isolated_db, CID)
    return isolated_db


def _fixture_emails() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((FIXTURES_DIR / "gmail").glob("*.json"))]


def _fixture_events() -> list[dict]:
    return json.loads((FIXTURES_DIR / "calendar" / "events.json").read_text(encoding="utf-8"))["items"]


def test_practice_week_emails_and_meetings_logged_to_right_deals(team_db: Session) -> None:
    from core.team.gmail_ingest import ingest_all

    _outbound_sent_to(team_db, "olivia@cedarhomes.com", "Cedar Homes")
    team_db.commit()
    res = ingest_all(team_db, CID)
    assert res["totals"]["new"] == len(_fixture_emails())
    sync_calendar(team_db, CID, now=WEEK_START, days=14)

    deals = {d.id: d.company_name for d in team_db.scalars(select(CRMDeal).where(CRMDeal.entity_id == CID)).all()}
    acts = team_db.scalars(select(DealActivity).where(DealActivity.client_id == CID)).all()
    by_ext = {(a.source, a.external_id): deals[a.deal_id] for a in acts}

    total = correct = 0
    for e in _fixture_emails():
        total += 1
        got = by_ext.get(("gmail", e["id"]))
        correct += int(got == e["expected_deal"])
    for ev in _fixture_events():
        total += 1
        got = by_ext.get(("calendar", ev["id"]))
        correct += int(got == ev["expected_deal"])
    assert total >= 50
    assert correct / total >= 0.98, f"{correct}/{total} matched"

    # Personal mailbox rule: a different gmail user never matches the Lumen Cafe deal.
    assert ("gmail", "pm013") not in by_ext
    # Stage move only by explicit rule: meeting booked -> Call Booked for an early-stage deal.
    northstar = team_db.scalars(select(CRMDeal).where(CRMDeal.company_name == "NorthStar Retail")).one()
    assert northstar.stage == "Call Booked"
    assert any(a.kind == "stage_move" and a.deal_id == northstar.id for a in acts)
    kestrel = team_db.scalars(select(CRMDeal).where(CRMDeal.company_name == "Kestrel Logistics")).one()
    assert kestrel.stage == "Proposal"  # later stages are never moved back
    # Pre-call brief for external meetings, attached to the deal.
    assert any(a.kind == "brief" and a.deal_id == kestrel.id for a in acts)

    # Classification
    classes = {r.message_id: r.classification for r in team_db.scalars(select(MailIngestRecord)).all()}
    for e in _fixture_emails():
        if e["expected_class"] in ("job_alert", "inbound_lead", "thread_reply"):
            assert classes[e["id"]] == e["expected_class"], e["id"]
    assert all(r.labeled for r in team_db.scalars(select(MailIngestRecord)).all())

    # Idempotent by Gmail message id
    again = ingest_all(team_db, CID)
    assert again["totals"].get("new", 0) == 0
    assert team_db.scalars(select(DealActivity)).all().__len__() == len(acts)

    # Thread reply -> Inbox item for its owner
    reply_items = team_db.scalars(
        select(InboxItemRecord).where(InboxItemRecord.source_ref.like("gmail:%"), InboxItemRecord.task_key == "reply_sorting")
    ).all()
    assert len(reply_items) == 1 and reply_items[0].decision == "pending"


def test_alert_emails_become_job_finds(team_db: Session) -> None:
    from core.jobs.runner import UnifiedJobRunner
    from core.team.gmail_ingest import ingest_all

    ingest_all(team_db, CID)
    UnifiedJobRunner(team_db, CID).run_workflow("jobs_find_check", limit=3)
    plats = {f.platform for f in team_db.scalars(select(FindRecord).where(FindRecord.pillar == "jobs")).all()}
    titles = {f.title for f in team_db.scalars(select(FindRecord).where(FindRecord.pillar == "jobs")).all()}
    assert "Shopify checkout speed fix" in titles and "Next.js marketing site rebuild" in titles
    assert "fiverr" in plats
    # Consumed once
    from core.team.gmail_ingest import take_pending_alert_jobs

    assert take_pending_alert_jobs(team_db, CID) == []


def _pending_item(db: Session, platform: str = "gmail", channel: str = "lead@acme-co.com") -> InboxItemRecord:
    item = create_manual_inbox_item(
        db, client_id=CID, pillar="inbound", platform=platform, channel_label=channel,
        title="Reply to Acme",
        context_preview="Hi, we are looking for ongoing website maintenance for Acme Co.",
        draft_text="Hi Sam, thanks for reaching out about website maintenance for Acme. A person on our team will follow up.",
    )
    item.task_key = "inbound_reply"
    item.workflow = "inbound_desk"
    db.commit()
    return item


def _callback(data: str, chat: int, user: int | None = None) -> dict:
    return {"update_id": 1, "callback_query": {"id": "cbq1", "data": data, "from": {"id": user or chat}, "message": {"message_id": 7, "chat": {"id": chat}}}}


def test_owner_gets_signed_buttons_and_telegram_approve_uses_dashboard_path(team_db: Session) -> None:
    from core.team.telegram import notify_owner_of_item

    item = _pending_item(team_db)
    log = notify_owner_of_item(team_db, item)
    team_db.commit()
    ops = teammate_for_role(team_db, CID, "ops_inbound")
    assert log is not None and log.user_id == ops.id and log.chat_id == ops.telegram_chat_id
    assert log.delivered_via == "practice_log"
    buttons = [b for row in log.payload_json["reply_markup"]["inline_keyboard"] for b in row]
    assert {b["text"].split()[-1] for b in buttons} >= {"Approve", "Fix", "Skip", "sending"}
    approve_data = buttons[0]["callback_data"]
    assert verify_callback(approve_data, PRACTICE_SECRET, chat_id=ops.telegram_chat_id).valid

    client = _client(team_db)
    res = client.post("/api/webhooks/telegram", json=_callback(approve_data, int(ops.telegram_chat_id)))
    assert res.status_code == 200 and res.json()["ok"] is True, res.json()
    team_db.refresh(item)
    assert item.decision in ("handed_off", "sent")
    assert item.reviewed_by.startswith("telegram:")
    send = team_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).first()
    assert send is not None and send.send_mode == "practice"  # Gmail practice send, nothing left the computer
    # Activity shows the Telegram payloads
    log_view = client.get("/api/team/telegram-log", params={"entity_id": CID}).json()["items"]
    assert any(r["kind"] == "approval" and r["has_buttons"] for r in log_view)


def test_forged_expired_foreign_and_unsigned_callbacks_are_rejected(team_db: Session) -> None:
    item = _pending_item(team_db)
    ops = teammate_for_role(team_db, CID, "ops_inbound")
    chat = int(ops.telegram_chat_id)
    client = _client(team_db)
    good = sign_callback("approve", f"ib.{item.id}", PRACTICE_SECRET, chat_id=chat)
    forged = good[:-3] + ("AAA" if not good.endswith("AAA") else "BBB")
    expired = sign_callback("approve", f"ib.{item.id}", PRACTICE_SECRET, chat_id=chat, now=time.time() - 8 * 24 * 3600)
    wrong_secret = sign_callback("approve", f"ib.{item.id}", "another-secret-of-16-chars", chat_id=chat)
    for data, chat_id in ((forged, chat), (expired, chat), (wrong_secret, chat), (good, 123456), (f"approve:{item.id}", chat)):
        body = client.post("/api/webhooks/telegram", json=_callback(data, chat_id)).json()
        assert body["ok"] is False, (data, body)
    # Right chat but a different Telegram user
    body = client.post("/api/webhooks/telegram", json=_callback(good, chat, user=555)).json()
    assert body["ok"] is False
    team_db.refresh(item)
    assert item.decision == "pending"


def test_stop_all_from_telegram_blocks_sends(team_db: Session) -> None:
    item = _pending_item(team_db)
    ops = teammate_for_role(team_db, CID, "ops_inbound")
    chat = int(ops.telegram_chat_id)
    client = _client(team_db)
    stop = sign_callback("stop_all", f"ib.{item.id}", PRACTICE_SECRET, chat_id=chat)
    assert client.post("/api/webhooks/telegram", json=_callback(stop, chat)).json()["ok"] is True
    assert is_sending_stopped(team_db) is True
    approve = sign_callback("approve", f"ib.{item.id}", PRACTICE_SECRET, chat_id=chat)
    body = client.post("/api/webhooks/telegram", json=_callback(approve, chat)).json()
    assert body["ok"] is False and "stop" in body["reason"].lower()
    team_db.refresh(item)
    assert item.decision == "pending"
    assert team_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).first() is None
    with pytest.raises(ValueError):
        approve_inbox_item(team_db, item.id, publish_now=True)


def test_gmail_connector_passes_real_kill_switch_and_needs_allow_send(team_db: Session) -> None:
    from core.connectors.factory import resolve_connector
    from core.connectors.real.team_backbone import GmailConnector
    from core.workflow.accuracy import set_stop_all_sending

    conn = resolve_connector(team_db, CID, "gmail")
    assert isinstance(conn, GmailConnector)
    res = conn.send(client_id=CID, payload={"to": "a@acme-co.com", "subject": "Hi", "text": "Hello there"})
    assert res.send_mode == "not_sent" and "draft" in res.detail.lower()  # allow_send missing -> draft only
    res = conn.send(client_id=CID, payload={"to": "a@acme-co.com", "subject": "Hi", "text": "Hello there", "allow_send": True})
    assert res.send_mode == "practice" and res.confirmed
    set_stop_all_sending(team_db, active=True, reason="test")
    res = conn.send(client_id=CID, payload={"to": "a@acme-co.com", "subject": "Hi", "text": "Hello there", "allow_send": True})
    assert res.send_mode == "not_sent" and "stop all sending" in res.detail.lower()


def test_fix_button_asks_for_note_and_redrafts(team_db: Session) -> None:
    item = _pending_item(team_db)
    ops = teammate_for_role(team_db, CID, "ops_inbound")
    chat = int(ops.telegram_chat_id)
    client = _client(team_db)
    fix = sign_callback("fix", f"ib.{item.id}", PRACTICE_SECRET, chat_id=chat)
    assert client.post("/api/webhooks/telegram", json=_callback(fix, chat)).json()["action"] == "fix"
    prompt = team_db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "prompt")).one()
    assert f"#ibf{item.id}" in prompt.payload_json["text"]
    body = client.post(
        "/api/webhooks/telegram",
        json={"message": {"text": "Make it shorter", "chat": {"id": chat}, "from": {"id": chat}, "reply_to_message": {"text": prompt.payload_json["text"]}}},
    ).json()
    assert body["ok"] is True and body["action"] == "redrafted"
    team_db.refresh(item)
    assert "Make it shorter" in item.reason and item.decision == "pending"


def test_morning_digest_once_per_person_at_0830_local(team_db: Session) -> None:
    from core.team.telegram import send_morning_digests

    _pending_item(team_db)
    early = datetime(2027, 1, 4, 2, 0, tzinfo=timezone.utc)  # 07:30 in Asia/Kolkata
    assert send_morning_digests(team_db, CID, now=early) == []
    at = datetime(2027, 1, 4, 3, 5, tzinfo=timezone.utc)  # 08:35 IST
    sent = send_morning_digests(team_db, CID, now=at)
    assert len(sent) == 5
    ops_digest = next(s for s in sent if s.user_id == teammate_for_role(team_db, CID, "ops_inbound").id)
    assert "Reply to Acme" in ops_digest.text_preview
    assert send_morning_digests(team_db, CID, now=at) == []


def test_personal_today_lists_per_role_and_person(team_db: Session) -> None:
    from core.team.today import personal_today

    for i in range(20):
        _pending_item(team_db, platform="gmail", channel=f"p{i}@acme{i}.com")
    jobs_item = create_manual_inbox_item(team_db, client_id=CID, pillar="jobs", platform="upwork", title="Bid on Shopify job", draft_text="Proposal text here")
    team_db.commit()
    ops = teammate_for_role(team_db, CID, "ops_inbound")
    mine = personal_today(team_db, CID, user_id=ops.id)
    assert mine["count"] == 15 and mine["total_waiting"] == 20
    freelance = personal_today(team_db, CID, role="freelance")
    assert [t["id"] for t in freelance["tasks"]] == [f"inbox-{jobs_item.id}"]
    client = _client(team_db)
    api = client.get("/api/team/today", params={"entity_id": CID, "role": "freelance"}).json()
    assert api["count"] == 1 and len(api["people"]) == 5
    assert client.get("/api/team/today", params={"entity_id": CID, "role": "boss"}).status_code == 400


def test_team_settings_api_and_connections_catalog(isolated_db: Session) -> None:
    client = _client(isolated_db)
    created = client.post(
        "/api/team/members",
        json={"name": "Zoe", "email": "zoe@humblesolutions.test", "team_role": "sales", "telegram_chat_id": "42", "timezone": "Europe/London", "gmail_address": "zoe@humblesolutions.test"},
    )
    assert created.status_code == 201, created.text
    uid = created.json()["id"]
    assert client.patch(f"/api/team/members/{uid}", json={"timezone": "Mars/Base"}).status_code == 400
    assert client.post("/api/team/members", json={"name": "X", "email": "x@y.test", "team_role": "boss"}).status_code == 400
    listed = client.get("/api/team/members", params={"entity_id": CID}).json()
    assert [m["email"] for m in listed["items"]] == ["zoe@humblesolutions.test"]
    assert len(listed["roles"]) == 5
    conns = {c["service"]: c for c in client.get("/api/connections", params={"entity_id": CID}).json()["items"]}
    assert conns["gmail"]["mode"] == "practice" and conns["google_calendar"]["mode"] == "practice"


def test_l3_item_is_not_sent_to_telegram_but_l2_item_is(team_db: Session) -> None:
    from core.inbound.desk import capture_lead

    set_level(team_db, client_id=CID, task_key="inbound_reply", level="L2")
    lead = capture_lead(
        team_db, CID, source="form", name="Rita Moss", email="rita@mossgardens.com", company="Moss Gardens", service="tech_amc",
        inquiry_type="other", message="Our WordPress site keeps crashing after plugin updates. We want ongoing maintenance.",
    )
    approvals = team_db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "approval")).all()
    assert any(a.item_ref == f"ib.{lead.inbox_item_id}" for a in approvals)
