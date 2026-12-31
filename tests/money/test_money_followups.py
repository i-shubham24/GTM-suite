"""Stale deals, proposals without a reply and AMC renewals: detection, no duplicates, L2 drafts, kill switch."""

from __future__ import annotations

from datetime import timedelta

import pytest
from money_helpers import CID, OTHER, add_deal, days_ago, team
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.crm.activity import log_activity
from core.db.models import DealFollowUp, InboxItemRecord, SendRecord
from core.money.common import save_rules, utcnow
from core.money.followups import detect_followups, list_followups, run_followup_check
from core.team.today import personal_today
from core.workflow.accuracy import SendingStopped, set_stop_all_sending
from core.workflow.inbox_service import approve_inbox_item


def _reasons(db: Session) -> dict[int, str]:
    return {h["deal_id"]: h["reason"] for h in detect_followups(db, CID)}


def test_detection_rules(db: Session) -> None:
    stale = add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Replied", at=days_ago(8))
    fresh = add_deal(db, company_name="Fresh Corp", contact_email="b@freshcorp.io", stage="Replied", at=days_ago(8))
    log_activity(db, client_id=CID, deal=fresh, kind="email_out", source="gmail", external_id="m1", occurred_at=days_ago(2))
    young = add_deal(db, company_name="Young Corp", contact_email="c@youngcorp.io", stage="Lead", at=days_ago(6))
    prop = add_deal(db, company_name="Proposal Corp", contact_email="d@proposalcorp.io", stage="Proposal", at=days_ago(6))
    prop_replied = add_deal(db, company_name="Replied Corp", contact_email="e@repliedcorp.io", stage="Proposal", at=days_ago(9))
    log_activity(db, client_id=CID, deal=prop_replied, kind="email_in", source="gmail", external_id="m2", occurred_at=days_ago(1))
    renew = add_deal(db, company_name="Renew Corp", contact_email="f@renewcorp.io", stage="Won", mrr=300, at=days_ago(300), amc_renewal_date=utcnow() + timedelta(days=20))
    far = add_deal(db, company_name="Far Corp", contact_email="g@farcorp.io", stage="Won", mrr=300, at=days_ago(300), amc_renewal_date=utcnow() + timedelta(days=60))
    derived = add_deal(db, company_name="Derived Corp", contact_email="h@derivedcorp.io", stage="Won", mrr=150, at=days_ago(350), won_at=days_ago(350))
    lost = add_deal(db, company_name="Lost Corp", contact_email="i@lostcorp.io", stage="Lost", at=days_ago(40))
    other = add_deal(db, cid=OTHER, company_name="Other Stale", contact_email="j@otherstale.io", stage="Lead", at=days_ago(30))
    db.commit()

    got = _reasons(db)
    assert got[stale.id] == "stale_deal"
    assert got[prop.id] == "proposal_no_reply"
    assert got[renew.id] == "amc_renewal"
    assert got[derived.id] == "amc_renewal"  # 12 months after the win, within 30 days
    for d in (fresh, young, prop_replied, far, lost, other):
        assert d.id not in got

    # Rules per client: a longer stale window removes the stale hit.
    save_rules(db, CID, {"stale_days": 10})
    db.commit()
    assert stale.id not in _reasons(db)


def test_no_duplicate_alerts_and_cooldown(db: Session) -> None:
    team(db)
    deal = add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Replied", at=days_ago(9))
    first = run_followup_check(db, CID)
    db.commit()
    assert first["created"] == 1 and first["drafted"] == 1
    second = run_followup_check(db, CID)
    db.commit()
    assert second["created"] == 0 and second["skipped"] == 1
    assert db.scalar(select(func.count(DealFollowUp.id))) == 1
    assert db.scalar(select(func.count(InboxItemRecord.id)).where(InboxItemRecord.task_key == "stale_deal_chasing")) == 1

    # Marked done, then the deal stalls on a new anchor inside the cooldown: still no new alert.
    row = db.scalars(select(DealFollowUp)).first()
    row.status = "done"
    db.commit()
    assert run_followup_check(db, CID, now=utcnow() + timedelta(days=3))["created"] == 0
    # After the cooldown a fresh alert is allowed.
    assert run_followup_check(db, CID, now=utcnow() + timedelta(days=8))["created"] == 1
    _ = deal


def test_draft_goes_to_inbox_at_l2_and_never_sends_on_its_own(db: Session) -> None:
    team(db)
    deal = add_deal(db, company_name="Proposal Corp", contact_name="Lee Park", contact_email="lee@proposalcorp.io", stage="Proposal", at=days_ago(6), account_owner="sales")
    run_followup_check(db, CID)
    db.commit()
    item = db.scalars(select(InboxItemRecord).where(InboxItemRecord.task_key == "stale_deal_chasing")).one()
    assert item.decision == "pending" and item.automation_level == "L2"
    assert item.send_mode == "not_sent" and item.workflow == "money_followups"
    assert item.channel_label == "lee@proposalcorp.io" and item.platform == "gmail"
    assert "Lee" in item.draft_text and "proposal" in item.draft_text.lower()
    assert "\u2014" not in item.draft_text
    assert item.violations_json == []  # passes the validators
    assert db.scalar(select(func.count(SendRecord.id))) == 0

    # It shows on the owner's (sales) Today list as an approval; the follow-up row is open.
    today = personal_today(db, CID, role="sales")
    assert any(t["id"] == f"inbox-{item.id}" for t in today["tasks"])
    rows = list_followups(db, CID)
    assert rows[0]["deal_id"] == deal.id and rows[0]["draft_status"] == "pending" and rows[0]["owner_name"].startswith("Ravi")


def test_no_contact_email_gives_today_task_only(db: Session) -> None:
    team(db)
    add_deal(db, company_name="Mystery Corp", contact_email="", stage="Lead", at=days_ago(12), account_owner="founder")
    res = run_followup_check(db, CID)
    db.commit()
    assert res["created"] == 1 and res["drafted"] == 0
    today = personal_today(db, CID, role="founder")
    assert any(t["id"].startswith("followup-") and t["target_tab"] == "money" for t in today["tasks"])


def test_kill_switch_blocks_sending_and_approval_goes_through_inbox_service(db: Session) -> None:
    team(db)
    add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Replied", at=days_ago(9))
    run_followup_check(db, CID)
    db.commit()
    item = db.scalars(select(InboxItemRecord).where(InboxItemRecord.task_key == "stale_deal_chasing")).one()

    set_stop_all_sending(db, active=True, reason="test")
    with pytest.raises(SendingStopped):
        approve_inbox_item(db, item.id, publish_now=True, reviewed_by="tester")
    db.rollback()
    assert db.scalar(select(func.count(SendRecord.id))) == 0

    set_stop_all_sending(db, active=False)
    approved = approve_inbox_item(db, item.id, publish_now=True, reviewed_by="tester")
    assert approved.decision != "sent"  # practice Gmail: handed off, never marked sent
    assert approved.send_mode in ("practice", "manual")
    # A retry never sends twice (idempotency key).
    again = approve_inbox_item(db, item.id, publish_now=True, reviewed_by="tester")
    assert "duplicate_blocked" in (again.publish_result_json or {})
    assert list_followups(db, CID, status="done")[0]["draft_status"] == approved.decision
