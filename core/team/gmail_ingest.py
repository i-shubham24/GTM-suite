"""Gmail ingest job (Sprint 2): every 10 minutes per teammate mailbox.

Each new message is handled once (idempotent by Gmail message id) and classified:
  (a) Upwork / Fiverr alert  -> ``email_alerts`` parser -> buffered for the jobs workflow, which feeds them to
      the Upwork connector as ``email_alerts`` and turns them into job Finds.
  (b) reply to one of our outbound / community / job threads -> Outcome (replied) + Inbox item for the owner.
  (c) new inbound lead -> Inbound Desk (3 gates, safe first reply, owner alert).
  (d) anything else -> ignored.
Every message that involves a known deal is also logged on that deal (auto CRM logging, L3).
Processed messages get the mailbox's label (practice: recorded in ``mail_ingest_log``).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.connectors.real.team_backbone import practice_mailbox
from core.db.models import (
    FindRecord,
    InboxItemRecord,
    MailIngestRecord,
    OpportunityRecord,
    SendRecord,
    SuppressionEntry,
    UserAccount,
)
from core.integrations.gmail_client import GmailMessage, MailboxClient
from core.integrations.types import IntegrationError
from core.models.scope import require_client_id, scoped_select
from core.team.service import list_teammates, own_addresses, own_domains
from core.workflow.gates import PERSONAL_MAIL_DOMAINS
from pillar1_listings.email_alerts import parse_gmail_message

AUTOMATED_SENDER = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|notifications?@|newsletter|bounce|postmaster|billing@|invoice)", re.I)
LEAD_CUES = re.compile(
    r"\b(interested in|looking for|need (?:a|an|help|someone)|can you (?:help|build|fix)|quote|proposal|your services|"
    r"work with you|hire|project|website|redesign|maintenance|support plan|book a call|get in touch|enquir|inquir)\b",
    re.I,
)
REPLY_SUBJECT = re.compile(r"^\s*(re|aw|sv)\s*:", re.I)
REPLY_PILLARS = ("outbound", "communities", "jobs")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def mailbox_for(db: Session, client_id: str, teammate: UserAccount) -> MailboxClient:
    """Real Gmail when the connection is live and this teammate has a token file; else the practice mailbox."""
    from core.connectors.registry import check_connection_health
    from core.db.models import ConnectionRecord

    row = db.scalars(scoped_select(ConnectionRecord, client_id, ConnectionRecord.service == "gmail")).first()
    if row is not None and row.mode == "real" and (teammate.gmail_token_file or "").strip():
        if check_connection_health(db, client_id=client_id, service="gmail").healthy:
            from core.integrations.gmail_client import GmailClient
            from core.integrations.google_auth import GoogleTokenProvider, load_credentials

            creds = load_credentials(token_file=teammate.gmail_token_file)
            if creds is not None:
                return GmailClient(GoogleTokenProvider(creds, token_file=teammate.gmail_token_file))
    return practice_mailbox()


def _already(db: Session, cid: str, mailbox: str, message_id: str, *, shared: bool = False) -> bool:
    stmt = select(MailIngestRecord.id).where(
        MailIngestRecord.client_id == cid, MailIngestRecord.message_id == message_id
    )
    if not shared:
        stmt = stmt.where(MailIngestRecord.mailbox == mailbox)
    return db.scalars(stmt).first() is not None


def _participants(msg: GmailMessage) -> tuple[str, list[str]]:
    from core.crm.activity import addresses

    sender = addresses(msg.from_)
    return (sender[0] if sender else ""), addresses(msg.to, msg.cc)


def _match_thread(db: Session, cid: str, msg: GmailMessage, sender: str) -> OpportunityRecord | None:
    """A reply to something we sent: same Gmail thread / Message-ID, else same contact email or company domain."""
    refs = " ".join([msg.references or "", msg.thread_id or ""])
    if refs.strip():
        hit = db.scalars(
            scoped_select(SendRecord, cid, SendRecord.external_message_id != "", SendRecord.opportunity_id.is_not(None))
        ).all()
        for s in hit:
            if s.external_message_id and s.external_message_id in refs:
                return db.get(OpportunityRecord, s.opportunity_id)
    if not sender:
        return None
    dom = sender.rsplit("@", 1)[-1]
    personal = dom in PERSONAL_MAIL_DOMAINS
    rows = db.execute(
        select(OpportunityRecord, FindRecord)
        .join(FindRecord, FindRecord.id == OpportunityRecord.find_id)
        .where(
            OpportunityRecord.client_id == cid,
            OpportunityRecord.pillar.in_(REPLY_PILLARS),
            OpportunityRecord.status.in_(("sent", "handed_off", "replied")),
        )
        .order_by(OpportunityRecord.id.desc())
        .limit(500)
    ).all()
    for opp, find in rows:
        raw = find.raw_json or {}
        contact = str(raw.get("contact_email") or "").strip().lower()
        if contact and contact == sender:
            return opp
        if not personal:
            site = str(raw.get("website") or raw.get("domain") or find.url or "").lower()
            if contact.endswith("@" + dom) or (site and dom in site):
                return opp
    return None


def _thread_reply(db: Session, cid: str, msg: GmailMessage, opp: OpportunityRecord, sender: str, mailbox: str) -> dict[str, Any]:
    from core.ai.runner import HelperRunner
    from core.workflow.engine import WorkflowEngine

    engine = WorkflowEngine(db, cid)
    sorted_res, _mode = HelperRunner(db, cid).run(
        "reply_sorter", {"reply_text": msg.text_body or msg.snippet, "company_name": sender.rsplit("@", 1)[-1]}, prefer_real=True
    )
    category = str(sorted_res.get("category", "later"))
    send = db.scalars(scoped_select(SendRecord, cid, SendRecord.opportunity_id == opp.id).order_by(SendRecord.id.desc())).first()
    engine.record_outcome(opp, send=send, replied=True, metadata={"source": "gmail", "message_id": msg.id, "category": category})
    if category == "unsubscribe" or sorted_res.get("suppress_immediately"):
        if db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == sender)).first() is None:
            db.add(SuppressionEntry(client_id=cid, email=sender, reason="unsubscribe", source_detail=f"Gmail reply ({mailbox})"))
    find = db.get(FindRecord, opp.find_id)
    original = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)).first()
    item = InboxItemRecord(
        client_id=cid,
        pillar=opp.pillar,
        source_ref=f"gmail:{msg.id}",
        platform="gmail",
        channel_label=sender,
        title=f"Reply from {sender}: {msg.subject[:200]}",
        context_preview=(msg.text_body or msg.snippet or "")[:1500],
        draft_text=f"[HUMAN REPLY NEEDED] They replied ({category}). Read the reply and answer in Gmail, or write the answer here.",
        intent_score=9 if category == "interested" else 6,
        safety_flags_json=["human_only", f"reply_{category}"],
        origin="live" if (find and find.origin == "live") else "sample",
        ai_mode="none",
        send_mode="not_sent",
        assignee=(original.assignee if original else opp.assigned_owner) or "operator",
        priority=8 if category == "interested" else 5,
        decision="pending",
        workflow="outbound_reply_sorter" if opp.pillar == "outbound" else "",
        task_key="reply_sorting",
        publish_result_json={"thread_reply": {"opportunity_id": opp.id, "category": category, "message_id": msg.id}},
    )
    db.add(item)
    db.flush()
    from core.team.telegram import notify_owner_of_item

    try:
        with db.begin_nested():
            notify_owner_of_item(db, item)
    except Exception:  # noqa: BLE001
        pass
    return {"opportunity_id": opp.id, "inbox_item_id": item.id, "category": category}


def classify_and_handle(
    db: Session,
    cid: str,
    msg: GmailMessage,
    *,
    mailbox: str,
    teammate: UserAccount | None,
    origin: str,
) -> tuple[str, dict[str, Any]]:
    from core.crm.activity import log_email
    from core.inbound.desk import capture_from_gmail, get_inbound_settings, record_human_email_reply

    own_d, own_a = own_domains(db, cid), own_addresses(db, cid)
    sender, recipients = _participants(msg)
    result: dict[str, Any] = {}

    alert = parse_gmail_message(msg)
    if alert.kind != "not_a_job_alert":
        from pillar1_listings.email_alerts import ingest_alert_messages

        ingest_res = ingest_alert_messages(db, cid, [msg], origin=origin, trigger="gmail")
        return "job_alert", {
            "platform": alert.platform,
            "kind": alert.kind,
            "consumed": True,
            "counts": ingest_res.get("counts", {}),
            "warnings": ingest_res.get("warnings", []),
        }

    activity = log_email(db, cid, msg, mailbox=mailbox, own_domains=own_d, own_addresses=own_a)
    if activity is not None:
        result["deal_id"] = activity.deal_id
        result["activity_id"] = activity.id

    outgoing = bool(sender) and (sender in own_a or sender.rsplit("@", 1)[-1] in own_d)
    if outgoing:
        n = record_human_email_reply(db, cid, recipients)
        if n:
            result["human_replies_logged"] = n
        return ("deal_email" if activity is not None else "ignored"), result

    if not sender or AUTOMATED_SENDER.search(sender):
        return ("deal_email" if activity is not None else "ignored"), result

    opp = _match_thread(db, cid, msg, sender)
    if opp is not None:
        result.update(_thread_reply(db, cid, msg, opp, sender, mailbox))
        return "thread_reply", result

    cfg = get_inbound_settings(db, cid)
    inbound_boxes = {a.lower() for a in cfg.get("inbound_addresses") or []}
    if teammate is not None and teammate.team_role == "ops_inbound" and teammate.gmail_address:
        inbound_boxes.add(teammate.gmail_address.lower())
    to_inbound = any(r in inbound_boxes for r in recipients) or not inbound_boxes
    text = f"{msg.subject} {msg.text_body or msg.snippet}"
    if activity is None and to_inbound and not REPLY_SUBJECT.match(msg.subject or "") and LEAD_CUES.search(text):
        lead = capture_from_gmail(db, cid, msg, origin=origin)
        result.update({"inbound_lead_id": lead.id, "lead_status": lead.status})
        return "inbound_lead", result
    return ("deal_email" if activity is not None else "ignored"), result


def ingest_mailbox(
    db: Session,
    client_id: str,
    teammate: UserAccount,
    *,
    client: MailboxClient | None = None,
    max_messages: int = 50,
) -> dict[str, Any]:
    """Process new messages in one teammate's mailbox. Safe to run again: each message id is handled once."""
    cid = require_client_id(client_id)
    mailbox = (teammate.gmail_address or teammate.email or "").lower()
    box = client or mailbox_for(db, cid, teammate)
    practice = getattr(box, "mode", "practice") != "real"
    origin = "sample" if practice else "live"
    custom = (teammate.gmail_query or "").strip()
    # Real Gmail: one search covers received and sent mail. Practice: the shared sample mailbox is split by address.
    queries = [custom] if custom else ([f"to:{mailbox}", f"from:{mailbox}"] if practice else ["newer_than:3d -in:spam -in:trash"])
    counts: dict[str, int] = {"seen": 0, "new": 0, "job_alert": 0, "thread_reply": 0, "inbound_lead": 0, "deal_email": 0, "ignored": 0, "errors": 0}
    warnings: list[str] = []
    refs: list[dict[str, str]] = []
    try:
        for q in queries:
            for ref in box.list_messages(query=q, max_results=max_messages):
                if ref.get("id") not in {r.get("id") for r in refs}:
                    refs.append(ref)
    except IntegrationError as exc:
        return {"mailbox": mailbox, "counts": counts, "warnings": [f"Gmail error: {exc}"]}
    label_id = ""
    for ref in refs:
        counts["seen"] += 1
        mid = str(ref.get("id") or "")
        if not mid or _already(db, cid, mailbox, mid, shared=practice):
            continue
        try:
            msg = box.get_message(mid)
        except IntegrationError as exc:
            counts["errors"] += 1
            warnings.append(f"Could not read message {mid}: {exc}")
            continue
        target_client = getattr(msg, "target_client", None)
        _ = target_client
        try:
            with db.begin_nested():
                classification, result = classify_and_handle(db, cid, msg, mailbox=mailbox, teammate=teammate, origin=origin)
        except Exception as exc:  # noqa: BLE001 - one bad email never stops the mailbox
            classification, result = "ignored", {"error": str(exc)[:300]}
            counts["errors"] += 1
        counts["new"] += 1
        counts[classification] = counts.get(classification, 0) + 1
        sender, _r = _participants(msg)
        rec = MailIngestRecord(
            client_id=cid, mailbox=mailbox, message_id=mid, thread_id=msg.thread_id, sender=sender[:256],
            subject=(msg.subject or "")[:510], classification=classification, result_json=result,
        )
        try:
            with db.begin_nested():
                db.add(rec)
                db.flush()
        except IntegrityError:
            continue
        # Label so people can see what the tool handled (practice: recorded only).
        try:
            if not practice and hasattr(box, "find_label_id"):
                name = teammate.gmail_label or "GTM/Processed"
                label_id = label_id or box.find_label_id(name) or box.create_label(name)
                box.modify_labels(mid, add=[label_id])
            rec.labeled = True
        except IntegrationError as exc:
            warnings.append(f"Label not added to {mid}: {exc}")
    db.flush()
    return {"mailbox": mailbox, "counts": counts, "warnings": warnings, "practice": practice}


def ingest_all(db: Session, client_id: str) -> dict[str, Any]:
    """Run the ingest for every teammate mailbox that feeds this workspace."""
    cid = require_client_id(client_id)
    out = []
    for u in list_teammates(db, cid):
        if not (u.gmail_address or "").strip():
            continue
        if (u.mailbox_client_id or "humble_solutions") != cid:
            continue
        out.append(ingest_mailbox(db, cid, u))
    db.commit()
    totals: dict[str, int] = {}
    for r in out:
        for k, v in r["counts"].items():
            totals[k] = totals.get(k, 0) + int(v)
    return {"entity_id": cid, "mailboxes": out, "totals": totals}


def take_pending_alert_jobs(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Hand buffered alert jobs to the jobs workflow once (marks them consumed)."""
    cid = require_client_id(client_id)
    rows = db.scalars(
        scoped_select(MailIngestRecord, cid, MailIngestRecord.classification == "job_alert").order_by(MailIngestRecord.id)
    ).all()
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        res = dict(r.result_json or {})
        if res.get("consumed"):
            continue
        for job in res.get("jobs", []):
            if job.get("external_id") in seen:
                continue
            seen.add(job.get("external_id"))
            jobs.append(job)
        res["consumed"] = True
        r.result_json = res
        if len(jobs) >= limit:
            break
    db.flush()
    return jobs
