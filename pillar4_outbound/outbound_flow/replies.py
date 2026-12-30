"""Reply Sorter (Sprint 5):

- Classifies inbound replies via ``reply_sorter`` (L3) + deterministic 100% unsubscribe/bounce guardrails.
- Unsubscribes and bounces are immediately added to ``SuppressionEntry`` and stop all pending/follow-up sends.
- Positive / question replies (``interested``) stop automated follow-ups, create/update ``CRMDeal`` + ``DealActivity``,
  and route a response draft to Inbox at L2 for human approval.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.crm.activity import log_activity, match_deal
from core.crm.service import ENTITY_NAME_MAP, create_deal
from core.db.models import (
    CRMDeal,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    RunRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import evaluate_lead_gates
from core.workflow.inbox_service import approve_inbox_item, reject_inbox_item
from pillar4_outbound.outbound_flow.common import (
    OWNER,
    PILLAR,
    REPLY_RUN,
    TASK_REPLIES,
    WORKFLOW_REPLY,
    clean_copy,
    iso,
    lead_by_email,
    raw_update,
    utcnow,
)

UNSUBSCRIBE_RE = re.compile(
    r"(\bunsubscribe\b|\bopt[- ]?out\b|\bremove me\b|\btake me off\b|\bdo not (email|contact)\b|"
    r"\bdon'?t (email|contact)\b|\bdelete my email\b|\bstop emailing\b|\A\s*stop\s*[.!]?\s*\Z)",
    re.I,
)
BOUNCE_RE = re.compile(
    r"(mailer-daemon|delivery status notification|undeliverable|address not found|"
    r"user unknown|mailbox unavailable|550 5\.1\.1|permanent error|message blocked|bounce)",
    re.I,
)
OOO_RE = re.compile(
    r"(out of (the )?office|\booo\b|auto[- ]?reply|automatic reply|annual leave|parental leave|"
    r"on vacation|travelling|limited access to email|returning on)",
    re.I,
)
LATER_RE = re.compile(
    r"(next quarter|next year|revisit|circle back|check back|later in the year|maybe later|"
    r"after the holidays|in \d+ months|\bin q[1-4]\b|no budget until|at the moment.*later)",
    re.I,
)
NOT_INTERESTED_RE = re.compile(
    r"(\bnot interested\b|\bno thanks\b|\bno need\b|\bnot a fit\b|happy with our current|"
    r"already have a tool|built something in house|we will pass|we'll pass)",
    re.I,
)


def classify_reply(
    db: Session,
    client_id: str,
    reply_text: str,
    *,
    company_name: str = "",
    subject: str = "",
    is_bounce: bool = False,
    prefer_real: bool = True,
) -> dict[str, Any]:
    """Classify an outbound reply with ``reply_sorter`` + deterministic 100% unsubscribe/bounce guardrails."""
    cid = require_client_id(client_id)
    text = (reply_text or "").strip()
    combined = f"{subject} {text}".strip()

    if is_bounce or BOUNCE_RE.search(combined):
        return {
            "category": "bounce",
            "suppress_immediately": True,
            "confidence": 0.99,
            "ai_mode": "none",
            "reasons": ["Bounce or delivery failure detected."],
        }

    # 100% unsubscribe stop before/regardless of LLM
    if UNSUBSCRIBE_RE.search(text):
        return {
            "category": "unsubscribe",
            "suppress_immediately": True,
            "confidence": 0.99,
            "ai_mode": "none",
            "reasons": ["Explicit opt-out / unsubscribe wording matched."],
        }

    runner = HelperRunner(db, cid)
    out, ai_mode, _w = runner.run_with_meta(
        "reply_sorter",
        {"reply_text": text, "company_name": company_name, "subject": subject},
        prefer_real=prefer_real,
    )
    cat = str(out.get("category") or "later")
    conf = float(out.get("confidence", 0.9) or 0.9)
    suppress = bool(out.get("suppress_immediately", False))

    # Deterministic practice/guardrail refinement so out_of_office / later / not_interested stay >= 95% accurate
    if OOO_RE.search(combined):
        cat = "out_of_office"
        suppress = False
    elif LATER_RE.search(text):
        cat = "later"
        suppress = False
    elif NOT_INTERESTED_RE.search(text) and cat == "interested":
        cat = "not_interested"
        suppress = False
    elif cat == "unsubscribe" or suppress:
        cat = "unsubscribe"
        suppress = True

    return {
        "category": cat,
        "suppress_immediately": suppress,
        "confidence": conf,
        "ai_mode": ai_mode,
        "reasons": list(out.get("confidence_reasons") or [f"Classified as {cat}"]),
    }


def add_suppression(
    db: Session,
    client_id: str,
    email: str,
    *,
    reason: str = "unsubscribe",
    source_detail: str = "",
) -> tuple[SuppressionEntry, bool]:
    cid = require_client_id(client_id)
    clean = (email or "").strip().lower()
    if not clean or "@" not in clean:
        raise ValueError("Valid email address is required for suppression.")
    existing = db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == clean)).first()
    if existing is not None:
        return existing, False
    row = SuppressionEntry(
        client_id=cid,
        email=clean,
        reason=(reason or "unsubscribe").strip()[:64],
        source_detail=(source_detail or "").strip()[:256],
    )
    db.add(row)
    db.flush()
    return row, True


def list_suppression(db: Session, client_id: str, limit: int = 200) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(
        scoped_select(SuppressionEntry, cid).order_by(SuppressionEntry.id.desc()).limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "email": r.email,
            "reason": r.reason,
            "source_detail": r.source_detail,
            "created_at": iso(r.created_at),
        }
        for r in rows
    ]


def remove_suppression(db: Session, client_id: str, entry_id: int) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = verify_client_record(db, SuppressionEntry, entry_id, cid)
    if row is None:
        raise KeyError(f"Suppression entry {entry_id} not found")
    db.delete(row)
    db.flush()
    return {"deleted": True, "id": entry_id}


def _stop_lead_sequence(db: Session, client_id: str, email: str, *, reason: str) -> int | None:
    """Stop active sequence on matching outbound lead and reject any pending outbound emails."""
    lead_find = lead_by_email(db, client_id, email)
    opp_id: int | None = None
    if lead_find is not None:
        raw_update(lead_find, sequence_stopped=True, stop_reason=reason, replied=True)
        opp = db.scalars(
            scoped_select(OpportunityRecord, client_id, OpportunityRecord.find_id == lead_find.id)
        ).first()
        if opp is not None:
            opp_id = opp.id
            if opp.status in ("sent", "handed_off"):
                opp.status = "replied"
            elif opp.status in ("qualified", "drafted", "in_inbox", "approved") and reason in ("unsubscribe", "bounce", "not_interested"):
                opp.status = "lost"
            pending = db.scalars(
                scoped_select(
                    InboxItemRecord,
                    client_id,
                    InboxItemRecord.opportunity_id == opp.id,
                    InboxItemRecord.decision == "pending",
                )
            ).all()
            for it in pending:
                reject_inbox_item(db, it.id, reason=f"Stopped: {reason}")
    return opp_id


def handle_outbound_reply(
    db: Session,
    client_id: str,
    *,
    sender_email: str,
    reply_text: str,
    company_name: str = "",
    subject: str = "",
    source_detail: str = "Outbound Sequence",
    external_id: str = "",
    is_bounce: bool = False,
    prefer_real: bool = True,
) -> dict[str, Any]:
    """Full Reply Sorter pipeline: classify -> suppress/stop -> CRM deal + L2 response draft on interested."""
    cid = require_client_id(client_id)
    clean_email = (sender_email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("sender_email must be a valid email address.")
    text = (reply_text or "").strip()
    if not text and not is_bounce:
        raise ValueError("reply_text cannot be empty.")

    res = classify_reply(
        db,
        cid,
        text,
        company_name=company_name,
        subject=subject,
        is_bounce=is_bounce,
        prefer_real=prefer_real,
    )
    category = res["category"]
    suppressed = False
    suppression_added = False
    deal_id: int | None = None
    inbox_id: int | None = None

    lead_find = lead_by_email(db, cid, clean_email)
    lead_raw = (lead_find.raw_json or {}) if lead_find else {}
    resolved_company = (company_name or lead_raw.get("company_name") or clean_email.split("@")[-1]).strip()
    resolved_contact = str(lead_raw.get("contact_name") or clean_email.split("@")[0]).strip()

    # Every reply stops further automated cold follow-ups
    lead_opp_id = _stop_lead_sequence(db, cid, clean_email, reason=category)

    eng = WorkflowEngine(db, cid)
    if lead_opp_id is not None:
        lead_opp = db.get(OpportunityRecord, lead_opp_id)
        if lead_opp is not None:
            eng.record_outcome(
                lead_opp,
                replied=True,
                metadata={"channel": "outbound_reply", "category": category, "sender_email": clean_email},
            )

    if category in ("unsubscribe", "bounce") or res["suppress_immediately"]:
        sup_reason = "bounced" if category == "bounce" else "unsubscribe"
        _, suppression_added = add_suppression(db, cid, clean_email, reason=sup_reason, source_detail=source_detail)
        suppressed = True
        deal, _, _ = match_deal(db, cid, [clean_email])
        if deal is not None:
            log_activity(
                db,
                client_id=cid,
                deal=deal,
                kind="email_in",
                source="outbound_reply",
                external_id=external_id or f"reply-sup-{hashlib.sha1(f'{clean_email}:{text}'.encode()).hexdigest()[:12]}",
                subject=subject or f"Outbound reply ({category})",
                summary=text[:300],
                actor=clean_email,
                match_rule="full_email",
            )
            deal_id = deal.id

    elif category == "interested":
        deal, match_rule, _ = match_deal(db, cid, [clean_email])
        if deal is None:
            deal = create_deal(
                db,
                entity_id=cid,
                source_pillar="Pillar 4",
                source_detail=source_detail,
                company_name=resolved_company,
                contact_name=resolved_contact,
                contact_email=clean_email,
                domain=str(lead_raw.get("domain") or ""),
                stage="Replied",
                notes=f"Positive outbound reply: {text[:300]}",
            )
            match_rule = "created"
        elif deal.stage == "Lead":
            deal.stage = "Replied"
        deal_id = deal.id

        act_ext = external_id or f"reply-int-{hashlib.sha1(f'{clean_email}:{text}'.encode()).hexdigest()[:12]}"
        log_activity(
            db,
            client_id=cid,
            deal=deal,
            kind="email_in",
            source="outbound_reply",
            external_id=act_ext,
            subject=subject or f"Interested reply from {resolved_company}",
            summary=text[:400],
            actor=clean_email,
            match_rule=match_rule or "full_email",
        )

        # Gate 3 check before AI writes a response draft (L2)
        gate = evaluate_lead_gates(
            db,
            client_id=cid,
            title=subject or resolved_company,
            body=text,
            score=8,
            email=clean_email,
            company_name=resolved_company,
        )
        reply_ext_id = external_id or f"ob-reply-{hashlib.sha1(f'{cid}:{clean_email}:{text}'.encode()).hexdigest()[:16]}"
        r_find, _ = eng.ingest_find(
            pillar=PILLAR,
            platform="email",
            external_id=reply_ext_id,
            url=str(lead_raw.get("website") or ""),
            title=f"Reply from {resolved_company}: {(subject or text)[:120]}",
            body=text,
            origin="live" if lead_find and lead_find.origin == "live" else "sample",
            raw_json={
                "record_kind": "outbound_reply",
                "contact_email": clean_email,
                "contact_name": resolved_contact,
                "company_name": resolved_company,
                "category": category,
                "deal_id": deal_id,
                "reply_subject": subject or f"Re: {resolved_company}",
            },
        )
        r_opp = eng.score_find(
            r_find,
            score=9,
            reasons=[f"Interested outbound reply ({category})"],
            matched_service=str(lead_raw.get("matched_service") or "assignx_saas"),
            region=str(lead_raw.get("country") or "global"),
            tier=gate.tier,
            tier_signals=list(gate.tier_signals),
            assigned_owner=OWNER,
        )
        if not gate.may_ai_speak:
            draft_text = f"[HUMAN HANDOFF REQUIRED] {gate.ai_block_reason}"
            draft_ai_mode = "none"
            draft_conf = 0.0
        else:
            rep_out, draft_ai_mode, _rw = HelperRunner(db, cid).run_with_meta(
                "inbound_replier",
                {
                    "contact_name": resolved_contact,
                    "company_name": resolved_company,
                    "title": subject or f"Reply from {resolved_company}",
                    "body": text,
                    "requested_service": str(lead_raw.get("matched_service") or ""),
                },
                prefer_real=prefer_real,
            )
            draft_text = clean_copy(str(rep_out.get("reply_text") or f"Hi {resolved_contact}, thanks for your reply. A person on our team will follow up shortly."))
            draft_conf = float(rep_out.get("confidence", 0.75) or 0.75)

        if r_opp.status in ("found", "qualified", "rejected"):
            draft = eng.save_draft(
                r_opp,
                kind="reply",
                text=draft_text,
                ai_mode=draft_ai_mode,
                checks_passed={"confidence": draft_conf, "source_text": text},
            )
            flags = ["outbound_reply_response"]
            if not gate.may_ai_speak:
                flags.append("human_only_gate")
            inbox = eng.push_to_inbox(
                r_opp,
                draft,
                assignee=OWNER,
                priority=9,
                channel_label=clean_email,
                source_ref=f"outbound_reply:{category}",
                safety_flags=flags,
                workflow_name=WORKFLOW_REPLY,
                auto_dispatch_if_earned=False,  # Always L2 human approval
                human_only=not gate.may_ai_speak,
                task_key=TASK_REPLIES,
            )
            inbox.automation_level = "L2"
            inbox_id = inbox.id

    run = RunRecord(
        client_id=cid,
        workflow=REPLY_RUN,
        trigger="webhook",
        counts_json={
            "found": 1,
            "category": category,
            "suppressed": 1 if suppressed else 0,
            "deal_created": 1 if deal_id else 0,
            "drafted": 1 if inbox_id else 0,
        },
        warnings_json=[],
        status="completed",
        summary=f"Reply from {clean_email} sorted as '{category}'" + (" and suppressed." if suppressed else "."),
        duration_ms=1,
        started_at=utcnow(),
        finished_at=utcnow(),
    )
    db.add(run)
    db.flush()

    return {
        "client_id": cid,
        "sender_email": clean_email,
        "company_name": resolved_company,
        "category": category,
        "confidence": res["confidence"],
        "ai_mode": res["ai_mode"],
        "suppressed": suppressed,
        "suppression_added": suppression_added,
        "sequence_stopped": True,
        "deal_id": deal_id,
        "inbox_id": inbox_id,
    }


def approve_reply_response(
    db: Session,
    client_id: str,
    inbox_id: int,
    *,
    edited_text: str | None = None,
    reviewed_by: str = "operator",
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or item.pillar != PILLAR:
        raise KeyError(f"Reply draft {inbox_id} not found")
    updated = approve_inbox_item(
        db,
        item.id,
        edited_text=edited_text,
        publish_now=True,
        reviewed_by=reviewed_by,
        commit=False,
    )
    return {
        "inbox_id": updated.id,
        "decision": updated.decision,
        "send_mode": updated.send_mode,
        "publish_result": dict(updated.publish_result_json or {}),
    }


def list_replies_overview(db: Session, client_id: str, limit: int = 100) -> dict[str, Any]:
    cid = require_client_id(client_id)
    finds = db.scalars(
        scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR).order_by(FindRecord.id.desc()).limit(limit)
    ).all()
    reply_items: list[dict[str, Any]] = []
    for f in finds:
        raw = f.raw_json or {}
        if raw.get("record_kind") != "outbound_reply":
            continue
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        inbox = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)).first() if opp else None
        reply_items.append(
            {
                "find_id": f.id,
                "inbox_id": inbox.id if inbox else None,
                "company_name": raw.get("company_name", ""),
                "contact_email": raw.get("contact_email", ""),
                "category": raw.get("category", "interested"),
                "reply_text": f.body,
                "draft_text": ((inbox.edited_text or inbox.draft_text) if inbox else ""),
                "decision": inbox.decision if inbox else "none",
                "send_mode": inbox.send_mode if inbox else "not_sent",
                "deal_id": raw.get("deal_id"),
                "created_at": iso(f.created_at),
            }
        )
    suppressed = list_suppression(db, cid)
    runs = db.scalars(
        scoped_select(RunRecord, cid, RunRecord.workflow == REPLY_RUN).order_by(RunRecord.id.desc()).limit(25)
    ).all()
    recent_runs = [
        {"id": r.id, "summary": r.summary, "counts": r.counts_json or {}, "at": iso(r.started_at)}
        for r in runs
    ]
    return {
        "replies": reply_items,
        "suppression": suppressed,
        "recent_classifications": recent_runs,
    }
