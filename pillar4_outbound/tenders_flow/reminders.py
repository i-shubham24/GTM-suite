"""Deadline reminders T-7 / T-3 / T-1 to the owner via Telegram (Practice Mode logs them), and the scheduler tick.

Idempotent per bid + offset: the sent offsets live on the bid (``raw_json["reminders"]``) and every message carries
``item_ref = tender:<find_id>:T-<n>``, so running the job twice never sends twice. When a bid is first seen
inside a window (for example 2 days before the end), only the nearest reminder (T-3) is sent.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import FindRecord, OpportunityRecord, RunRecord, TelegramMessageLog
from core.models.scope import require_client_id, scoped_select
from pillar4_outbound.tenders_flow.common import (
    IST,
    OWNER_ROLE,
    PILLAR,
    PULL_RUN,
    RAW_MARK,
    REMIND_RUN,
    REMINDER_OFFSETS,
    as_utc,
    clean_copy,
    get_settings,
    iso,
    parse_ist,
    tenders_active,
    utcnow,
)

REMIND_STATUSES = ("qualified", "drafted", "in_inbox", "approved", "handed_off")
DONE_STATUSES = ("sent", "replied", "won", "lost", "rejected", "skipped")


def deadline_state(find: FindRecord, opp: OpportunityRecord | None, *, now: datetime | None = None) -> dict[str, Any]:
    raw = find.raw_json or {}
    end = parse_ist(raw.get("deadline_ist")) or parse_ist((raw.get("listing") or {}).get("deadline"))
    cur = (as_utc(now) or utcnow()).astimezone(IST)
    status = opp.status if opp else "found"
    if end is None:
        return {"days_left": None, "hours_left": None, "overdue": False, "closed": False, "reminders_sent": sorted((raw.get("reminders") or {}).keys())}
    hours = (end - cur).total_seconds() / 3600
    closed = hours <= 0
    return {
        "days_left": round(hours / 24, 2), "hours_left": round(hours, 1), "closed": closed,
        "overdue": closed and status in REMIND_STATUSES,  # deadline passed while we were still deciding / preparing
        "reminders_sent": sorted((raw.get("reminders") or {}).keys()),
    }


def _already_logged(db: Session, cid: str, ref: str) -> bool:
    return db.scalars(scoped_select(TelegramMessageLog, cid, TelegramMessageLog.item_ref == ref)).first() is not None


def _owner(db: Session, cid: str) -> Any:
    try:
        from core.team.service import teammate_for_role

        return teammate_for_role(db, cid, OWNER_ROLE)
    except Exception:  # noqa: BLE001
        return None


def _send(db: Session, cid: str, ref: str, text: str) -> dict[str, Any]:
    from core.team.telegram import send_text

    row = send_text(db, client_id=cid, user=_owner(db, cid), kind="alert", text=clean_copy(text), item_ref=ref)
    return {"ref": ref, "delivered_via": row.delivered_via, "error": row.error}


def run_reminders(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    sent: list[dict[str, Any]] = []
    overdue: list[str] = []
    for find in db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all():
        raw = dict(find.raw_json or {})
        if not raw.get(RAW_MARK):
            continue
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)).first()
        if opp is None or opp.status in DONE_STATUSES:
            continue
        state = deadline_state(find, opp, now=cur)
        hours = state["hours_left"]
        if hours is None:
            continue
        log = dict(raw.get("reminders") or {})
        if state["overdue"]:
            overdue.append(find.external_id)
            ref = f"tender:{find.id}:overdue"
            if "overdue" not in log and not _already_logged(db, cid, ref):
                sent.append(_send(db, cid, ref, f"Overdue: bid {find.external_id} closed before it was submitted. {find.title[:120]}"))
                log["overdue"] = iso(cur)
        else:
            due = [k for k in REMINDER_OFFSETS if hours <= k * 24]
            if due:
                k = min(due)
                key = f"T-{k}"
                ref = f"tender:{find.id}:{key}"
                if key not in log and not _already_logged(db, cid, ref):
                    action = "Decide Bid or Skip" if opp.status in ("qualified", "drafted", "in_inbox") else "Finish the bid pack and submit on GeM by hand"
                    end = parse_ist(raw.get("deadline_ist"))
                    when = end.strftime("%d %b %Y %H:%M") + " IST" if end else "soon"
                    sent.append(_send(db, cid, ref, f"{key} reminder: bid {find.external_id} closes {when}. {action}. {find.title[:120]}"))
                    log[key] = iso(cur)
                for bigger in (o for o in REMINDER_OFFSETS if o > k):
                    log.setdefault(f"T-{bigger}", "superseded")
        if log != (raw.get("reminders") or {}):
            raw["reminders"] = log
            find.raw_json = raw
    db.flush()
    return {"sent": len(sent), "messages": sent, "overdue": overdue}


def _last_run_at(db: Session, cid: str, name: str) -> datetime | None:
    row = db.scalars(scoped_select(RunRecord, cid, RunRecord.workflow == name).order_by(RunRecord.started_at.desc())).first()
    return as_utc(row.started_at) if row else None


def pull_due(db: Session, cid: str, now: datetime) -> bool:
    """True when a pull slot (08:00 / 18:00 IST by default) has started and no pull ran since."""
    hours = sorted(int(h) for h in (get_settings(db, cid).get("pull_hours_ist") or [8, 18]))
    local = now.astimezone(IST)
    slots = [local.replace(hour=h, minute=0, second=0, microsecond=0) for h in hours]
    slots += [s - timedelta(days=1) for s in slots]
    started = [s for s in slots if s <= local]
    if not started:
        return False
    slot = max(started)
    last = _last_run_at(db, cid, PULL_RUN)
    return last is None or last < slot


def run_tenders_tick(db: Session, client_id: str, now: datetime | None = None) -> dict[str, Any]:
    """Scheduler entry point (call every 15-30 min). Pulls at the 08:00 and 18:00 IST slots, reminders every tick."""
    from pillar4_outbound.tenders_flow.sources import finish_run, run_tender_pull

    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    if not tenders_active(db, cid):
        return {"client_id": cid, "status": "skipped", "reason": "Govt Tenders is not active for this client."}
    out: dict[str, Any] = {"client_id": cid, "status": "completed", "pull": None}
    if pull_due(db, cid, cur):
        out["pull"] = run_tender_pull(db, cid, trigger="schedule", now=cur)
    started = time.perf_counter()
    rem = run_reminders(db, cid, now=cur)
    out["reminders"] = rem
    if rem["sent"]:
        finish_run(db, cid, REMIND_RUN, "schedule", {"sent": rem["sent"], "overdue": len(rem["overdue"])}, [], "completed",
                   f"{rem['sent']} deadline reminder(s) sent, {len(rem['overdue'])} overdue.", started, cur)
    return out
