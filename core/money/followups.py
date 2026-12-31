"""Stale deals, proposals without a reply and AMC renewals (Sprint 9, task 16).

Detection is plain code (L3). Rules per client (Money -> Follow-ups -> rules), defaults:
- an open deal with no stage change and no activity for 7 days;
- a deal in Proposal with no reply (email in / meeting / call) for 5 days;
- an AMC renewal due within 30 days (the deal's renewal date, else 12 months after the win for monthly deals).

Each hit creates one ``deal_followups`` row (unique per deal + reason + anchor date, plus a cooldown per
deal + reason), which shows on the owner's Today list, and a follow-up email draft in the Inbox at L2.
The draft goes through the validators; it is only ever sent through ``inbox_service`` after a person
approves it (kill switch, idempotency key, validators). Nothing is sent here.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import CRMDeal, DealFollowUp, InboxItemRecord, RunRecord, UserAccount
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.money.common import (
    OPEN_STAGES,
    TASK_FOLLOWUPS,
    WF_FOLLOWUPS,
    aware,
    client_deals,
    clean_copy,
    get_rules,
    iso,
    last_activity_at,
    owner_for_deal,
    renewal_date,
    utcnow,
)
from core.workflow.engine import VALID_ORIGINS, WorkflowEngine

REASON_LABELS: dict[str, str] = {
    "stale_deal": "No movement",
    "proposal_no_reply": "Proposal without a reply",
    "amc_renewal": "AMC renewal due",
}
REPLY_KINDS: tuple[str, ...] = ("email_in", "meeting", "call_summary")


def _first_name(user: UserAccount | None) -> str:
    if user is None or not (user.name or "").strip():
        return ""
    return (user.name or "").split("(")[0].strip().split()[0]


def _contact_first(deal: CRMDeal) -> str:
    name = (deal.contact_name or "").strip()
    return name.split()[0] if name else "there"


def detect_followups(db: Session, client_id: str, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Every deal that needs a follow-up right now (no writes). Sample deals are included and labelled."""
    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    rules = get_rules(db, cid)
    hits: list[dict[str, Any]] = []
    for deal in client_deals(db, cid, include_sample=True):
        if deal.stage in OPEN_STAGES:
            last_any = last_activity_at(db, cid, deal.id)
            if deal.stage == "Proposal":
                since = aware(deal.stage_changed_at) or aware(deal.updated_at) or aware(deal.created_at)
                last_reply = last_activity_at(db, cid, deal.id, REPLY_KINDS)
                ref = max(x for x in (since, last_reply) if x is not None)
                limit = int(rules["proposal_no_reply_days"])
                reason = "proposal_no_reply"
                detail = f"Proposal sent to {deal.company_name or 'this client'} with no reply for {{days}} days."
            else:
                cands = [aware(deal.stage_changed_at), aware(deal.updated_at), aware(deal.created_at), last_any]
                ref = max(x for x in cands if x is not None)
                limit = int(rules["stale_days"])
                reason = "stale_deal"
                detail = f"{deal.company_name or 'This deal'} has had no stage change or activity for {{days}} days ({deal.stage})."
            days = (cur - ref).days
            if days >= limit:
                hits.append({
                    "deal_id": deal.id, "reason": reason, "days_idle": days, "anchor": ref.date().isoformat(),
                    "due_at": ref + timedelta(days=limit), "detail": detail.format(days=days), "origin": deal.origin,
                })
        elif deal.stage == "Won":
            when, source = renewal_date(deal)
            if when is None:
                continue
            window = int(rules["renewal_window_days"])
            days_left = (when - cur).days
            if -60 <= days_left <= window:
                left_txt = f"in {days_left} days" if days_left >= 0 else f"{-days_left} days ago"
                hits.append({
                    "deal_id": deal.id, "reason": "amc_renewal", "days_idle": max(0, -days_left), "anchor": when.date().isoformat(),
                    "due_at": when, "origin": deal.origin,
                    "detail": f"AMC renewal for {deal.company_name or 'this client'} is due {left_txt}"
                    + (" (estimated: 12 months after the win)." if source == "12_months_after_win" else "."),
                })
    return hits


def _suppressed(db: Session, cid: str, deal_id: int, reason: str, dedupe_key: str, cooldown_days: int, now: datetime) -> bool:
    rows = db.scalars(scoped_select(DealFollowUp, cid, DealFollowUp.deal_id == deal_id, DealFollowUp.reason == reason)).all()
    for r in rows:
        if r.dedupe_key == dedupe_key or r.status == "open":
            return True
        if aware(r.created_at) and now - aware(r.created_at) < timedelta(days=cooldown_days):
            return True
    return False


def _template(deal: CRMDeal, reason: str, owner: UserAccount | None) -> str:
    hi = f"Hi {_contact_first(deal)},"
    company = deal.company_name or "your team"
    if reason == "proposal_no_reply":
        body = f"I am following up on the proposal we sent to {company}. Do you have any questions about it, or would a short call help you decide?"
    elif reason == "amc_renewal":
        body = f"Your monthly support plan with us is coming up for renewal soon. Would a short call to review what is working for {company} and what to change be useful?"
    else:
        body = f"I wanted to check in on our last conversation about {company}. Is this still a priority for your team, or should we pick it up again later?"
    sign = _first_name(owner)
    return clean_copy(f"{hi}\n\n{body}" + (f"\n\n{sign}" if sign else ""))


def _ai_text(out: dict[str, Any]) -> str:
    for key in ("email_body", "body_text", "draft", "follow_up_email"):
        val = out.get(key)
        if isinstance(val, str) and len(val.strip()) > 40:
            return val.strip()
    for item in out.get("items") or []:
        if isinstance(item, dict):
            for key in ("body", "email_body", "draft"):
                val = item.get(key)
                if isinstance(val, str) and len(val.strip()) > 40:
                    return val.strip()
    return ""


def draft_follow_up(db: Session, client_id: str, followup: DealFollowUp) -> InboxItemRecord | None:
    """Follow-up email draft for one hit, into the Inbox at L2 (never auto-sent). None without a contact email."""
    cid = require_client_id(client_id)
    deal = verify_client_record(db, CRMDeal, followup.deal_id, cid)
    if deal is None or not (deal.contact_email or "").strip():
        return None
    ref = f"followup:{followup.id}"
    existing = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.source_ref == ref)).first()
    if existing is not None:
        return existing
    owner = db.get(UserAccount, followup.owner_user_id) if followup.owner_user_id else owner_for_deal(db, cid, deal)
    source = clean_copy(
        f"{followup.detail}\nCompany: {deal.company_name}\nContact: {deal.contact_name}\nStage: {deal.stage}\n"
        f"Reason: {REASON_LABELS.get(followup.reason, followup.reason)} proposal renewal support follow-up\nNotes: {deal.notes}"
    )
    out, ai_mode = HelperRunner(db, cid).run(
        "stuck_deal_watcher",
        {
            "title": f"Follow-up for {deal.company_name}",
            "company_name": deal.company_name,
            "contact_name": deal.contact_name,
            "stage": deal.stage,
            "reason": followup.reason,
            "detail": followup.detail,
            "notes": deal.notes,
        },
        prefer_real=True,
    )
    text = _ai_text(out) if ai_mode == "real" else ""
    if not text:
        text = _template(deal, followup.reason, owner)
        ai_mode = "practice" if ai_mode == "practice" else "none"
    text = clean_copy(text)

    origin = deal.origin if deal.origin in VALID_ORIGINS else "live"
    engine = WorkflowEngine(db, cid)
    find, _created = engine.ingest_find(
        pillar="outbound", platform="gmail", external_id=f"followup-{followup.id}",
        title=f"Follow-up: {deal.company_name or deal.contact_email} ({REASON_LABELS.get(followup.reason, followup.reason)})",
        body=followup.detail, origin=origin,
        raw_json={
            "contact_email": deal.contact_email,
            "reply_subject": f"Following up: {deal.company_name}"[:150],
            "company_name": deal.company_name,
            "deal_id": deal.id,
            "followup_id": followup.id,
        },
    )
    opp = engine.score_find(
        find, score=8, reasons=[followup.detail], matched_service="", tier=2,
        assigned_owner=(owner.email if owner else deal.account_owner) or "sales",
    )
    draft = engine.save_draft(opp, kind="email", text=text, ai_mode=ai_mode, checks_passed={
        "confidence": float(out.get("confidence", 0.6) or 0.6),
        "source_text": source[:4000],
    })
    item = engine.push_to_inbox(
        opp, draft,
        assignee=(owner.email if owner else deal.account_owner) or "sales",
        priority=8 if followup.reason == "amc_renewal" else 7,
        channel_label=deal.contact_email,
        source_ref=ref,
        safety_flags=["follow_up", followup.reason],
        workflow_name=WF_FOLLOWUPS,
        task_key=TASK_FOLLOWUPS,
        auto_dispatch_if_earned=False,
    )
    followup.inbox_item_id = item.id
    db.flush()
    return item


def run_followup_check(db: Session, client_id: str, *, now: datetime | None = None, trigger: str = "schedule", draft: bool = True) -> dict[str, Any]:
    """Detect hits, create the missing follow-ups (idempotent) and their L2 drafts. Logged as a run."""
    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    rules = get_rules(db, cid)
    hits = detect_followups(db, cid, now=cur)
    created: list[DealFollowUp] = []
    drafted = 0
    skipped = 0
    warnings: list[str] = []
    for hit in hits:
        key = f"{hit['reason']}:{hit['deal_id']}:{hit['anchor']}"
        if hit["reason"] != "amc_renewal":
            # Same stall: at most one alert per cooldown window (renewals: one per renewal date).
            key += f":w{int(hit['days_idle']) // max(1, int(rules['cooldown_days']))}"
        if _suppressed(db, cid, hit["deal_id"], hit["reason"], key, int(rules["cooldown_days"]), cur):
            skipped += 1
            continue
        deal = db.get(CRMDeal, hit["deal_id"])
        owner = owner_for_deal(db, cid, deal)
        row = DealFollowUp(
            client_id=cid, deal_id=hit["deal_id"], reason=hit["reason"], dedupe_key=key, detail=hit["detail"],
            days_idle=int(hit["days_idle"]), due_at=hit["due_at"], owner_user_id=owner.id if owner else None,
            owner_name=owner.name if owner else (deal.account_owner or ""), origin=hit["origin"], status="open",
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            skipped += 1
            continue
        created.append(row)
        if draft:
            try:
                with db.begin_nested():
                    if draft_follow_up(db, cid, row) is not None:
                        drafted += 1
            except Exception as exc:  # noqa: BLE001 - one bad draft must not stop the check
                warnings.append(f"Deal {row.deal_id}: draft failed ({exc})")
    summary = f"Follow-ups: {len(hits)} due, {len(created)} new, {drafted} draft(s) in the Inbox, {skipped} already flagged"
    db.add(RunRecord(
        client_id=cid, workflow=WF_FOLLOWUPS, trigger=trigger,
        status="completed_with_warnings" if warnings else "completed",
        counts_json={"found": len(hits), "qualified": len(created), "drafted": drafted, "skipped": skipped},
        warnings_json=warnings[:20], summary=summary, started_at=cur, finished_at=utcnow(), duration_ms=1,
    ))
    db.flush()
    return {"entity_id": cid, "due": len(hits), "created": len(created), "drafted": drafted, "skipped": skipped, "ids": [r.id for r in created], "summary": summary, "warnings": warnings}


def _sync_status(db: Session, row: DealFollowUp) -> None:
    """A follow-up whose draft was approved, sent or rejected is done."""
    if row.status != "open" or not row.inbox_item_id:
        return
    item = db.get(InboxItemRecord, row.inbox_item_id)
    if item is not None and item.decision in ("approved", "handed_off", "sent", "rejected"):
        row.status = "done"
        row.resolved_at = item.decided_at or utcnow()


def followup_dict(db: Session, row: DealFollowUp, deal: CRMDeal | None = None) -> dict[str, Any]:
    deal = deal or db.get(CRMDeal, row.deal_id)
    item = db.get(InboxItemRecord, row.inbox_item_id) if row.inbox_item_id else None
    return {
        "id": row.id,
        "deal_id": row.deal_id,
        "company": deal.company_name if deal else "",
        "contact_email": deal.contact_email if deal else "",
        "stage": deal.stage if deal else "",
        "mrr_usd": float(deal.mrr or 0) if deal else 0.0,
        "reason": row.reason,
        "reason_label": REASON_LABELS.get(row.reason, row.reason),
        "detail": row.detail,
        "days_idle": row.days_idle,
        "due_at": iso(row.due_at),
        "owner_user_id": row.owner_user_id,
        "owner_name": row.owner_name,
        "status": row.status,
        "origin": row.origin,
        "inbox_item_id": row.inbox_item_id,
        "draft_status": item.decision if item else None,
        "draft_text": ((item.edited_text or "").strip() or item.draft_text) if item else "",
        "draft_ai_mode": item.ai_mode if item else None,
        "draft_violations": item.violations_json if item else [],
        "created_at": iso(row.created_at),
        "resolved_at": iso(row.resolved_at),
    }


def list_followups(db: Session, client_id: str, *, status: str = "open", limit: int = 200) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(DealFollowUp, cid).order_by(DealFollowUp.created_at.desc()).limit(limit)).all()
    for r in rows:
        _sync_status(db, r)
    db.flush()
    out = [followup_dict(db, r) for r in rows if status in ("all", "") or r.status == status]
    return out


def resolve_followup(db: Session, client_id: str, followup_id: int, *, status: str = "done") -> dict[str, Any]:
    cid = require_client_id(client_id)
    if status not in ("done", "dismissed", "open"):
        raise ValueError("Status must be done, dismissed or open.")
    row = verify_client_record(db, DealFollowUp, followup_id, cid)
    if row is None:
        raise KeyError(f"Follow-up {followup_id} not found")
    row.status = status
    row.resolved_at = None if status == "open" else utcnow()
    db.flush()
    return followup_dict(db, row)


def redraft_followup(db: Session, client_id: str, followup_id: int) -> dict[str, Any]:
    """'Draft follow-up' button: make the draft now if it is missing (e.g. after adding a contact email)."""
    cid = require_client_id(client_id)
    row = verify_client_record(db, DealFollowUp, followup_id, cid)
    if row is None:
        raise KeyError(f"Follow-up {followup_id} not found")
    item = draft_follow_up(db, cid, row)
    if item is None:
        raise ValueError("This deal has no contact email yet. Add one on the deal, then draft again.")
    return followup_dict(db, row)


def draft_for_deal(db: Session, client_id: str, deal_id: int, *, reason: str = "stale_deal") -> dict[str, Any]:
    """Manual 'Draft follow-up' for any open or won deal (one open follow-up per deal + reason)."""
    cid = require_client_id(client_id)
    if reason not in REASON_LABELS:
        raise ValueError("Unknown follow-up reason.")
    deal = verify_client_record(db, CRMDeal, deal_id, cid)
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    open_row = db.scalars(
        scoped_select(DealFollowUp, cid, DealFollowUp.deal_id == deal.id, DealFollowUp.reason == reason, DealFollowUp.status == "open")
    ).first()
    if open_row is None:
        owner = owner_for_deal(db, cid, deal)
        stamp = hashlib.sha1(utcnow().isoformat().encode()).hexdigest()[:8]
        open_row = DealFollowUp(
            client_id=cid, deal_id=deal.id, reason=reason, dedupe_key=f"{reason}:{deal.id}:manual-{stamp}",
            detail=f"Follow-up asked for by a teammate ({REASON_LABELS[reason]}).", owner_user_id=owner.id if owner else None,
            owner_name=owner.name if owner else (deal.account_owner or ""), origin=deal.origin, status="open", due_at=utcnow(),
        )
        db.add(open_row)
        db.flush()
    item = draft_follow_up(db, cid, open_row)
    if item is None:
        raise ValueError("This deal has no contact email yet. Add one on the deal, then draft again.")
    return followup_dict(db, open_row)
