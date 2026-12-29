"""Cal.com BOOKING_CREATED webhook handler with Gemini pre-call site audit & CRM sync."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.crm.notifier import send_operator_alert
from core.crm.service import create_deal, normalize_region
from core.crm.sync import sync_deal_to_external_crm
from core.db.models import CRMDeal
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import SiteAuditBrief
from core.skills import load_skill

_EVENT_ROUTING = {
    "humble-tech-amc-discovery": ("humble_solutions", "MRR / AMC"),
    "humble-seo-growth-audit": ("humble_solutions", "MRR / AMC"),
    "assignx-product-demo": ("assignxperts", "Product License"),
}


def verify_calcom_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify HMAC-SHA256 Cal.com webhook signature when `CALCOM_WEBHOOK_SECRET` is configured."""
    secret = get_settings().calcom_webhook_secret
    if not secret:
        return True
    if not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    cleaned = signature_header.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, cleaned)


def _infer_domain(email: str, responses: dict[str, Any]) -> str:
    for key in ("website", "company_website", "domain", "url"):
        val = responses.get(key)
        if isinstance(val, dict):
            val = val.get("value", "")
        if isinstance(val, str) and val.strip():
            return val.strip()
    if "@" in email:
        domain = email.split("@", 1)[1].lower().strip()
        if domain not in {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com"}:
            return domain
    return ""


def _extract_meta_value(container: dict[str, Any], key: str) -> str:
    val = container.get(key, "")
    if isinstance(val, dict):
        return str(val.get("value", "")).strip()
    return str(val or "").strip()


def process_calcom_booking(
    db: Session,
    payload: dict[str, Any],
    *,
    force_llm_mode: str | None = None,
) -> dict[str, Any]:
    """Handle Cal.com webhooks -> CRM Deal -> Gemini 5-bullet brief -> Notification."""
    trigger_event = str(payload.get("triggerEvent", "BOOKING_CREATED")).upper()
    if trigger_event == "PING":
        return {"ignored": True, "reason": "Cal.com PING acknowledged", "deal": None, "brief": None, "crm_sync": {}, "alert": {}}

    data = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
    uid = str(data.get("uid") or data.get("bookingId") or "")

    if "CANCEL" in trigger_event:
        existing_cancel = db.scalar(select(CRMDeal).where(CRMDeal.cal_booking_uid == uid)) if uid else None
        if existing_cancel is not None:
            existing_cancel.stage = "Lost"
            existing_cancel.notes = f"{existing_cancel.notes}\nCal.com booking cancelled.".strip()
            db.commit()
            db.refresh(existing_cancel)
        return {"ignored": False, "cancelled": True, "deal": existing_cancel, "brief": None, "crm_sync": {}, "alert": {}}

    event_slug = str(data.get("type") or data.get("eventTypeSlug") or data.get("eventTitle") or "").lower()
    attendees = data.get("attendees") or [{}]
    first_attendee = attendees[0] if isinstance(attendees, list) and attendees else {}
    contact_name = str(first_attendee.get("name", "") or data.get("name", "")).strip() or "Prospect"
    contact_email = str(first_attendee.get("email", "") or data.get("email", "")).strip()

    responses = data.get("responses") if isinstance(data.get("responses"), dict) else {}
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    merged_meta = {**responses, **metadata}

    utm_source = _extract_meta_value(merged_meta, "utm_source")
    utm_pillar = _extract_meta_value(merged_meta, "utm_pillar")
    partner_code = _extract_meta_value(merged_meta, "partner")
    region = normalize_region(_extract_meta_value(merged_meta, "region") or str(first_attendee.get("timeZone", "")))
    company_name = _extract_meta_value(merged_meta, "company") or _infer_domain(contact_email, responses) or contact_name
    domain = _infer_domain(contact_email, responses)

    entity_id = "humble_solutions"
    revenue_model = "MRR / AMC"
    for slug, (ent, rev) in _EVENT_ROUTING.items():
        if slug in event_slug or ("assignx" in event_slug and ent == "assignxperts"):
            entity_id, revenue_model = ent, rev
            break
    if "assignx" in event_slug:
        entity_id, revenue_model = "assignxperts", "Product License"

    if partner_code:
        source_pillar = "Offline"
        source_detail = f"Partner: {partner_code.upper()}"
    elif utm_pillar:
        source_pillar = utm_pillar
        source_detail = utm_source or "Cal.com Booking"
    elif entity_id == "assignxperts":
        source_pillar = "Pillar 4"
        source_detail = utm_source or "AssignX Demo Booking"
    else:
        source_pillar = "Pillar 3" if utm_source in ("reddit", "discord", "quora", "linkedin") else "Pillar 2"
        source_detail = utm_source or event_slug or "Conversion Hub"

    # Run Gemini 5-bullet pre-call site audit
    kb = KnowledgeBase()
    entity_ctx = kb.build_prompt_context(entity_id, include_case_studies=False)
    auditor_skill = load_skill("assignx_site_auditor")
    router = LLMRouter(db=db, force_mode=force_llm_mode)
    audit_result = router.run(
        tier="triage_fast",
        task_name="site_audit_pre_call",
        pillar="conversion_hub",
        entity_id=entity_id,
        system_prompt=auditor_skill or "Generate a concise 5-bullet pre-call intelligence brief.",
        user_prompt=(
            f"{entity_ctx}\n\n"
            f"BOOKING_EVENT: {event_slug}\n"
            f"COMPANY: {company_name}\n"
            f"CONTACT: {contact_name} ({contact_email})\n"
            f"DOMAIN: {domain}\n"
            f"SOURCE_PILLAR: {source_pillar} ({source_detail})\n"
            f"NOTES: {_extract_meta_value(merged_meta, 'notes')}"
        ),
        schema=SiteAuditBrief,
    ).parsed

    brief_text = "\n".join(f"- {b}" for b in audit_result.bullets[:5])

    existing_deal = (
        db.scalar(select(CRMDeal).where(CRMDeal.cal_booking_uid == uid))
        if uid
        else None
    )
    if existing_deal is not None:
        existing_deal.stage = "Call Booked"
        existing_deal.company_name = company_name
        existing_deal.contact_name = contact_name
        existing_deal.contact_email = contact_email
        existing_deal.domain = domain
        existing_deal.region = region
        existing_deal.pre_call_brief = brief_text
        existing_deal.notes = f"Cal.com trigger={trigger_event}; recommended_offer={audit_result.recommended_offer}"
        db.commit()
        db.refresh(existing_deal)
        deal = existing_deal
    else:
        deal = create_deal(
            db,
            entity_id=entity_id,
            source_pillar=source_pillar,
            source_detail=source_detail,
            region=region,
            revenue_model=revenue_model,
            partner_code=partner_code or None,
            stage="Call Booked",
            company_name=company_name,
            contact_name=contact_name,
            contact_email=contact_email,
            domain=domain,
            pre_call_brief=brief_text,
            cal_booking_uid=uid,
            notes=f"Cal.com trigger={trigger_event}; recommended_offer={audit_result.recommended_offer}",
        )

    sync_res = sync_deal_to_external_crm(deal)
    alert_res = send_operator_alert(
        title=f"Call Booked: {deal.company_name} ({deal.company_entity})",
        body=f"Source: {deal.source_pillar} / {deal.source_detail}\n{brief_text}",
        metadata={"deal_id": deal.id, "partner_id": deal.partner_id},
    )
    return {"deal": deal, "brief": audit_result.model_dump(), "crm_sync": sync_res, "alert": alert_res}
