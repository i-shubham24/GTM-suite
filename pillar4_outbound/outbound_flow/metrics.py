"""Outbound live board counts and funnel metrics per client."""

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
    OutcomeRecord,
    SendRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select
from pillar4_outbound.outbound_flow.campaigns import list_campaigns
from pillar4_outbound.outbound_flow.common import PILLAR, as_utc, utcnow


def board_counts(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    day_start = cur.replace(hour=0, minute=0, second=0, microsecond=0)

    finds = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all()
    lead_finds = [f for f in finds if (f.raw_json or {}).get("record_kind") != "outbound_reply"]
    finds_today = sum(1 for f in lead_finds if (as_utc(f.created_at) or cur) >= day_start)

    opps = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR)).all()
    lead_find_ids = {f.id for f in lead_finds}
    lead_opps = [o for o in opps if o.find_id in lead_find_ids]
    status_count: dict[str, int] = defaultdict(int)
    for o in lead_opps:
        status_count[o.status] += 1

    inbox_items = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR)).all()
    pending_first = sum(1 for i in inbox_items if i.decision == "pending" and (i.source_ref or "").endswith(":step:1"))
    pending_replies = sum(1 for i in inbox_items if i.decision == "pending" and (i.source_ref or "").startswith("outbound_reply:"))

    sends = db.scalars(
        scoped_select(SendRecord, cid, SendRecord.pillar == PILLAR, SendRecord.send_mode.in_(("api", "practice")))
    ).all()
    outcomes = db.scalars(scoped_select(OutcomeRecord, cid)).all()
    opp_ids = {o.id for o in lead_opps}
    outbound_outcomes = [o for o in outcomes if o.opportunity_id in opp_ids]
    replied = sum(1 for o in outbound_outcomes if o.replied)
    booked = sum(1 for o in outbound_outcomes if o.call_booked)
    edits = sum(1 for d in db.scalars(scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR)).all() if len(d.versions_json or []) > 1)

    return {
        "find": {"count": finds_today, "total": len(lead_finds), "label": "leads checked today"},
        "check": {"count": status_count["qualified"], "skipped": status_count["skipped"], "label": "verified ICP fits"},
        "write": {"count": status_count["drafted"], "label": "sequences written"},
        "approve": {"count": pending_first + pending_replies, "label": "waiting for approval"},
        "send": {"count": len(sends), "label": "emails queued/sent"},
        "track": {"count": replied, "booked": booked, "label": "replies & booked calls"},
        "learn": {"count": edits, "label": "edited before sending"},
        "statuses": dict(status_count),
    }


def outbound_metrics(db: Session, client_id: str, *, days: int = 7, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    since = cur - timedelta(days=days)

    finds = [
        f
        for f in db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all()
        if (as_utc(f.created_at) or cur) >= since
    ]
    lead_finds = [f for f in finds if (f.raw_json or {}).get("record_kind") != "outbound_reply"]
    reply_finds = [f for f in finds if (f.raw_json or {}).get("record_kind") == "outbound_reply"]

    verified = sum(1 for f in lead_finds if bool((f.raw_json or {}).get("email_verified", False)))
    unverified_dropped = len(lead_finds) - verified
    dedup_skipped = sum(1 for f in lead_finds if bool(((f.raw_json or {}).get("gate") or {}).get("dedup_matched", False)))

    sends = [
        s
        for s in db.scalars(scoped_select(SendRecord, cid, SendRecord.pillar == PILLAR)).all()
        if (as_utc(s.sent_at) or cur) >= since and s.error == ""
    ]
    api_sends = sum(1 for s in sends if s.send_mode == "api")
    practice_sends = sum(1 for s in sends if s.send_mode == "practice")

    suppressed_count = len(db.scalars(scoped_select(SuppressionEntry, cid)).all())
    campaigns = list_campaigns(db, cid)

    outcomes = [
        o
        for o in db.scalars(scoped_select(OutcomeRecord, cid)).all()
        if (as_utc(o.recorded_at) or cur) >= since
    ]
    calls = [o for o in outcomes if (o.metadata_json or {}).get("channel") == "cold_call"]

    return {
        "client_id": cid,
        "window_days": days,
        "leads_found": len(lead_finds),
        "verified_leads": verified,
        "dropped_unverified": unverified_dropped,
        "dedup_skipped": dedup_skipped,
        "campaigns_total": len(campaigns),
        "pilot_campaigns": sum(1 for c in campaigns if not c["pilot_gate_passed"]),
        "active_campaigns": sum(1 for c in campaigns if c["pilot_gate_passed"]),
        "emails_sent_api": api_sends,
        "emails_sent_practice": practice_sends,
        "replies_logged": len(reply_finds),
        "suppressed_count": suppressed_count,
        "calls_logged": len(calls),
        "calls_booked": sum(1 for c in calls if c.call_booked),
    }
