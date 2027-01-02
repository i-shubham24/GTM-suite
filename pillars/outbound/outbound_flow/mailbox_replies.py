"""Mailbox reply polling: match inbox replies to emails we sent, then run the Reply Sorter on them.

The mail itself is read by ``core.connectors.real.mailbox.fetch_recent_inbound`` (read-only, no
messages marked read). This module only decides which messages are replies to our outreach and
hands those to ``handle_outbound_reply``. Everything else in the mailbox is ignored: only its
Message-ID is remembered so it is not parsed again, never its body.

Matching, strongest first:
1. ``In-Reply-To`` / ``References`` equal the Message-ID of an email we sent (``SendRecord``).
2. A bounce notice naming a recipient we emailed.
3. The sender is a contact we emailed (covers clients that drop threading headers, and emails
   sent by hand from Gmail via "Open in Mail" that were then marked as sent).
The client is always the one whose send matched, so replies never cross between clients.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.connectors.real.mailbox import InboundEmail, fetch_recent_inbound, imap_configured
from core.db.models import InboxItemRecord, ProcessedInboundEmail, SendRecord
from pillars.outbound.outbound_flow.common import PILLAR
from pillars.outbound.outbound_flow.replies import handle_outbound_reply

SENT_MODES = ("api", "manual")


def _mailbox_address() -> str:
    return (get_settings().smtp_user or "").strip().lower()


def _own_addresses() -> set[str]:
    s = get_settings()
    return {a.strip().lower() for a in (s.smtp_user, s.smtp_from_email) if a and a.strip()}


def _send_by_message_ids(db: Session, ids: list[str]) -> SendRecord | None:
    ids = [i for i in ids if i]
    if not ids:
        return None
    return db.scalars(
        select(SendRecord)
        .where(SendRecord.pillar == PILLAR, SendRecord.external_message_id.in_(ids))
        .order_by(SendRecord.id.desc())
    ).first()


def _recipient_of(db: Session, send: SendRecord) -> str:
    item = db.get(InboxItemRecord, send.inbox_item_id) if send.inbox_item_id else None
    return (item.channel_label or "").strip().lower() if item else ""


def _latest_send_to(db: Session, address: str) -> SendRecord | None:
    """Most recent outbound email (API or marked sent by hand) to this address, any client."""
    if not address:
        return None
    return db.scalars(
        select(SendRecord)
        .join(InboxItemRecord, InboxItemRecord.id == SendRecord.inbox_item_id)
        .where(
            SendRecord.pillar == PILLAR,
            SendRecord.send_mode.in_(SENT_MODES),
            func.lower(InboxItemRecord.channel_label) == address,
        )
        .order_by(SendRecord.id.desc())
    ).first()


def match_reply(db: Session, msg: InboundEmail) -> tuple[str, str, str] | None:
    """Return (client_id, lead_email, rule) when this message answers an email we sent."""
    by_header = _send_by_message_ids(db, [msg.in_reply_to]) or None
    rule = "in_reply_to"
    if by_header is None:
        by_header = _send_by_message_ids(db, msg.references)
        rule = "references"
    if by_header is not None:
        lead = msg.bounced_recipient if msg.is_bounce and msg.bounced_recipient else (
            _recipient_of(db, by_header) if msg.is_bounce else msg.sender_email
        )
        return (by_header.client_id, lead or msg.sender_email, "bounce" if msg.is_bounce else rule)
    if msg.is_bounce:
        send = _latest_send_to(db, msg.bounced_recipient)
        return (send.client_id, msg.bounced_recipient, "bounce") if send else None
    send = _latest_send_to(db, msg.sender_email)
    return (send.client_id, msg.sender_email, "sender") if send else None


def _seen(db: Session, mailbox: str, message_id: str) -> bool:
    return db.scalars(
        select(ProcessedInboundEmail.id).where(
            ProcessedInboundEmail.mailbox == mailbox, ProcessedInboundEmail.message_id == message_id
        )
    ).first() is not None


def poll_mailbox_replies(
    db: Session,
    *,
    only_client: str | None = None,
    since_days: int = 3,
    limit: int = 200,
    prefer_real: bool = True,
) -> dict[str, Any]:
    """Check the shared mailbox for replies and bounces to our outreach and sort them.

    ``only_client`` handles just that client's matches and leaves other clients' replies for
    their own run. Read-only towards the mailbox; sends nothing (interested replies become L2
    drafts in the Inbox like any other reply).
    """
    summary: dict[str, Any] = {"checked": 0, "matched": 0, "sorted": 0, "skipped": 0, "categories": {}, "warnings": []}
    if not imap_configured():
        summary["warnings"].append("Mailbox reply polling is off: SMTP_USER / SMTP_PASSWORD and an IMAP host are not set.")
        return summary
    mailbox = _mailbox_address()
    own = _own_addresses()
    messages, err = fetch_recent_inbound(since_days=since_days, limit=limit)
    if err:
        summary["warnings"].append(err)

    for msg in messages:
        if msg.sender_email in own or _seen(db, mailbox, msg.message_id):
            continue
        summary["checked"] += 1
        match = match_reply(db, msg)
        if match is None:
            db.add(ProcessedInboundEmail(mailbox=mailbox, message_id=msg.message_id, match_rule="none"))
            db.flush()
            continue
        cid, lead_email, rule = match
        if only_client and cid != only_client:
            continue  # the other client's run handles it
        owner = (get_settings().smtp_client_id or "").strip()
        if owner and cid != owner:
            # This inbox belongs to one brand; a match to the other brand is a coincidence (shared contact).
            db.add(ProcessedInboundEmail(mailbox=mailbox, message_id=msg.message_id, match_rule="other_brand"))
            db.flush()
            continue
        summary["matched"] += 1
        try:
            res = handle_outbound_reply(
                db,
                cid,
                sender_email=lead_email,
                reply_text=msg.text or msg.subject,
                subject=msg.subject,
                source_detail=f"Mailbox reply ({rule})",
                external_id=msg.message_id,
                is_bounce=msg.is_bounce,
                prefer_real=prefer_real,
            )
        except ValueError as exc:
            # Nothing usable to sort (e.g. an empty reply); remember it so it is not retried forever.
            summary["skipped"] += 1
            summary["warnings"].append(f"Skipped a reply from {lead_email}: {exc}")
            category = "skipped"
        else:
            summary["sorted"] += 1
            category = str(res.get("category") or "")
            summary["categories"][category] = summary["categories"].get(category, 0) + 1
        db.add(
            ProcessedInboundEmail(
                mailbox=mailbox, message_id=msg.message_id, client_id=cid, matched_email=lead_email,
                match_rule=rule, category=category,
            )
        )
        db.flush()
    return summary
