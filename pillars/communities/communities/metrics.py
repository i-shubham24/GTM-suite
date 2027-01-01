"""Communities numbers: threads found, % qualified, replies posted/day, reply-to-conversation rate,
conversations -> deals, per client and per teammate. Plus live counts for the 7-step workflow board.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select
from pillars.communities.communities.common import PILLAR, TRACKER_INBOX_WORKFLOW, as_utc, utcnow
from pillars.communities.communities.tracker import tracker_rows
from pillars.communities.communities.urls import platform_label


def _rate(n: int, d: int) -> float:
    return round(n / d, 3) if d else 0.0


def communities_metrics(db: Session, client_id: str, *, days: int = 7, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    since = cur - timedelta(days=days)
    finds = [f for f in db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all() if (as_utc(f.created_at) or cur) >= since]
    find_ids = {f.id for f in finds}
    opps = [o for o in db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR)).all() if o.find_id in find_ids]
    qualified = [o for o in opps if o.status not in ("found", "skipped")]
    traps = [f for f in finds if ((f.raw_json or {}).get("score") or {}).get("trap")]

    sends = [
        s for s in db.scalars(scoped_select(SendRecord, cid, SendRecord.pillar == PILLAR, SendRecord.send_mode == "manual", SendRecord.live_url != "")).all()
        if (as_utc(s.sent_at) or cur) >= since
    ]
    send_opp = {s.opportunity_id for s in sends}
    trackers = [t for t in tracker_rows(db, cid) if t.opportunity_id in send_opp]
    conversations = [t for t in trackers if t.replied]
    deals = [t for t in trackers if (t.metadata_json or {}).get("deal_id")]

    per_person: dict[str, dict[str, int]] = defaultdict(lambda: {"posted": 0, "conversations": 0, "deals": 0})
    for t in trackers:
        who = str((t.metadata_json or {}).get("posted_by") or "unknown")
        per_person[who]["posted"] += 1
        if t.replied:
            per_person[who]["conversations"] += 1
        if (t.metadata_json or {}).get("deal_id"):
            per_person[who]["deals"] += 1
    by_platform: dict[str, dict[str, int]] = defaultdict(lambda: {"found": 0, "qualified": 0})
    opp_by_find = {o.find_id: o for o in opps}
    for f in finds:
        by_platform[f.platform]["found"] += 1
        o = opp_by_find.get(f.id)
        if o is not None and o.status not in ("found", "skipped"):
            by_platform[f.platform]["qualified"] += 1

    return {
        "client_id": cid,
        "window_days": days,
        "threads_found": len(finds),
        "threads_live": sum(1 for f in finds if f.origin == "live"),
        "threads_sample": sum(1 for f in finds if f.origin == "sample"),
        "threads_captured": sum(1 for f in finds if f.origin == "manual"),
        "qualified": len(qualified),
        "pct_qualified": _rate(len(qualified), len(finds)),
        "traps_rejected": len(traps),
        "replies_posted": len(sends),
        "replies_per_day": round(len(sends) / max(1, days), 2),
        "conversations": len(conversations),
        "reply_to_conversation_rate": _rate(len(conversations), len(sends)),
        "deals": len(deals),
        "conversation_to_deal_rate": _rate(len(deals), len(conversations)),
        "per_teammate": [{"teammate": k, **v, "conversation_rate": _rate(v["conversations"], v["posted"])} for k, v in sorted(per_person.items())],
        "by_platform": [{"platform": k, "platform_label": platform_label(k), **v} for k, v in sorted(by_platform.items())],
    }


def board_counts(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Live counts for Find, Check, Write, Approve, Send, Track, Learn."""
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    opps = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR)).all()
    status_count: dict[str, int] = defaultdict(int)
    for o in opps:
        status_count[o.status] += 1
    all_finds = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all()
    finds_total = len(all_finds)
    finds_today = sum(
        1 for f in all_finds
        if (as_utc(f.created_at) or cur) >= cur.replace(hour=0, minute=0, second=0, microsecond=0)
    )
    replies_waiting = sum(
        1 for i in db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.workflow == TRACKER_INBOX_WORKFLOW, InboxItemRecord.decision == "pending")).all()
    )
    tracked = tracker_rows(db, cid)
    awaiting = sum(1 for t in tracked if len((t.metadata_json or {}).get("checks", [])) < 2)
    edits = sum(1 for d in db.scalars(scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR)).all() if len(d.versions_json or []) > 1)
    return {
        "find": {"count": finds_today, "total": finds_total, "label": "found today"},
        "check": {"count": status_count["qualified"], "label": "worth answering, no draft yet", "skipped": status_count["skipped"]},
        "write": {"count": status_count["drafted"], "label": "drafting"},
        "approve": {"count": status_count["in_inbox"] + status_count["approved"], "label": "replies to review or post"},
        "send": {"count": status_count["sent"] + status_count["replied"], "label": "posted"},
        "track": {"count": awaiting, "label": "waiting for 24h/72h check", "new_replies": replies_waiting},
        "learn": {"count": edits, "label": "redrafted with a note"},
        "statuses": dict(status_count),
    }
