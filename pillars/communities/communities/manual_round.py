"""Daily manual round for private groups (FB groups, LinkedIn groups, Discord, anything marked manual).

Each target shows its link, cadence, when it was last checked, whether it is due, and how many threads
were captured from it today. "Mark checked" stamps the time (kept in a short log on the target).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import FindRecord
from core.models.scope import require_client_id, scoped_select
from pillars.communities.communities.common import PILLAR, as_utc, day_start, iso, utcnow
from pillars.communities.communities.watchlists import get_target, list_targets, target_to_dict

CADENCE_HOURS = {"4h": 4, "daily": 24, "weekly": 24 * 7}


def _captured_today(db: Session, client_id: str, now: datetime) -> list[FindRecord]:
    return list(
        db.scalars(
            scoped_select(FindRecord, client_id, FindRecord.pillar == PILLAR, FindRecord.origin == "manual", FindRecord.created_at >= day_start(now))
        ).all()
    )


def manual_round(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    captured = _captured_today(db, cid, cur)
    per_target: dict[int, int] = {}
    for f in captured:
        tid = (f.raw_json or {}).get("target_id")
        if tid is not None:
            per_target[int(tid)] = per_target.get(int(tid), 0) + 1
    items: list[dict[str, Any]] = []
    for row in list_targets(db, cid, manual=True, active_only=True):
        d = target_to_dict(row)
        last = as_utc(row.last_run_at)
        hours = CADENCE_HOURS.get(d["cadence"], 24)
        due = last is None or (cur - last) >= timedelta(hours=hours) or (d["cadence"] == "daily" and last < day_start(cur))
        d.update({
            "due": bool(due),
            "checked_today": bool(last and last >= day_start(cur)),
            "captured_today": per_target.get(row.id, 0),
            "next_due_at": iso(last + timedelta(hours=hours)) if last else None,
        })
        items.append(d)
    items.sort(key=lambda x: (not x["due"], x["name"].lower()))
    return {
        "items": items,
        "due_count": sum(1 for i in items if i["due"]),
        "checked_today": sum(1 for i in items if i["checked_today"]),
        "captured_today": len(captured),
        "total": len(items),
    }


def mark_checked(db: Session, client_id: str, target_id: int, *, by: str = "operator", note: str = "", now: datetime | None = None) -> dict[str, Any]:
    row = get_target(db, client_id, target_id)
    cur = as_utc(now) or utcnow()
    row.last_run_at = cur
    cfg = dict(row.config_json or {})
    cfg["checks"] = [*list(cfg.get("checks", [])), {"at": iso(cur), "by": by, "note": note[:300]}][-30:]
    row.config_json = cfg
    db.flush()
    return target_to_dict(row)
