"""Sprint 0 time audit: teammates log minutes per Section C task; summary gives hours/week per task and person."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.db.models import TimeLog
from core.models.scope import require_client_id, scoped_select
from core.workflow.tasks import TASKS, TASKS_BY_KEY


def _parse_date(value: str | None) -> str:
    if not value:
        return date.today().isoformat()
    try:
        return datetime.strptime(value.strip()[:10], "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError("Date must be YYYY-MM-DD") from exc


def add_time_log(
    db: Session,
    *,
    client_id: str,
    teammate: str,
    task_key: str,
    minutes: int,
    tool_used: str = "",
    log_date: str | None = None,
    note: str = "",
) -> TimeLog:
    cid = require_client_id(client_id)
    if task_key not in TASKS_BY_KEY:
        raise ValueError(f"Unknown task '{task_key}'. Use one of the 18 Section C task keys.")
    if not teammate.strip():
        raise ValueError("Teammate name is required")
    if minutes <= 0 or minutes > 24 * 60:
        raise ValueError("Minutes must be between 1 and 1440")
    row = TimeLog(
        client_id=cid,
        teammate=teammate.strip(),
        task_key=task_key,
        minutes=int(minutes),
        tool_used=tool_used.strip(),
        log_date=_parse_date(log_date),
        note=note.strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_time_logs(db: Session, client_id: str, limit: int = 200) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(TimeLog, cid).order_by(desc(TimeLog.log_date), desc(TimeLog.id)).limit(limit)).all()
    return [
        {
            "id": r.id,
            "client_id": r.client_id,
            "teammate": r.teammate,
            "task_key": r.task_key,
            "task_label": TASKS_BY_KEY.get(r.task_key, {}).get("label", r.task_key),
            "minutes": r.minutes,
            "tool_used": r.tool_used,
            "date": r.log_date,
            "note": r.note,
        }
        for r in rows
    ]


def time_audit_summary(db: Session, client_id: str, *, days: int | None = None) -> dict[str, Any]:
    """Hours per week per task and per person, averaged over the logged span (at least one week)."""
    cid = require_client_id(client_id)
    stmt = scoped_select(TimeLog, cid)
    if days:
        since = (date.today() - timedelta(days=days)).isoformat()
        stmt = stmt.where(TimeLog.log_date >= since)
    rows = db.scalars(stmt).all()
    if not rows:
        return {
            "client_id": cid,
            "weeks_covered": 0,
            "total_hours_per_week": 0.0,
            "by_task": [
                {"task_key": t["key"], "label": t["label"], "hours_per_week": 0.0, "estimate_hours_per_week": t["hours_before"], "entries": 0}
                for t in TASKS
            ],
            "by_person": [],
            "entries": 0,
        }
    dates = sorted({r.log_date for r in rows})
    span_days = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days + 1
    weeks = max(1.0, span_days / 7.0)

    task_min: dict[str, int] = defaultdict(int)
    task_n: dict[str, int] = defaultdict(int)
    person_min: dict[str, int] = defaultdict(int)
    person_tasks: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in rows:
        task_min[r.task_key] += r.minutes
        task_n[r.task_key] += 1
        person_min[r.teammate] += r.minutes
        person_tasks[r.teammate][r.task_key] += r.minutes

    by_task = [
        {
            "task_key": t["key"],
            "label": t["label"],
            "hours_per_week": round(task_min.get(t["key"], 0) / 60.0 / weeks, 2),
            "estimate_hours_per_week": t["hours_before"],
            "entries": task_n.get(t["key"], 0),
        }
        for t in TASKS
    ]
    by_person = [
        {
            "teammate": name,
            "hours_per_week": round(mins / 60.0 / weeks, 2),
            "top_tasks": [
                {"task_key": k, "hours_per_week": round(v / 60.0 / weeks, 2)}
                for k, v in sorted(person_tasks[name].items(), key=lambda kv: -kv[1])[:5]
            ],
        }
        for name, mins in sorted(person_min.items(), key=lambda kv: -kv[1])
    ]
    return {
        "client_id": cid,
        "weeks_covered": round(weeks, 2),
        "first_date": dates[0],
        "last_date": dates[-1],
        "total_hours_per_week": round(sum(task_min.values()) / 60.0 / weeks, 2),
        "by_task": by_task,
        "by_person": by_person,
        "entries": len(rows),
    }
