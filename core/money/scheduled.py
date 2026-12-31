"""Worker hook for the money jobs (called once per tick per active client from ``workers/scheduler.py``).

- Monday report: Mondays from 09:00 in each recipient's own time zone (founder + sales), once per person
  per week, for the week that just ended.
- Stale deals + renewals: once a day.
- Commissions: monthly rows (idempotent, daily sweep) and the payout reminder to Ops on the 1st of the
  month from 09:00 in their time zone, once per person per month.

Pause flags (``pause:money_*``) stop a job; "Stop all sending" holds the Telegram messages (they go out on
a later tick the same day once sending is back on). Follow-up drafts are still prepared, never sent.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from core.db.models import RunRecord, TelegramMessageLog
from core.models.scope import require_client_id, scoped_select
from core.money.common import (
    WF_COMMISSIONS,
    WF_FOLLOWUPS,
    WF_REPORT,
    aware,
    month_label,
    recipients_for_roles,
    utcnow,
)
from core.team.service import safe_zone
from core.workflow.accuracy import is_sending_stopped, is_workflow_paused

REPORT_HOUR = 9
REMINDER_HOUR = 9
FOLLOWUP_CADENCE_MIN = 24 * 60
COMMISSION_CADENCE_MIN = 24 * 60


def weekly_report_week_due(local_now: datetime, *, hour: int = REPORT_HOUR) -> str | None:
    """The week label to send if it is Monday at or after ``hour`` local time, else None.

    The label is the ISO week that just ended (the previous Monday to Sunday, by the local date).
    """
    if local_now.weekday() != 0 or local_now.hour < hour:
        return None
    last_monday: date = local_now.date() - timedelta(days=7)
    iso_cal = last_monday.isocalendar()
    return f"{iso_cal[0]}-W{iso_cal[1]:02d}"


def payout_reminder_month_due(local_now: datetime, *, hour: int = REMINDER_HOUR) -> str | None:
    """'YYYY-MM' on the 1st of the month at or after ``hour`` local time, else None."""
    if local_now.day != 1 or local_now.hour < hour:
        return None
    return f"{local_now.year:04d}-{local_now.month:02d}"


def _already_sent(db: Session, user_id: int, kind: str, ref: str) -> bool:
    return db.scalars(
        select(TelegramMessageLog.id).where(
            TelegramMessageLog.user_id == user_id, TelegramMessageLog.kind == kind, TelegramMessageLog.item_ref == ref
        )
    ).first() is not None


def _due(db: Session, cid: str, workflow: str, minutes: int, now: datetime) -> bool:
    last = db.scalars(scoped_select(RunRecord, cid, RunRecord.workflow == workflow).order_by(desc(RunRecord.id)).limit(1)).first()
    if last is None or last.started_at is None:
        return True
    return now - aware(last.started_at) >= timedelta(minutes=minutes)


def run_money_tick(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    from core.money.commissions import run_monthly_commissions, send_payout_reminders
    from core.money.followups import run_followup_check
    from core.money.hooks import sweep_recent_wins
    from core.money.report import REPORT_ROLES, send_weekly_report

    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    stopped = is_sending_stopped(db)
    out: dict[str, Any] = {"weekly_report": [], "followups": None, "commissions": None, "payout_reminders": 0, "held": []}

    # 1. Monday report per recipient time zone.
    if not is_workflow_paused(db, cid, WF_REPORT):
        by_week: dict[str, list] = {}
        for user in recipients_for_roles(db, cid, REPORT_ROLES):
            week = weekly_report_week_due(cur.astimezone(safe_zone(user.timezone)))
            if week is None or _already_sent(db, user.id, "weekly_report", f"weekly:{cid}:{week}"):
                continue
            by_week.setdefault(week, []).append(user)
        for week, users in by_week.items():
            if stopped:
                out["held"].append(f"weekly_report:{week}")
                continue
            res = send_weekly_report(db, cid, week, users=users, trigger="schedule")
            out["weekly_report"].append({"week": week, "delivered": len(res["delivered"])})

    # 2. Stale deals, proposals without a reply, AMC renewals (daily).
    if not is_workflow_paused(db, cid, WF_FOLLOWUPS) and _due(db, cid, WF_FOLLOWUPS, FOLLOWUP_CADENCE_MIN, cur):
        out["followups"] = run_followup_check(db, cid, now=cur, trigger="schedule")["summary"]

    # 3. Commission rows (daily, idempotent) + payout reminder on the 1st.
    if not is_workflow_paused(db, cid, WF_COMMISSIONS):
        if _due(db, cid, WF_COMMISSIONS, COMMISSION_CADENCE_MIN, cur):
            res = run_monthly_commissions(db, cid, now=cur)
            sweep = sweep_recent_wins(db, cid, now=cur)
            db.add(RunRecord(
                client_id=cid, workflow=WF_COMMISSIONS, trigger="schedule", status="completed",
                counts_json={"found": res["created"] + sweep["commissions_created"], "drafted": sweep["case_study_drafts"]},
                summary=f"Commissions: {res['created'] + sweep['commissions_created']} new row(s) for {res['period']}; {sweep['case_study_drafts']} case-study draft(s)",
                started_at=cur, finished_at=utcnow(), duration_ms=1,
            ))
            out["commissions"] = res["created"] + sweep["commissions_created"]
        ops_due: dict[str, list] = {}
        for user in recipients_for_roles(db, cid, ("ops_inbound",)):
            month = payout_reminder_month_due(cur.astimezone(safe_zone(user.timezone)))
            if month is None or _already_sent(db, user.id, "payout_reminder", f"payout:{cid}:{month}"):
                continue
            ops_due.setdefault(month, []).append(user)
        for month, users in ops_due.items():
            if stopped:
                out["held"].append(f"payout_reminder:{month}")
                continue
            out["payout_reminders"] += len(send_payout_reminders(db, cid, month, users=users))

    db.commit()
    out["month"] = month_label(cur)
    return out
