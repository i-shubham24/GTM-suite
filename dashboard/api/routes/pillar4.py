"""Pillar 4 (AssignXperts Outbound & GeM Portal) API routes."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import smtplib
import xml.etree.ElementTree as ET
from email.message import EmailMessage
from urllib.parse import quote_plus, urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.browser import InternalBrowserCrawler
from core.config import get_settings
from core.db.connection import get_db
from core.connectors.factory import resolve_connector
from core.db.models import CRMDeal, InboxItemRecord, OutboundLead, SuppressionEntry
from core.jobs.runner import UnifiedJobRunner
from core.models.scope import scoped_select
from core.workflow.inbox_service import approve_inbox_item
from dashboard.api.auth import require_auth
from pillar4_outbound.gem_monitor import GeMMonitor
from pillar4_outbound.interfaces import ProspectProfile
from pillar4_outbound.scraper_enricher import OutboundEnricher
from pillar4_outbound.sequence_studio import OutboundSequenceStudio

router = APIRouter(prefix="/api/pillar4", tags=["pillar4"])


class EnrichRequest(BaseModel):
    entity_id: str = "assignxperts"
    prospects: list[dict]
    fetch_live_sites: bool = False


class CsvEnrichRequest(BaseModel):
    entity_id: str = "assignxperts"
    track: str = "cold_email"
    csv_text: str
    fetch_live_sites: bool = False


class LeadPatchRequest(BaseModel):
    status: str | None = None
    promote_to_crm: bool = False
    notes: str | None = None


class SequenceRequest(BaseModel):
    prospect: ProspectProfile
    queue_for_approval: bool = True


class GeMEvalRequest(BaseModel):
    entity_id: str = "assignxperts"
    tenders: list[dict[str, str]] = Field(default_factory=list)


class DomainDiscoverRequest(BaseModel):
    url: str = Field(min_length=4)
    entity_id: str = "assignxperts"
    track: str = "cold_email"
    region: str = "US"
    notes: str = ""
    prefer_chromium: bool = True


class OutboundSendRequest(BaseModel):
    entity_id: str = "assignxperts"
    approval_id: int | None = None
    recipient_email: str = Field(min_length=3)
    subject: str = Field(min_length=2)
    body_text: str = Field(min_length=5)


class GeMDiscoverRequest(BaseModel):
    entity_id: str = "assignxperts"
    query: str = "software web portal amc digital transformation"
    limit: int = Field(default=3, ge=1, le=6)


@router.get("/leads")
def list_outbound_leads(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(OutboundLead).order_by(OutboundLead.created_at.desc()).limit(50)
    if entity_id:
        stmt = stmt.where(OutboundLead.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "entity_id": r.entity_id,
            "track": r.track,
            "company_name": r.company_name,
            "contact_email": r.contact_email,
            "region": r.region,
            "icp_score": r.icp_score,
            "audit_summary": r.audit_summary,
            "status": r.status,
        }
        for r in rows
    ]


@router.post("/enrich")
def enrich_prospects(
    payload: EnrichRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    qualified = OutboundEnricher(db).enrich_and_score(
        payload.prospects,
        entity_id=payload.entity_id,
        fetch_live_sites=payload.fetch_live_sites,
    )
    return {"qualified_count": len(qualified), "prospects": [p.model_dump() for p in qualified]}


@router.post("/sequences/generate")
def generate_outbound_pack(
    payload: SequenceRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    studio = OutboundSequenceStudio(db)
    seq, brief = studio.build_sequence_and_brief(payload.prospect, queue_for_approval=payload.queue_for_approval)
    return {"sequence": seq.model_dump(), "call_brief": brief.model_dump()}


@router.post("/gem/evaluate")
def evaluate_gem_tenders(
    payload: GeMEvalRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    alerts = GeMMonitor(db).evaluate_tenders(payload.tenders, entity_id=payload.entity_id)
    return [a.model_dump() for a in alerts]


@router.post("/enrich-csv")
def enrich_prospects_csv(
    payload: CsvEnrichRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    raw = (payload.csv_text or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="csv_text cannot be empty")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    prospects: list[dict] = []
    if "," in lines[0] and any(h in lines[0].lower() for h in ("company", "email", "website", "domain")):
        reader = csv.DictReader(io.StringIO(raw))
        for row in reader:
            cleaned = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k}
            if cleaned.get("company_name") or cleaned.get("company") or cleaned.get("domain") or cleaned.get("website"):
                prospects.append(
                    {
                        "company_name": cleaned.get("company_name") or cleaned.get("company") or cleaned.get("domain", "Prospect"),
                        "website": cleaned.get("website") or cleaned.get("domain") or "",
                        "contact_name": cleaned.get("contact_name") or cleaned.get("name") or "",
                        "contact_role": cleaned.get("contact_role") or cleaned.get("role") or "Operations Lead",
                        "contact_email": cleaned.get("contact_email") or cleaned.get("email") or "",
                        "region": cleaned.get("region") or "US",
                        "track": payload.track,
                        "notes": cleaned.get("notes") or cleaned.get("signals") or "Batch CSV ICP audit",
                    }
                )
    else:
        for ln in lines:
            parts = [p.strip() for p in ln.split(",")]
            prospects.append(
                {
                    "company_name": parts[0],
                    "website": parts[1] if len(parts) > 1 else "",
                    "contact_email": parts[2] if len(parts) > 2 else "",
                    "region": parts[3] if len(parts) > 3 else "US",
                    "track": payload.track,
                    "notes": parts[4] if len(parts) > 4 else "Direct domain/CSV import for AssignX audit",
                }
            )
    qualified = OutboundEnricher(db).enrich_and_score(
        prospects,
        entity_id=payload.entity_id,
        fetch_live_sites=payload.fetch_live_sites,
    )
    return {"imported_rows": len(prospects), "qualified_count": len(qualified), "prospects": [p.model_dump() for p in qualified]}


@router.patch("/leads/{lead_id}")
def patch_outbound_lead(
    lead_id: int,
    payload: LeadPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    lead = db.get(OutboundLead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Outbound lead not found")
    if payload.status:
        lead.status = payload.status.strip()
    if payload.notes:
        lead.audit_summary = f"{lead.audit_summary} | Note: {payload.notes.strip()}"
    crm_deal_id: int | None = None
    if payload.promote_to_crm or payload.status == "booked":
        deal = CRMDeal(
            entity_id=lead.entity_id,
            source_pillar="Pillar 4",
            source_detail=f"{lead.track}:{lead.company_name}",
            company_name=lead.company_name,
            contact_name=lead.contact_name or lead.company_name,
            contact_email=lead.contact_email,
            region=lead.region or "US",
            revenue_model="Product License" if lead.entity_id == "assignxperts" else "MRR / AMC",
            stage="Call Booked",
            pre_call_brief=lead.audit_summary,
        )
        db.add(deal)
        db.flush()
        crm_deal_id = deal.id
    db.commit()
    db.refresh(lead)
    return {
        "id": lead.id,
        "status": lead.status,
        "audit_summary": lead.audit_summary,
        "crm_deal_id": crm_deal_id,
    }


@router.get("/gem/tenders")
def list_gem_tenders(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    lead_stmt = select(OutboundLead).where(OutboundLead.track == "gem_portal").order_by(OutboundLead.created_at.desc()).limit(30)
    app_stmt = select(InboxItemRecord).where(InboxItemRecord.platform == "gem_portal").order_by(InboxItemRecord.created_at.desc()).limit(30)
    if entity_id:
        lead_stmt = lead_stmt.where(OutboundLead.entity_id == entity_id)
        app_stmt = app_stmt.where(InboxItemRecord.client_id == entity_id)
    leads = db.scalars(lead_stmt).all()
    approvals = db.scalars(app_stmt).all()
    by_title = {a.channel_label: a for a in approvals}
    return [
        {
            "id": l.id,
            "department": l.company_name,
            "fit_score": l.icp_score,
            "audit_summary": l.audit_summary,
            "status": l.status,
            "checklist_text": by_title.get(f"GeM Tender · {l.company_name}").draft_text
            if by_title.get(f"GeM Tender · {l.company_name}")
            else "",
            "created_at": l.created_at.isoformat(),
        }
        for l in leads
    ]


@router.post("/discover-domain")
def discover_domain_prospect(
    payload: DomainDiscoverRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Crawl a company domain (Chromium/HTTP), extract public emails & tech stack, and score ICP fit."""
    raw_url = payload.url.strip()
    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"
    try:
        crawled = InternalBrowserCrawler().fetch_public_page(raw_url, prefer_chromium=payload.prefer_chromium)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Domain crawl failed: {exc}") from exc

    emails = [
        em
        for em in dict.fromkeys(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", crawled.text))
        if not em.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp"))
    ]
    parsed_host = urlparse(crawled.url).netloc.removeprefix("www.")
    company_guess = (crawled.title.split("|")[0].split("-")[0].strip() or parsed_host)[:120]
    stack_note = ", ".join(crawled.detected_stack) if crawled.detected_stack else "Custom HTML/JS"
    enriched = OutboundEnricher(db).enrich_and_score(
        [
            {
                "company_name": company_guess,
                "website": crawled.url,
                "contact_name": "",
                "contact_role": "Operations / Growth",
                "contact_email": emails[0] if emails else "",
                "region": payload.region,
                "track": payload.track,
                "notes": f"{payload.notes} | Stack: {stack_note} | Snippet: {crawled.text[:450]}".strip(" |"),
            }
        ],
        entity_id=payload.entity_id,
        fetch_live_sites=False,
    )
    return {
        "url": crawled.url,
        "engine": crawled.engine,
        "load_ms": crawled.load_ms,
        "detected_stack": crawled.detected_stack,
        "discovered_emails": emails[:5],
        "qualified_count": len(enriched),
        "prospect": enriched[0].model_dump() if enriched else None,
    }


@router.post("/sequences/send")
def send_outbound_sequence_email(
    payload: OutboundSendRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Dispatch an approved outbound email via Instantly / SMTP / Webhook after suppression check."""
    suppressed = db.scalars(
        scoped_select(
            SuppressionEntry,
            payload.entity_id,
            SuppressionEntry.email == payload.recipient_email.strip().lower(),
        )
    ).first()
    if suppressed is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Recipient {payload.recipient_email} is on the suppression list ({suppressed.reason}).",
        )

    settings = get_settings()
    channel_used = "mailto_handoff"
    detail = "Instantly/SMTP/Webhook not configured; saved as safe handoff."

    instantly_conn = resolve_connector(db, payload.entity_id, "instantly")
    if payload.approval_id is not None:
        inbox_item = db.get(InboxItemRecord, payload.approval_id)
        if inbox_item is not None and instantly_conn.is_live_configured():
            updated = approve_inbox_item(db, inbox_item.id, edited_text=payload.body_text, publish_now=True, reviewed_by="outbound_send")
            channel_used = "instantly"
            detail = str((updated.publish_result_json or {}).get("detail") or "Queued via Instantly connector.")
            mailto_url = f"mailto:{quote_plus(payload.recipient_email)}?subject={quote_plus(payload.subject)}&body={quote_plus(payload.body_text[:1200])}"
            return {"sent_live": updated.send_mode == "api", "channel": channel_used, "detail": detail, "mailto_url": mailto_url}

    if settings.smtp_host and settings.smtp_user and settings.smtp_password:
        msg = EmailMessage()
        msg["Subject"] = payload.subject
        msg["From"] = settings.smtp_from_email or settings.smtp_user
        msg["To"] = payload.recipient_email
        msg.set_content(payload.body_text)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        channel_used = "smtp"
        detail = f"Sent email to {payload.recipient_email} via {settings.smtp_host}."
    elif settings.outbound_webhook_url:
        resp = httpx.post(
            settings.outbound_webhook_url,
            json={
                "to": payload.recipient_email,
                "subject": payload.subject,
                "body": payload.body_text,
                "approval_id": payload.approval_id,
            },
            timeout=12.0,
        )
        resp.raise_for_status()
        channel_used = "webhook"
        detail = f"Dispatched sequence to outbound webhook ({resp.status_code})."

    if payload.approval_id is not None:
        item = db.get(InboxItemRecord, payload.approval_id)
        if item is not None:
            if channel_used in ("smtp", "webhook"):
                item.decision = "sent"
                item.send_mode = "api"
            else:
                item.decision = "handed_off"
                item.send_mode = "manual"
            db.commit()

    mailto_url = f"mailto:{quote_plus(payload.recipient_email)}?subject={quote_plus(payload.subject)}&body={quote_plus(payload.body_text[:1200])}"
    return {"sent_live": channel_used in ("smtp", "webhook"), "channel": channel_used, "detail": detail, "mailto_url": mailto_url}


@router.post("/gem/discover")
def discover_live_gem_tenders(
    payload: GeMDiscoverRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Run unified tenders_find_read workflow (official GeM / Apify connector or practice fixtures)."""
    run = UnifiedJobRunner(db, payload.entity_id).run_workflow(
        "tenders_find_read",
        trigger="button",
        limit=payload.limit,
        query=payload.query,
    )
    return {
        "run_id": run.id,
        "status": run.status,
        "pulled": int((run.counts_json or {}).get("found", 0)),
        "qualified": int((run.counts_json or {}).get("qualified", 0)),
        "warnings": list(run.warnings_json or []),
        "summary": run.summary,
    }
