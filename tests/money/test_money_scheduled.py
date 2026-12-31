"""Scheduler due logic: Monday 09:00 in each person's time zone, daily checks, 1st of the month, pause flags."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from money_helpers import CID, add_deal, days_ago, partner, team
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.crm.service import update_deal_stage
from core.db.models import DealFollowUp, TelegramMessageLog, UserAccount
from core.money.scheduled import payout_reminder_month_due, run_money_tick, weekly_report_week_due
from core.workflow.accuracy import set_stop_all_sending, set_workflow_pause

IST = ZoneInfo("Asia/Kolkata")
NY = ZoneInfo("America/New_York")


def test_weekly_due_only_monday_from_9_local() -> None:
    assert weekly_report_week_due(datetime(2027, 1, 4, 9, 0, tzinfo=IST)) == "2026-W53"  # Monday 09:00 -> last week
    assert weekly_report_week_due(datetime(2027, 1, 4, 8, 59, tzinfo=IST)) is None
    assert weekly_report_week_due(datetime(2027, 1, 3, 12, 0, tzinfo=IST)) is None  # Sunday
    assert weekly_report_week_due(datetime(2027, 1, 5, 9, 0, tzinfo=IST)) is None  # Tuesday
    assert weekly_report_week_due(datetime(2027, 1, 11, 17, 0, tzinfo=NY)) == "2027-W01"


def test_monthly_due_on_the_1st_from_9_local() -> None:
    assert payout_reminder_month_due(datetime(2027, 2, 1, 9, 30, tzinfo=IST)) == "2027-02"
    assert payout_reminder_month_due(datetime(2027, 2, 1, 7, 0, tzinfo=IST)) is None
    assert payout_reminder_month_due(datetime(2027, 2, 2, 10, 0, tzinfo=IST)) is None


def test_tick_sends_report_per_timezone_once(db: Session) -> None:
    team(db)
    sales = db.scalars(select(UserAccount).where(UserAccount.team_role == "sales")).one()
    sales.timezone = "America/New_York"
    db.commit()
    # Monday 04:00 UTC = 09:30 IST (founder due) but Sunday 23:00 in New York (sales not due).
    t1 = datetime(2027, 1, 4, 4, 0, tzinfo=timezone.utc)
    run_money_tick(db, CID, now=t1)
    logs = db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "weekly_report")).all()
    assert [l.user_id for l in logs] != [] and all(l.user_id != sales.id for l in logs) and len(logs) == 1
    run_money_tick(db, CID, now=t1)  # same tick again: nothing new
    assert db.scalar(select(func.count(TelegramMessageLog.id)).where(TelegramMessageLog.kind == "weekly_report")) == 1
    # Monday 14:30 UTC = 09:30 in New York: sales gets it now.
    run_money_tick(db, CID, now=datetime(2027, 1, 4, 14, 30, tzinfo=timezone.utc))
    users = {l.user_id for l in db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "weekly_report")).all()}
    assert sales.id in users and len(users) == 2
    assert all(l.item_ref == f"weekly:{CID}:2026-W53" for l in db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "weekly_report")))


def test_kill_switch_holds_messages_and_pause_stops_jobs(db: Session) -> None:
    team(db)
    add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Lead", at=days_ago(30))
    set_stop_all_sending(db, active=True)
    monday = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
    out = run_money_tick(db, CID, now=monday)
    assert out["held"] and db.scalar(select(func.count(TelegramMessageLog.id)).where(TelegramMessageLog.kind == "weekly_report")) == 0
    assert out["followups"] is not None  # drafts are still prepared (never sent)
    set_stop_all_sending(db, active=False)
    set_workflow_pause(db, client_id=CID, workflow="money_weekly_report", paused=True)
    run_money_tick(db, CID, now=monday)
    assert db.scalar(select(func.count(TelegramMessageLog.id)).where(TelegramMessageLog.kind == "weekly_report")) == 0
    set_workflow_pause(db, client_id=CID, workflow="money_weekly_report", paused=False)
    run_money_tick(db, CID, now=monday)
    assert db.scalar(select(func.count(TelegramMessageLog.id)).where(TelegramMessageLog.kind == "weekly_report")) == 2


def test_daily_followups_and_first_of_month_reminder(db: Session) -> None:
    team(db)
    add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Lead", at=days_ago(30))
    p = partner(db)
    d = add_deal(db, company_name="Partner Win", contact_email="b@partnerwin.io", stage="Proposal", deal_value=1000, partner_id=p.id)
    update_deal_stage(db, d.id, stage="Won")
    first = datetime(2027, 2, 1, 4, 0, tzinfo=timezone.utc)  # 09:30 IST on the 1st
    out = run_money_tick(db, CID, now=first)
    assert out["payout_reminders"] == 1
    assert db.scalar(select(func.count(DealFollowUp.id))) == 1
    again = run_money_tick(db, CID, now=first)
    assert again["payout_reminders"] == 0 and again["followups"] is None  # daily cadence
    ops = db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "payout_reminder")).all()
    assert len(ops) == 1 and ops[0].item_ref == f"payout:{CID}:2027-02"
