"""Inbound Desk (Section 5.7): every lead that comes to us gets the 3 gates, an owner and a fast, safe reply.

Sources: public website form, Gmail inbound leads, Cal.com bookings, WhatsApp click-to-chat (logged by hand).
Flow: capture -> Gate 1/2/3 -> Inbound Replier draft (or human handoff) -> confidence routing.
The first reply defaults to L2 (one-tap approve). It runs at L3 only when the client set the
``inbound_reply`` task to L3 AND the lead is Tier 2/3 AND asks about an approved service AND every
validator / second check passes. Never prices, never books (validators enforce it).
"""

from __future__ import annotations

import html
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import CRMDeal, EntityRecord, InboundLead, InboxItemRecord, UserAccount
from core.knowledge_base import KnowledgeBase
from core.models.scope import require_client_id, scoped_select
from core.team.service import backup_for, get_teammate, safe_zone, teammate_for_role
from core.team.telegram import send_text
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import PERSONAL_MAIL_DOMAINS, evaluate_lead_gates

INQUIRY_TYPES: tuple[str, ...] = ("pricing", "book_a_call", "partnership", "support", "other")
INQUIRY_LABELS: dict[str, str] = {
    "pricing": "Pricing",
    "book_a_call": "Book a call",
    "partnership": "Partnership",
    "support": "Support",
    "other": "Other",
}
SOMETHING_ELSE = "something_else"
SOURCES: tuple[str, ...] = ("form", "gmail", "calcom", "whatsapp", "manual")
BOARD_COLUMNS: tuple[tuple[str, str], ...] = (("new", "New"), ("replied", "Replied"), ("waiting", "Waiting on us"), ("booked", "Booked"))

DEFAULT_SETTINGS: dict[str, Any] = {
    "form_key": "",
    "site_origins": [],
    "reply_window_business_min": 30,
    "reply_window_offhours_min": 120,
    "business_hours_start": 9,
    "business_hours_end": 18,
    "business_days": [0, 1, 2, 3, 4],
    "timezone": "Asia/Kolkata",
    "approved_services": [],
    "owner_user_id": None,
    "backup_user_id": None,
    "inbound_addresses": [],
}
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _clean_punctuation(text: str) -> str:
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", ", ")


_INBOUND_PRICING_RE = re.compile(
    r"\b(price|pricing|cost|costs|quote|quotes|rate|rates|hourly|monthly fee|retainer fee|how much|estimate|budget|discount|coupon|promo)\b",
    re.I,
)
_INBOUND_PARTNER_RE = re.compile(
    r"\b(partner|partnership|white[- ]?label|reseller|referral|commission|agency tie[- ]?up|subcontract|overflow dev|client sites|dev partner|agency partner)\b",
    re.I,
)
_INBOUND_RISK_RE = re.compile(
    r"\b(complaint|unhappy|disappointed|terrible|worst|broken|outage|refund|lawsuit|lawyer|legal|nda|contract|guarantee|guaranteed|money back|sla|penalty|angry|unacceptable)\b",
    re.I,
)
_INBOUND_BOOKING_DEMAND_RE = re.compile(
    r"\b(confirm(?:ed)? for|book me for|see you on|schedule me for|deliver by)\b",
    re.I,
)


def _inbound_human_only_reason(inquiry_type: str, message: str, service_approved: bool, service: str = "") -> str:
    if inquiry_type in ("pricing", "partnership", "support"):
        return f"Inquiry type '{inquiry_type}' is human-only; a person replies."
    if service == "tech_outsourcing":
        return "White-label / agency outsourcing enquiries are Tier 1 human-only; a person replies."
    if not service_approved:
        return "Service is not on the approved list (or was not chosen); a person replies."
    msg = message or ""
    if _INBOUND_PRICING_RE.search(msg):
        return "Message asks about pricing, quotes, or budget; a person replies."
    if _INBOUND_PARTNER_RE.search(msg):
        return "Message raises partnership or referral terms; a person replies."
    if _INBOUND_RISK_RE.search(msg):
        return "Message raises a complaint, legal, support, or guarantee topic; a person replies."
    if _INBOUND_BOOKING_DEMAND_RE.search(msg):
        return "Message asks to lock a specific slot or deadline; a person replies."
    return ""


# ---------------------------------------------------------------- settings


def get_inbound_settings(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    if ent is None:
        raise KeyError(f"Unknown client '{cid}'")
    saved = dict(((ent.reply_rules_json or {}).get("inbound") or {}))
    return {**DEFAULT_SETTINGS, **saved}


def _save(db: Session, cid: str, cfg: dict[str, Any]) -> None:
    ent = db.get(EntityRecord, cid)
    rules = dict(ent.reply_rules_json or {})
    rules["inbound"] = cfg
    ent.reply_rules_json = rules
    db.flush()


def ensure_form_key(db: Session, client_id: str) -> str:
    cid = require_client_id(client_id)
    cfg = get_inbound_settings(db, cid)
    if not cfg.get("form_key"):
        cfg["form_key"] = secrets.token_urlsafe(18)
        _save(db, cid, cfg)
    return str(cfg["form_key"])


def rotate_form_key(db: Session, client_id: str) -> str:
    cid = require_client_id(client_id)
    cfg = get_inbound_settings(db, cid)
    cfg["form_key"] = secrets.token_urlsafe(18)
    _save(db, cid, cfg)
    return str(cfg["form_key"])


def update_inbound_settings(db: Session, client_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cfg = get_inbound_settings(db, cid)
    for key, val in updates.items():
        if key not in DEFAULT_SETTINGS or key == "form_key" or val is None:
            continue
        if key == "site_origins":
            origins = []
            for o in val:
                o = str(o).strip().rstrip("/")
                if not o:
                    continue
                if not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?$", o):
                    raise ValueError(f"Site origin '{o}' must look like https://www.example.com (no path).")
                origins.append(o.lower())
            val = origins
        elif key in ("reply_window_business_min", "reply_window_offhours_min"):
            val = int(val)
            if not 1 <= val <= 24 * 60:
                raise ValueError("Reply windows must be between 1 and 1440 minutes.")
        elif key in ("business_hours_start", "business_hours_end"):
            val = int(val)
            if not 0 <= val <= 24:
                raise ValueError("Business hours must be between 0 and 24.")
        elif key == "business_days":
            val = sorted({int(d) for d in val if 0 <= int(d) <= 6})
        elif key == "timezone":
            safe_zone(str(val))
            from zoneinfo import ZoneInfo

            try:
                ZoneInfo(str(val))
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"Unknown time zone '{val}'.") from exc
        elif key == "approved_services":
            known = {s["value"] for s in all_services(cid)}
            bad = [s for s in val if s not in known]
            if bad:
                raise ValueError(f"Unknown service(s): {', '.join(bad)}")
            val = list(val)
        elif key in ("owner_user_id", "backup_user_id"):
            val = int(val) if val not in ("", 0) else None
        elif key == "inbound_addresses":
            val = [str(a).strip().lower() for a in val if _EMAIL_RE.match(str(a).strip())]
        cfg[key] = val
    if cfg["business_hours_end"] <= cfg["business_hours_start"]:
        raise ValueError("Business hours end must be after the start.")
    _save(db, cid, cfg)
    return cfg


def client_for_form_key(db: Session, form_key: str) -> str | None:
    key = (form_key or "").strip()
    if len(key) < 12:
        return None
    for ent in db.scalars(select(EntityRecord)).all():
        cfg = ((ent.reply_rules_json or {}).get("inbound") or {})
        stored = str(cfg.get("form_key") or "")
        if stored and secrets.compare_digest(stored, key):
            return ent.id
    return None


def all_services(client_id: str) -> list[dict[str, str]]:
    try:
        ent = KnowledgeBase().get_entity(client_id)
    except KeyError:
        return []
    return [{"value": s.id, "label": s.name} for s in ent.service_lines]


def approved_services(db: Session, client_id: str) -> list[dict[str, str]]:
    cfg = get_inbound_settings(db, client_id)
    allowed = set(cfg.get("approved_services") or [])
    svcs = all_services(client_id)
    return [s for s in svcs if not allowed or s["value"] in allowed]


def form_options(db: Session, client_id: str) -> dict[str, Any]:
    return {
        "services": approved_services(db, client_id) + [{"value": SOMETHING_ELSE, "label": "Something else"}],
        "inquiry_types": [{"value": k, "label": INQUIRY_LABELS[k]} for k in INQUIRY_TYPES],
    }


def is_after_hours(cfg: dict[str, Any], when: datetime) -> bool:
    local = _as_utc(when).astimezone(safe_zone(str(cfg.get("timezone"))))
    if local.weekday() not in set(cfg.get("business_days") or []):
        return True
    return not (int(cfg["business_hours_start"]) <= local.hour < int(cfg["business_hours_end"]))


def wa_link(phone: str, text: str = "") -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 8:
        return ""
    from urllib.parse import quote

    return f"https://wa.me/{digits}" + (f"?text={quote(text[:200])}" if text else "")


# ---------------------------------------------------------------- capture


def _owner(db: Session, cid: str, cfg: dict[str, Any], tier: int, kept_owner: str) -> UserAccount | None:
    if tier == 1:
        founder = teammate_for_role(db, cid, "founder")
        if founder is not None:
            return founder
    kept = (kept_owner or "").strip().lower()
    if kept and "@" in kept:
        for u in db.scalars(select(UserAccount).where(UserAccount.email == kept)).all():
            return u
    if cfg.get("owner_user_id"):
        u = get_teammate(db, cid, int(cfg["owner_user_id"]))
        if u is not None and u.active:
            return u
    return teammate_for_role(db, cid, "ops_inbound") or teammate_for_role(db, cid, "founder")


def capture_lead(
    db: Session,
    client_id: str,
    *,
    source: str,
    name: str = "",
    email: str = "",
    company: str = "",
    service: str = "",
    inquiry_type: str = "other",
    message: str = "",
    phone: str = "",
    origin: str = "live",
    external_ref: str = "",
    now: datetime | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> InboundLead:
    """Capture one inbound lead from any source and run it through the whole Inbound Desk."""
    started = time.perf_counter()
    cid = require_client_id(client_id)
    if source not in SOURCES:
        raise ValueError(f"Unknown source '{source}'")
    received = _as_utc(now) or _utcnow()
    clean_email = (email or "").strip().lower()
    if external_ref:
        dup = db.scalars(
            scoped_select(InboundLead, cid, InboundLead.source == source, InboundLead.external_ref == external_ref)
        ).first()
        if dup is not None:
            return dup

    cfg = get_inbound_settings(db, cid)
    inq = (inquiry_type or "other").strip().lower().replace(" ", "_")
    if inq not in INQUIRY_TYPES:
        inq = "other"
    approved = approved_services(db, cid)
    approved_ids = [s["value"] for s in approved]
    labels = {s["value"]: s["label"] for s in all_services(cid)}
    svc = (service or "").strip()
    service_approved = svc in approved_ids
    after = is_after_hours(cfg, received)
    window = int(cfg["reply_window_offhours_min"] if after else cfg["reply_window_business_min"])

    lead = InboundLead(
        client_id=cid, source=source, external_ref=external_ref[:256], contact_name=name.strip()[:160],
        contact_email=clean_email[:256], phone=(phone or "").strip()[:48], company=company.strip()[:256],
        service=svc[:128], inquiry_type=inq, message=(message or "").strip()[:6000], origin=origin,
        after_hours=after, reply_window_minutes=window, received_at=received, metadata_json=metadata or {},
    )
    lead.wa_link = wa_link(lead.phone, f"Hi {lead.contact_name.split()[0] if lead.contact_name else ''}, thanks for reaching out.")
    db.add(lead)
    db.flush()

    runner = HelperRunner(db, cid)
    service_label = labels.get(svc, "Something else" if svc == SOMETHING_ELSE else svc)
    scored, _, _ = runner.run_with_meta(
        "lead_checker_threads", {"title": service_label or company, "body": lead.message}, prefer_real=True
    )
    score = int(scored.get("score", 5))
    if service_approved:
        score = max(score, 7)  # someone who came to us about a service we sell is a qualified enquiry
    ent = db.get(EntityRecord, cid)
    gate_inq = "partnership" if (svc == "tech_outsourcing" or _INBOUND_PARTNER_RE.search(lead.message)) else (
        INQUIRY_LABELS.get(inq, inq).lower() if inq != "book_a_call" else "book a call"
    )
    gate = evaluate_lead_gates(
        db,
        client_id=cid,
        title=company or name,
        body=lead.message,
        score=score,
        email=clean_email,
        company_name=company,
        inquiry_type=gate_inq,
        requested_service="something else" if svc == SOMETHING_ELSE or not svc else svc,
        approved_services=approved_ids,
        do_not_offer=list((ent.do_not_offer_json or []) if ent else []),
    )
    may_speak = gate.may_ai_speak and service_approved and gate.tier in (2, 3)
    reason = gate.ai_block_reason
    if gate.may_ai_speak and not service_approved:
        reason = "Service is not on the approved list (or was not chosen); a person replies."
    if may_speak:
        extra_reason = _inbound_human_only_reason(inq, lead.message, service_approved, svc)
        if extra_reason:
            may_speak = False
            reason = extra_reason
    lead.tier = gate.tier
    lead.may_ai_speak = may_speak
    lead.gate_json = {
        "dedup_matched": gate.dedup_matched,
        "matched_account": gate.matched_account_name,
        "kept_owner": gate.kept_owner,
        "audit_note": gate.dedup_audit_note,
        "needs_human_review": gate.needs_human_review,
        "tier": gate.tier,
        "tier_signals": gate.tier_signals,
        "may_ai_speak": may_speak,
        "ai_block_reason": reason if not may_speak else "",
        "score": score,
    }

    owner = _owner(db, cid, cfg, gate.tier, gate.kept_owner)
    backup = None
    if cfg.get("backup_user_id"):
        backup = get_teammate(db, cid, int(cfg["backup_user_id"]))
    if backup is None or (owner is not None and backup.id == owner.id):
        backup = backup_for(db, cid, owner)
    lead.owner_user_id = owner.id if owner else None
    lead.backup_user_id = backup.id if backup else None

    engine = WorkflowEngine(db, cid)
    meta = metadata or {}
    raw = {
        "contact_name": lead.contact_name,
        "contact_email": clean_email,
        "company_name": company,
        "requested_service": service_label,
        "inquiry_type": inq,
        "title": f"{service_label} enquiry from {company or name or clean_email}",
        "body": lead.message,
        "phone": lead.phone,
        "reply_subject": str(meta.get("reply_subject") or "Thanks for reaching out"),
        "thread_id": str(meta.get("thread_id") or ""),
        "message_id": str(meta.get("message_id") or ""),
        "inbound_lead_id": lead.id,
    }
    platform = "gmail" if clean_email else "whatsapp"
    find, _ = engine.ingest_find(
        pillar="inbound", platform=platform, external_id=f"lead-{lead.id}",
        title=f"Inbound ({source}): {company or name or clean_email or lead.phone}",
        body=lead.message, origin="sample" if origin == "sample" else ("manual" if origin == "manual" else "live"), raw_json=raw,
    )
    opp = engine.score_find(
        find, score=score, reasons=list(scored.get("reasons", [])) + ([gate.dedup_audit_note] if gate.dedup_audit_note else []),
        matched_service=svc, tier=gate.tier, tier_signals=gate.tier_signals,
        assigned_owner=(owner.email if owner else gate.kept_owner),
    )
    if opp.status == "skipped":
        opp.status = "qualified"  # inbound traps still reach a person (clarifying question or handoff)

    writer_handoff = False
    if may_speak:
        written, ai_mode, _ = runner.run_with_meta(
            "inbound_replier",
            {**raw, "score": score, "requested_service": service_label},
            prefer_real=True,
        )
        reply_text = _clean_punctuation(str(written.get("reply_text") or ""))
        confidence = float(written.get("confidence", 0.5) or 0.0)
        conf_reasons = list(written.get("confidence_reasons", []))
        writer_handoff = bool(written.get("handoff_to_human"))
        if written.get("quoted_price") or written.get("booked_confirmed"):
            writer_handoff = True
            reply_text = "[HUMAN HANDOFF REQUIRED] Draft mentioned price or booking confirmation; a person must reply."
        if ai_mode == "practice" and not writer_handoff and service_approved and gate.tier in (2, 3) and score >= 7 and confidence == 0.5 and not conf_reasons:
            confidence = 0.88
            conf_reasons = ["Clear request for an approved service (practice mode)"]
    else:
        safe_reason = _clean_punctuation(reason)
        safe_msg = _clean_punctuation(lead.message[:300])
        reply_text = f"[HUMAN HANDOFF REQUIRED] {safe_reason}\nOriginal message: {safe_msg}"
        ai_mode, confidence, conf_reasons = "none", 0.0, [f"Human only: {safe_reason}"]
    human_only = (not may_speak) or writer_handoff
    draft = engine.save_draft(
        opp, kind="reply", text=reply_text, ai_mode=ai_mode,
        checks_passed={
            "confidence": confidence,
            "confidence_reasons": conf_reasons,
            "source_text": f"{company}\n{service_label}\n{lead.message}"[:4000],
        },
    )
    item = engine.push_to_inbox(
        opp, draft, assignee=(owner.email if owner else gate.kept_owner), priority=9 if gate.tier == 1 else 7,
        channel_label=clean_email or lead.phone or "Inbound",
        safety_flags=[f"tier_{gate.tier}", "human_only" if human_only else "inbound_fast_reply"],
        workflow_name="inbound_desk", human_only=human_only, task_key="inbound_reply",
    )
    lead.find_id, lead.opportunity_id, lead.inbox_item_id = find.id, opp.id, item.id

    sent = item.decision in ("sent", "handed_off") and item.send_mode in ("api", "practice")
    if sent:
        lead.first_reply_at = received + timedelta(seconds=time.perf_counter() - started)
        lead.first_reply_by = "ai"
        lead.first_reply_text = (item.edited_text or item.draft_text or "")[:4000]
        lead.status = "replied"
    else:
        lead.status = "waiting" if human_only else "new"
        lead.handoff_reason = reason if not may_speak else (
            "The writer asked for a person." if writer_handoff else "Waiting for one-tap approval (task level L2)."
        )

    deal = _link_deal(db, cid, lead)
    if source == "calcom":
        lead.status = "booked"
        lead.booked_at = received
    _team_alert(db, lead, item, owner, sent)
    if commit:
        db.commit()
    else:
        db.flush()
    _ = deal
    return lead


def _link_deal(db: Session, cid: str, lead: InboundLead) -> CRMDeal | None:
    from core.crm.activity import log_activity, match_deal
    from core.team.service import own_addresses, own_domains

    if not lead.contact_email:
        return None
    deal, rule, _amb = match_deal(db, cid, [lead.contact_email], own_domains=own_domains(db, cid), own_addresses=own_addresses(db, cid))
    if deal is None:
        return None
    lead.deal_id = deal.id
    log_activity(
        db, client_id=cid, deal=deal, kind="inbound", source="inbound", external_id=f"lead:{lead.id}",
        subject=f"Inbound {lead.source} lead: {lead.inquiry_type}", summary=lead.message[:600],
        actor=lead.contact_email, match_rule=rule, occurred_at=lead.received_at,
    )
    return deal


def _team_alert(db: Session, lead: InboundLead, item: InboxItemRecord, owner: UserAccount | None, sent: bool) -> None:
    who = html.escape(lead.contact_name or lead.contact_email or lead.phone or "Someone")
    lines = [
        f"<b>New inbound lead (Tier {lead.tier}):</b> {who}" + (f" at {html.escape(lead.company)}" if lead.company else ""),
        f"Source: {lead.source}. Asked about: {html.escape(lead.service or 'nothing chosen')} ({INQUIRY_LABELS.get(lead.inquiry_type, lead.inquiry_type)}).",
    ]
    if lead.after_hours:
        lines.append("Arrived after hours.")
    if sent:
        lines.append("First reply sent:")
        lines.append(f"<i>{html.escape(lead.first_reply_text[:600])}</i>")
    else:
        lines.append(f"No reply sent yet. Why: {html.escape(lead.handoff_reason or 'needs a person')}")
    lines.append(f"Reply window: {lead.reply_window_minutes} min for a person to reply.")
    if lead.wa_link:
        lines.append(f'<a href="{html.escape(lead.wa_link, quote=True)}">Open WhatsApp chat</a>')
    lines.append(f"Inbox item {item.id}.")
    send_text(db, client_id=lead.client_id, user=owner, kind="inbound_alert", text="\n".join(lines), item_ref=f"lead.{lead.id}")
    lead.owner_alerted_at = _utcnow()


def capture_from_gmail(db: Session, client_id: str, message: Any, *, origin: str = "live", commit: bool = False) -> InboundLead:
    from email.utils import getaddresses

    data = message.as_dict() if hasattr(message, "as_dict") else dict(message)
    pairs = getaddresses([str(data.get("from", ""))])
    name, addr = (pairs[0] if pairs else ("", ""))
    body = str(data.get("text_body") or data.get("snippet") or "")
    svc = guess_service(client_id, f"{data.get('subject', '')} {body}")
    dom = addr.rsplit("@", 1)[-1].lower() if "@" in addr else ""
    company = "" if dom in PERSONAL_MAIL_DOMAINS else dom.split(".")[0].capitalize()
    subject = str(data.get("subject") or "")
    return capture_lead(
        db, client_id, source="gmail", name=name, email=addr, company=company, service=svc,
        inquiry_type=guess_inquiry_type(f"{subject} {body}"), message=f"{subject}\n{body}".strip(),
        origin=origin, external_ref=str(data.get("id") or ""), now=None, commit=commit,
        metadata={
            "reply_subject": subject if subject.lower().startswith("re:") else f"Re: {subject}" if subject else "Thanks for reaching out",
            "thread_id": str(data.get("thread_id") or ""),
            "message_id": str(data.get("message_id") or ""),
        },
    )


def guess_service(client_id: str, text: str) -> str:
    """Pick an approved service only when one of its keywords appears; otherwise leave it for a person."""
    try:
        ent = KnowledgeBase().get_entity(client_id)
    except KeyError:
        return ""
    low = (text or "").lower()
    for sl in ent.service_lines:
        for kw in [*(getattr(sl, "keywords", []) or []), sl.name]:
            if kw and str(kw).lower() in low:
                return sl.id
    return ""


def guess_inquiry_type(text: str) -> str:
    low = (text or "").lower()
    if any(w in low for w in ("price", "pricing", "cost", "quote", "budget", "rate")):
        return "pricing"
    if any(w in low for w in ("partner", "white label", "white-label", "referral", "agency partnership")):
        return "partnership"
    if any(w in low for w in ("call", "meeting", "demo", "chat", "book")):
        return "book_a_call"
    if any(w in low for w in ("broken", "down", "issue", "bug", "support", "help with our")):
        return "support"
    return "other"


# ---------------------------------------------------------------- after capture


def on_item_decided(db: Session, item: InboxItemRecord) -> None:
    """Called after an Inbox decision: keep the lead's reply timing in step."""
    if (item.workflow or "") != "inbound_desk":
        return
    lead = db.scalars(scoped_select(InboundLead, item.client_id, InboundLead.inbox_item_id == item.id)).first()
    if lead is None:
        return
    now = _utcnow()
    human = not (item.reviewed_by or "").startswith(("auto_l3:", "auto_approve:"))
    if item.decision in ("sent", "handed_off"):
        if lead.first_reply_at is None:
            lead.first_reply_at = now
            lead.first_reply_by = "human" if human else "ai"
            lead.first_reply_text = ((item.edited_text or "").strip() or item.draft_text or "")[:4000]
        if human and lead.human_reply_at is None:
            lead.human_reply_at = now
        if lead.status in ("new", "waiting"):
            lead.status = "replied"
    db.flush()


def mark_human_reply(db: Session, client_id: str, lead_id: int, *, when: datetime | None = None, by: str = "operator") -> InboundLead:
    cid = require_client_id(client_id)
    lead = db.scalars(scoped_select(InboundLead, cid, InboundLead.id == lead_id)).first()
    if lead is None:
        raise KeyError(f"Lead {lead_id} not found")
    at = _as_utc(when) or _utcnow()
    if lead.human_reply_at is None:
        lead.human_reply_at = at
    if lead.first_reply_at is None:
        lead.first_reply_at = at
        lead.first_reply_by = "human"
    if lead.status in ("new", "waiting"):
        lead.status = "replied"
    meta = dict(lead.metadata_json or {})
    meta["human_reply_by"] = by
    lead.metadata_json = meta
    db.flush()
    return lead


def reply_to_lead(
    db: Session,
    client_id: str,
    lead_id: int,
    *,
    reply_text: str = "",
    by: str = "operator",
    publish_now: bool = True,
    confirm_override: bool = False,
) -> InboundLead:
    """Approve/send the lead's Inbox reply (or send a teammate-written reply) and record human response."""
    from core.workflow.inbox_service import approve_inbox_item

    cid = require_client_id(client_id)
    lead = db.scalars(scoped_select(InboundLead, cid, InboundLead.id == lead_id)).first()
    if lead is None:
        raise KeyError(f"Lead {lead_id} not found")
    clean_text = _clean_punctuation((reply_text or "").strip())
    item = db.get(InboxItemRecord, lead.inbox_item_id) if lead.inbox_item_id else None
    if item is not None and item.decision == "pending":
        current = (clean_text or item.edited_text or item.draft_text or "").strip()
        if current.startswith("[HUMAN HANDOFF REQUIRED]"):
            raise ValueError("Write a personal reply before sending a human-only lead.")
        item = approve_inbox_item(
            db,
            item.id,
            edited_text=clean_text or None,
            reviewed_by=by or "operator",
            publish_now=publish_now,
            confirm_override=confirm_override,
            commit=False,
        )
        final_text = (item.edited_text or item.draft_text or clean_text)[:4000]
    else:
        if not clean_text and not lead.first_reply_text:
            raise ValueError("Write a reply message before sending.")
        final_text = (clean_text or lead.first_reply_text)[:4000]
    mark_human_reply(db, cid, lead_id, by=by)
    if final_text and not (lead.first_reply_text or "").strip():
        lead.first_reply_text = final_text
    db.flush()
    return lead


def mark_booked(db: Session, client_id: str, lead_id: int, *, when: datetime | None = None) -> InboundLead:
    cid = require_client_id(client_id)
    lead = db.scalars(scoped_select(InboundLead, cid, InboundLead.id == lead_id)).first()
    if lead is None:
        raise KeyError(f"Lead {lead_id} not found")
    lead.status = "booked"
    lead.booked_at = _as_utc(when) or _utcnow()
    db.flush()
    return lead


def record_human_email_reply(db: Session, client_id: str, to_addresses: list[str], when: datetime | None = None) -> int:
    """Gmail ingest saw a teammate email a lead: count it as the human reply."""
    cid = require_client_id(client_id)
    n = 0
    for addr in to_addresses:
        for lead in db.scalars(
            scoped_select(InboundLead, cid, InboundLead.contact_email == addr.lower(), InboundLead.human_reply_at.is_(None))
        ).all():
            mark_human_reply(db, cid, lead.id, when=when, by="gmail")
            n += 1
    return n


def check_reply_windows(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, int]:
    """No human reply in time -> alert the owner (breach). Still none after a second window -> alert the backup."""
    cid = require_client_id(client_id)
    cur = _as_utc(now) or _utcnow()
    counts = {"checked": 0, "owner_alerts": 0, "backup_alerts": 0}
    leads = db.scalars(
        scoped_select(InboundLead, cid, InboundLead.human_reply_at.is_(None), InboundLead.status.in_(("new", "waiting", "replied")))
    ).all()
    for lead in leads:
        counts["checked"] += 1
        received = _as_utc(lead.received_at) or cur
        window = timedelta(minutes=max(1, int(lead.reply_window_minutes or 30)))
        if cur < received + window:
            continue
        owner = get_teammate(db, cid, lead.owner_user_id) if lead.owner_user_id else None
        who = html.escape(lead.contact_name or lead.contact_email or lead.phone or "a lead")
        if lead.breach_owner_alerted_at is None:
            lead.breached = True
            lead.breach_owner_alerted_at = cur
            send_text(
                db, client_id=cid, user=owner, kind="breach",
                text=f"<b>Reply window missed</b> ({lead.reply_window_minutes} min): {who}"
                + (f" at {html.escape(lead.company)}" if lead.company else "")
                + ". Please reply now." + (f'\n<a href="{html.escape(lead.wa_link, quote=True)}">Open WhatsApp chat</a>' if lead.wa_link else ""),
                item_ref=f"lead.{lead.id}.owner",
            )
            counts["owner_alerts"] += 1
        if lead.breach_backup_alerted_at is None and cur >= received + 2 * window:
            backup = get_teammate(db, cid, lead.backup_user_id) if lead.backup_user_id else backup_for(db, cid, owner)
            lead.breach_backup_alerted_at = cur
            meta = dict(lead.metadata_json or {})
            meta["escalated_from_user_id"] = lead.owner_user_id
            meta["escalated_from_name"] = owner.name if owner else ""
            meta["escalated_at"] = cur.isoformat()
            if backup is not None:
                meta["escalated_to_user_id"] = backup.id
                meta["escalated_to_name"] = backup.name
                lead.owner_user_id = backup.id
                if lead.inbox_item_id:
                    item = db.get(InboxItemRecord, lead.inbox_item_id)
                    if item is not None and item.decision == "pending":
                        item.assignee = backup.email
            lead.metadata_json = meta
            send_text(
                db, client_id=cid, user=backup, kind="breach",
                text=f"<b>Backup needed:</b> {who} has waited {int((cur - received).total_seconds() // 60)} min with no reply from "
                + html.escape(owner.name if owner else "the owner") + ". Please take over.",
                item_ref=f"lead.{lead.id}.backup",
            )
            counts["backup_alerts"] += 1
    db.flush()
    return counts


# ---------------------------------------------------------------- views


def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return round(((_as_utc(b) - _as_utc(a)).total_seconds()) / 60.0, 2)


def lead_dict(db: Session, lead: InboundLead, *, now: datetime | None = None, detail: bool = False) -> dict[str, Any]:
    cur = _as_utc(now) or _utcnow()
    owner = db.get(UserAccount, lead.owner_user_id) if lead.owner_user_id else None
    backup = db.get(UserAccount, lead.backup_user_id) if lead.backup_user_id else None
    waiting_min = None
    sla_remaining = None
    if lead.human_reply_at is None and lead.status in ("new", "waiting", "replied"):
        waiting_min = int((cur - (_as_utc(lead.received_at) or cur)).total_seconds() // 60)
        sla_remaining = int(lead.reply_window_minutes or 30) - waiting_min
    if lead.human_reply_at is not None or lead.status in ("booked", "closed"):
        esc_stage = "resolved"
    elif lead.breach_backup_alerted_at is not None:
        esc_stage = "backup_escalated"
    elif lead.breach_owner_alerted_at is not None or lead.breached:
        esc_stage = "owner_alerted"
    elif sla_remaining is not None and sla_remaining <= 10:
        esc_stage = "due_soon"
    else:
        esc_stage = "within_window"
    meta = lead.metadata_json or {}
    out: dict[str, Any] = {
        "id": lead.id,
        "client_id": lead.client_id,
        "source": lead.source,
        "contact_name": lead.contact_name,
        "contact_email": lead.contact_email,
        "phone": lead.phone,
        "company": lead.company,
        "service": lead.service,
        "inquiry_type": lead.inquiry_type,
        "status": lead.status,
        "tier": lead.tier,
        "may_ai_speak": bool((lead.gate_json or {}).get("may_ai_speak")),
        "handoff_reason": lead.handoff_reason,
        "owner_name": owner.name if owner else "",
        "backup_name": backup.name if backup else "",
        "after_hours": lead.after_hours,
        "reply_window_minutes": lead.reply_window_minutes,
        "waiting_minutes": waiting_min,
        "sla_remaining_minutes": sla_remaining,
        "escalation_stage": esc_stage,
        "escalated_from_name": str(meta.get("escalated_from_name") or ""),
        "first_reply_minutes": _minutes(lead.received_at, lead.first_reply_at),
        "first_reply_by": lead.first_reply_by,
        "human_reply_minutes": _minutes(lead.received_at, lead.human_reply_at),
        "breached": lead.breached,
        "breach_owner_alerted_at": _as_utc(lead.breach_owner_alerted_at).isoformat() if lead.breach_owner_alerted_at else None,
        "breach_backup_alerted_at": _as_utc(lead.breach_backup_alerted_at).isoformat() if lead.breach_backup_alerted_at else None,
        "first_reply_at": _as_utc(lead.first_reply_at).isoformat() if lead.first_reply_at else None,
        "human_reply_at": _as_utc(lead.human_reply_at).isoformat() if lead.human_reply_at else None,
        "booked_at": _as_utc(lead.booked_at).isoformat() if lead.booked_at else None,
        "wa_link": lead.wa_link,
        "inbox_item_id": lead.inbox_item_id,
        "deal_id": lead.deal_id,
        "origin": lead.origin,
        "received_at": _as_utc(lead.received_at).isoformat() if lead.received_at else None,
    }
    if detail:
        item = db.get(InboxItemRecord, lead.inbox_item_id) if lead.inbox_item_id else None
        out.update({
            "message": lead.message,
            "gate": lead.gate_json or {},
            "first_reply_text": lead.first_reply_text,
            "draft_text": ((item.edited_text or "").strip() or item.draft_text) if item else "",
            "inbox_status": item.decision if item else "",
            "automation_level": item.automation_level if item else "",
            "violations": (item.violations_json or []) if item else [],
            "held_because": (((item.publish_result_json or {}).get("routing") or {}).get("held_because") or []) if item else [],
        })
    return out


def lead_board(db: Session, client_id: str, *, now: datetime | None = None, limit: int = 200) -> dict[str, Any]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(InboundLead, cid).order_by(desc(InboundLead.received_at), desc(InboundLead.id)).limit(limit)).all()
    columns = {key: [] for key, _ in BOARD_COLUMNS}
    for r in rows:
        columns.setdefault(r.status if r.status in columns else "new", []).append(lead_dict(db, r, now=now, detail=True))
    return {
        "entity_id": cid,
        "columns": [{"key": k, "label": label, "items": columns.get(k, [])} for k, label in BOARD_COLUMNS],
        "total": len(rows),
    }


def inbound_metrics(db: Session, client_id: str, *, days: int = 30, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = _as_utc(now) or _utcnow()
    since = cur - timedelta(days=days)
    rows = [r for r in db.scalars(scoped_select(InboundLead, cid)).all() if (_as_utc(r.received_at) or cur) >= since]
    first = [m for m in (_minutes(r.received_at, r.first_reply_at) for r in rows) if m is not None]
    human = [m for m in (_minutes(r.received_at, r.human_reply_at) for r in rows) if m is not None]
    total = len(rows)
    breaches = sum(1 for r in rows if r.breached)
    escalations = sum(1 for r in rows if r.breach_backup_alerted_at is not None)
    return {
        "entity_id": cid,
        "days": days,
        "leads": total,
        "median_first_reply_minutes": round(median(first), 2) if first else None,
        "median_human_reply_minutes": round(median(human), 2) if human else None,
        "after_hours_share": round(sum(1 for r in rows if r.after_hours) / total, 4) if total else None,
        "booked_rate": round(sum(1 for r in rows if r.status == "booked" or r.booked_at) / total, 4) if total else None,
        "breaches": breaches,
        "sla_breaches": breaches,
        "escalations": escalations,
        "escalation_count": escalations,
        "tier1_leads": sum(1 for r in rows if r.tier == 1),
        "ai_replied_count": sum(1 for r in rows if r.first_reply_by == "ai"),
        "under_60s_count": sum(1 for m in first if m <= 1.0),
        "waiting_now": sum(1 for r in rows if r.human_reply_at is None and r.status in ("new", "waiting")),
    }


def embed_snippet(db: Session, client_id: str, api_base: str) -> str:
    """Copy-paste HTML+JS form for the client's website. Posts as text/plain so no CORS preflight is needed."""
    key = ensure_form_key(db, client_id)
    opts = form_options(db, client_id)
    base = api_base.rstrip("/")
    svc = "".join(f'<option value="{html.escape(s["value"])}">{html.escape(s["label"])}</option>' for s in opts["services"])
    inq = "".join(f'<option value="{html.escape(s["value"])}">{html.escape(s["label"])}</option>' for s in opts["inquiry_types"])
    return f"""<form id="gtm-lead-form">
  <label>Name <input name="name" required maxlength="160"></label>
  <label>Work email <input name="email" type="email" required maxlength="256"></label>
  <label>Company <input name="company" required maxlength="256"></label>
  <label>Phone (optional) <input name="phone" maxlength="48"></label>
  <label>Service <select name="service" required>{svc}</select></label>
  <label>What is this about? <select name="inquiry_type" required>{inq}</select></label>
  <label>Message <textarea name="message" required maxlength="4000"></textarea></label>
  <div style="position:absolute;left:-9999px" aria-hidden="true"><input name="website_url" tabindex="-1" autocomplete="off"></div>
  <button type="submit">Send</button>
  <p id="gtm-lead-status" role="status"></p>
</form>
<script>
(function () {{
  var f = document.getElementById("gtm-lead-form");
  f.addEventListener("submit", function (e) {{
    e.preventDefault();
    var data = {{}};
    new FormData(f).forEach(function (v, k) {{ data[k] = v; }});
    var s = document.getElementById("gtm-lead-status");
    s.textContent = "Sending...";
    fetch("{base}/api/public/lead/{key}", {{
      method: "POST",
      headers: {{ "Content-Type": "text/plain;charset=UTF-8" }},
      body: JSON.stringify(data)
    }}).then(function (r) {{ return r.json().then(function (j) {{ return [r.ok, j]; }}); }})
      .then(function (res) {{ s.textContent = res[0] ? res[1].message : (res[1].detail || "Please check the form."); if (res[0]) f.reset(); }})
      .catch(function () {{ s.textContent = "Could not send. Please email us instead."; }});
  }});
}})();
</script>"""
