"""Scheduler jobs for the team backbone (Sprint 2) and Inbound Desk timers (Sprint 3).

``run_team_tick`` is called once per worker tick per client:
- Gmail ingest for every teammate mailbox, every 10 minutes;
- Calendar sync (meetings -> deal activity, stage rule, pre-call briefs, booked leads), every 30 minutes;
- morning digest per person at 08:30 in their own time zone (once per local day);
- reply-window checks for inbound leads (owner alert, then backup).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.connectors.practice.client import FIXTURES_DIR
from core.db.models import CRMDeal, InboundLead, RunRecord
from core.models.scope import require_client_id, scoped_select

GMAIL_INGEST_RUN = "gmail_ingest"
CALENDAR_SYNC_RUN = "calendar_sync"
GMAIL_CADENCE_MIN = 10
CALENDAR_CADENCE_MIN = 30


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _due(db: Session, cid: str, workflow: str, minutes: int, now: datetime) -> bool:
    last = db.scalars(scoped_select(RunRecord, cid, RunRecord.workflow == workflow).order_by(desc(RunRecord.id)).limit(1)).first()
    if last is None or last.started_at is None:
        return True
    started = last.started_at if last.started_at.tzinfo else last.started_at.replace(tzinfo=timezone.utc)
    return now - started >= timedelta(minutes=minutes)


def _run_row(db: Session, cid: str, workflow: str, trigger: str, counts: dict[str, Any], summary: str, warnings: list[str]) -> RunRecord:
    row = RunRecord(
        client_id=cid, workflow=workflow, trigger=trigger, status="completed_with_warnings" if warnings else "completed",
        counts_json=counts, warnings_json=warnings[:20], summary=summary[:500], finished_at=_utcnow(), duration_ms=1,
    )
    db.add(row)
    db.flush()
    return row


def run_gmail_ingest(db: Session, client_id: str, *, trigger: str = "schedule") -> dict[str, Any]:
    from core.team.gmail_ingest import ingest_all

    cid = require_client_id(client_id)
    res = ingest_all(db, cid)
    t = res["totals"]
    warnings = [w for m in res["mailboxes"] for w in m.get("warnings", [])]
    summary = (
        f"Gmail: {t.get('new', 0)} new email(s) in {len(res['mailboxes'])} mailbox(es): {t.get('job_alert', 0)} job alerts, "
        f"{t.get('thread_reply', 0)} replies, {t.get('inbound_lead', 0)} inbound leads, {t.get('deal_email', 0)} logged on deals"
    )
    _run_row(db, cid, GMAIL_INGEST_RUN, trigger, t, summary, warnings)
    db.commit()
    return {**res, "summary": summary}


def sync_calendar(db: Session, client_id: str, *, now: datetime | None = None, days: int = 14, trigger: str = "schedule") -> dict[str, Any]:
    """Meetings -> deal activity (+ 'Call Booked' rule), pre-call briefs for external meetings, booked leads."""
    from core.crm.activity import log_meeting, match_deal
    from core.inbound.calls import make_pre_call_brief
    from core.inbound.desk import mark_booked
    from core.team.service import own_addresses, own_domains

    cid = require_client_id(client_id)
    cur = now or _utcnow()
    conn = resolve_connector(db, cid, "google_calendar")
    fetched = conn.fetch(client_id=cid, params={"days": days, "limit": 100, "now": cur})
    own_d, own_a = own_domains(db, cid), own_addresses(db, cid)
    counts = {"events": 0, "logged": 0, "stage_moves": 0, "briefs": 0, "external_unmatched": 0, "leads_booked": 0}
    for ev in fetched.items:
        counts["events"] += 1
        externals = [
            str(a.get("email", "")).lower()
            for a in ev.get("attendees", [])
            if a.get("email") and not a.get("is_self") and str(a.get("email")).lower() not in own_a
            and str(a.get("email")).lower().rsplit("@", 1)[-1] not in own_d
        ]
        if not externals:
            continue
        row, moved = log_meeting(db, cid, ev, own_domains=own_d, own_addresses=own_a, now=cur)
        if row is None:
            counts["external_unmatched"] += 1
        else:
            counts["logged"] += 1
            counts["stage_moves"] += 1 if moved is not None else 0
            res = make_pre_call_brief(
                db, cid, row.deal_id, ref=f"cal:{ev.get('id')}", meeting_title=str(ev.get("summary", "")), meeting_start=str(ev.get("start", "")),
            )
            counts["briefs"] += 1 if res.get("created") else 0
        for addr in externals:
            for lead in db.scalars(scoped_select(InboundLead, cid, InboundLead.contact_email == addr, InboundLead.status != "booked")).all():
                mark_booked(db, cid, lead.id, when=cur)
                counts["leads_booked"] += 1
        _ = match_deal
    summary = f"Calendar: {counts['events']} meeting(s), {counts['logged']} logged on deals, {counts['briefs']} new pre-call brief(s)"
    _run_row(db, cid, CALENDAR_SYNC_RUN, trigger, counts, summary, list(fetched.warnings))
    db.commit()
    return {"entity_id": cid, "counts": counts, "summary": summary}


def run_team_tick(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    from core.inbound.desk import check_reply_windows
    from core.team.service import list_teammates
    from core.team.telegram import send_morning_digests

    cid = require_client_id(client_id)
    cur = now or _utcnow()
    out: dict[str, Any] = {"gmail": None, "calendar": None, "digests": 0, "reply_windows": None}
    if not list_teammates(db, cid):
        out["reply_windows"] = check_reply_windows(db, cid, now=cur)
        db.commit()
        return out
    if _due(db, cid, GMAIL_INGEST_RUN, GMAIL_CADENCE_MIN, cur):
        out["gmail"] = run_gmail_ingest(db, cid)["summary"]
    if _due(db, cid, CALENDAR_SYNC_RUN, CALENDAR_CADENCE_MIN, cur):
        out["calendar"] = sync_calendar(db, cid, now=cur)["summary"]
    out["digests"] = len(send_morning_digests(db, cid, now=cur))
    out["reply_windows"] = check_reply_windows(db, cid, now=cur)
    db.commit()
    return out


def seed_practice_deals(db: Session, client_id: str) -> list[CRMDeal]:
    """Practice deals that the practice week of emails / meetings belongs to (idempotent by contact email)."""
    from core.crm.service import create_deal

    cid = require_client_id(client_id)
    path = FIXTURES_DIR / "crm_deals.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("target_client") not in (cid, "both"):
        return []
    out = []
    for d in data.get("deals", []):
        existing = db.scalars(scoped_select(CRMDeal, cid, CRMDeal.contact_email == d["contact_email"])).first()
        if existing is not None:
            out.append(existing)
            continue
        deal = create_deal(
            db, entity_id=cid, source_pillar="Pillar 4", source_detail="Practice week", region="US", revenue_model="MRR / AMC",
            stage=d["stage"], company_name=d["company_name"], contact_name=d["contact_name"], contact_email=d["contact_email"],
            domain=d.get("domain", ""), notes="Practice deal",
        )
        deal.account_owner = d.get("account_owner", "founder")
        deal.origin = "sample"
        out.append(deal)
    db.commit()
    return out
