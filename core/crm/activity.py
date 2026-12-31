"""Auto CRM logging (Sprint 2, L3): emails and meetings matched to deals by company domain (Gate 1).

Matching rules (plain code, never AI):
- Company domain (not a personal mailbox): match a deal whose contact email domain or website domain is the same.
- Personal mailbox (gmail, yahoo, outlook ...): match on the FULL email only.
- Our own addresses / domains never count as the prospect side.
- Several open deals on one domain: the most recently updated open deal wins and the row is flagged.

Stage moves happen only by explicit rule: a meeting booked with a deal in an early stage moves it to
"Call Booked". Every move is logged as its own activity row.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from email.utils import getaddresses
from typing import Any

from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, DealActivity
from core.models.scope import require_client_id, scoped_select
from core.workflow.gates import PERSONAL_MAIL_DOMAINS

OPEN_STAGES = ("Lead", "Replied", "Call Booked", "Proposal")
EARLY_STAGES = ("Lead", "Replied")
MEETING_STAGE = "Call Booked"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def addresses(*headers: str) -> list[str]:
    out: list[str] = []
    for _name, addr in getaddresses([h for h in headers if h]):
        a = (addr or "").strip().lower()
        if "@" in a and a not in out:
            out.append(a)
    return out


def norm_domain(value: str) -> str:
    v = (value or "").strip().lower()
    if "@" in v:
        v = v.rsplit("@", 1)[1]
    v = re.sub(r"^https?://", "", v).split("/")[0].split(":")[0]
    return v[4:] if v.startswith("www.") else v


def _deal_domain(deal: CRMDeal) -> str:
    """Company domain of a deal: contact email domain unless it is a personal mailbox, else the website."""
    email_dom = norm_domain(deal.contact_email or "")
    if email_dom and email_dom not in PERSONAL_MAIL_DOMAINS:
        return email_dom
    site = norm_domain(deal.domain or "")
    return site if site and "." in site and site not in PERSONAL_MAIL_DOMAINS else ""


def match_deal(
    db: Session,
    client_id: str,
    emails: list[str],
    *,
    own_domains: set[str] | None = None,
    own_addresses: set[str] | None = None,
) -> tuple[CRMDeal | None, str, bool]:
    """Return (deal, rule, ambiguous). rule is 'full_email' or 'company_domain' ('' when no match)."""
    cid = require_client_id(client_id)
    own_d = {d.lower() for d in (own_domains or set())}
    own_a = {a.lower() for a in (own_addresses or set())}
    deals = list(db.scalars(scoped_select(CRMDeal, cid)).all())
    if not deals:
        return None, "", False
    prospects = [e for e in emails if e not in own_a and e.rsplit("@", 1)[-1] not in own_d]

    def best(cands: list[CRMDeal]) -> tuple[CRMDeal, bool]:
        open_c = [d for d in cands if d.stage in OPEN_STAGES] or cands
        open_c.sort(key=lambda d: (d.updated_at or d.created_at or datetime.min).replace(tzinfo=None), reverse=True)
        return open_c[0], len(open_c) > 1

    # Exact email first (works for personal and company mailboxes).
    for email in prospects:
        exact = [d for d in deals if (d.contact_email or "").strip().lower() == email]
        if exact:
            deal, amb = best(exact)
            return deal, "full_email", amb
    for email in prospects:
        dom = norm_domain(email)
        if dom in PERSONAL_MAIL_DOMAINS:
            continue  # Gate 1: personal mailboxes match on the full email only
        same = [d for d in deals if _deal_domain(d) == dom]
        if same:
            deal, amb = best(same)
            return deal, "company_domain", amb
    return None, "", False


def log_activity(
    db: Session,
    *,
    client_id: str,
    deal: CRMDeal,
    kind: str,
    source: str,
    external_id: str,
    subject: str = "",
    summary: str = "",
    actor: str = "",
    match_rule: str = "",
    occurred_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> tuple[DealActivity, bool]:
    """Idempotent by (client, source, external_id). Returns (row, created)."""
    cid = require_client_id(client_id)
    if deal.entity_id != cid:
        raise PermissionError("Deal belongs to another client.")
    existing = db.scalars(
        scoped_select(DealActivity, cid, DealActivity.source == source, DealActivity.external_id == external_id)
    ).first()
    if existing is not None:
        return existing, False
    row = DealActivity(
        client_id=cid,
        deal_id=deal.id,
        kind=kind,
        source=source,
        external_id=external_id[:256],
        subject=subject[:510],
        summary=summary[:4000],
        actor=actor[:128],
        match_rule=match_rule,
        occurred_at=occurred_at or _utcnow(),
        metadata_json=metadata or {},
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        existing = db.scalars(
            scoped_select(DealActivity, cid, DealActivity.source == source, DealActivity.external_id == external_id)
        ).first()
        if existing is not None:
            return existing, False
        raise
    return row, True


def move_stage_by_rule(db: Session, *, client_id: str, deal: CRMDeal, to_stage: str, rule: str, ref: str) -> DealActivity | None:
    if deal.stage == to_stage or deal.stage not in EARLY_STAGES:
        return None
    before = deal.stage
    deal.stage = to_stage
    deal.stage_changed_at = _utcnow()
    row, _ = log_activity(
        db, client_id=client_id, deal=deal, kind="stage_move", source="rule", external_id=f"stage:{ref}:{to_stage}",
        subject=f"Stage moved: {before} -> {to_stage}", summary=f"Rule: {rule}", actor="auto_l3:crm_logging",
        metadata={"from": before, "to": to_stage, "rule": rule},
    )
    return row


def log_email(
    db: Session,
    client_id: str,
    message: Any,
    *,
    mailbox: str = "",
    own_domains: set[str] | None = None,
    own_addresses: set[str] | None = None,
) -> DealActivity | None:
    """Log one Gmail message on its deal (if any). ``message`` is a GmailMessage or dict."""
    data = message.as_dict() if hasattr(message, "as_dict") else dict(message)
    sender = addresses(str(data.get("from", "")))
    recipients = addresses(str(data.get("to", "")), str(data.get("cc", "")))
    own_a = {a.lower() for a in (own_addresses or set())} | ({mailbox.lower()} if mailbox else set())
    own_d = {d.lower() for d in (own_domains or set())}
    outgoing = bool(sender) and (sender[0] in own_a or sender[0].rsplit("@", 1)[-1] in own_d)
    participants = (recipients if outgoing else sender) + (sender if outgoing else recipients)
    deal, rule, ambiguous = match_deal(db, client_id, participants, own_domains=own_d, own_addresses=own_a)
    if deal is None:
        return None
    body = str(data.get("text_body") or data.get("snippet") or "").strip()
    row, _ = log_activity(
        db,
        client_id=client_id,
        deal=deal,
        kind="email_out" if outgoing else "email_in",
        source="gmail",
        external_id=str(data.get("id") or data.get("message_id") or ""),
        subject=str(data.get("subject", "")),
        summary=body[:600],
        actor=sender[0] if sender else "",
        match_rule=rule,
        occurred_at=_parse_dt(str(data.get("date") or "")),
        metadata={"mailbox": mailbox, "thread_id": str(data.get("thread_id") or ""), "ambiguous": ambiguous},
    )
    return row


def log_meeting(
    db: Session,
    client_id: str,
    event: Any,
    *,
    own_domains: set[str] | None = None,
    own_addresses: set[str] | None = None,
    now: datetime | None = None,
) -> tuple[DealActivity | None, DealActivity | None]:
    """Log one calendar event on its deal and apply the 'meeting booked -> Call Booked' rule."""
    data = event.model_dump() if hasattr(event, "model_dump") else dict(event)
    emails = [str(a.get("email", "")).lower() for a in data.get("attendees", []) if a.get("email") and not a.get("is_self")]
    deal, rule, ambiguous = match_deal(db, client_id, emails, own_domains=own_domains, own_addresses=own_addresses)
    if deal is None:
        return None, None
    start = _parse_dt(str(data.get("start") or ""))
    row, _ = log_activity(
        db,
        client_id=client_id,
        deal=deal,
        kind="meeting",
        source="calendar",
        external_id=str(data.get("id", "")),
        subject=str(data.get("summary", "")),
        summary=f"Meeting {data.get('start', '')}. Link: {data.get('meet_link') or 'none'}",
        actor=str(data.get("organizer_email", "")),
        match_rule=rule,
        occurred_at=start,
        metadata={"attendees": emails, "ambiguous": ambiguous, "meet_link": data.get("meet_link", "")},
    )
    moved = None
    cur = now or _utcnow()
    if start is not None and start >= cur and str(data.get("status", "confirmed")) != "cancelled":
        moved = move_stage_by_rule(db, client_id=client_id, deal=deal, to_stage=MEETING_STAGE, rule="Meeting booked", ref=str(data.get("id", "")))
    return row, moved


def deal_timeline(db: Session, client_id: str, deal_id: int, limit: int = 100) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    deal = db.scalars(scoped_select(CRMDeal, cid, CRMDeal.id == deal_id)).first()
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    rows = db.scalars(
        scoped_select(DealActivity, cid, DealActivity.deal_id == deal_id).order_by(desc(DealActivity.occurred_at), desc(DealActivity.id)).limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "deal_id": r.deal_id,
            "kind": r.kind,
            "source": r.source,
            "subject": r.subject,
            "summary": r.summary,
            "actor": r.actor,
            "match_rule": r.match_rule,
            "occurred_at": r.occurred_at.isoformat() if r.occurred_at else None,
            "metadata": r.metadata_json or {},
        }
        for r in rows
    ]
