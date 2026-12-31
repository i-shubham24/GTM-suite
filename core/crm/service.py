"""Centralized CRM Deal management across Humble Solutions, AssignXperts, and Partners."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, FindRecord, OpportunityRecord, PartnerAccount

VALID_STAGES = ("Lead", "Replied", "Call Booked", "Proposal", "Won", "Lost")
VALID_REGIONS = ("US", "CA", "EU", "AU", "UK", "IN")

ENTITY_NAME_MAP = {
    "humble_solutions": "Humble Solutions",
    "assignxperts": "AssignXperts (AssignX)",
}

REGION_NORMALIZER = {
    "america": "US",
    "us": "US",
    "usa": "US",
    "canada": "CA",
    "ca": "CA",
    "europe": "EU",
    "eu": "EU",
    "australia": "AU",
    "au": "AU",
    "uk": "UK",
    "united kingdom": "UK",
    "india": "IN",
    "in": "IN",
}


def normalize_region(raw: str | None) -> str:
    if not raw:
        return "US"
    cleaned = raw.strip().lower()
    if cleaned in REGION_NORMALIZER:
        return REGION_NORMALIZER[cleaned]
    if "london" in cleaned or "uk" in cleaned or "britain" in cleaned:
        return "UK"
    if cleaned.startswith("europe/") or "berlin" in cleaned or "paris" in cleaned or "amsterdam" in cleaned:
        return "EU"
    if cleaned.startswith("australia/") or "sydney" in cleaned or "melbourne" in cleaned:
        return "AU"
    if "toronto" in cleaned or "vancouver" in cleaned or "montreal" in cleaned or "canada" in cleaned:
        return "CA"
    if "kolkata" in cleaned or "calcutta" in cleaned or "mumbai" in cleaned or "india" in cleaned:
        return "IN"
    return "US"


def to_partner_milestone(deal: CRMDeal) -> str:
    """Map internal CRM deal stages to client-safe Partner Portal milestones."""
    if deal.stage in ("Lead", "Replied", "Call Booked"):
        return "Intro Scheduled"
    if deal.stage == "Proposal":
        return "Proposal Sent"
    if deal.stage == "Won":
        return "Active AMC" if "AMC" in deal.revenue_model or deal.mrr > 0 else "In Build"
    if deal.stage == "Lost":
        return "Closed"
    return "Intro Scheduled"


def list_deals(
    db: Session,
    *,
    entity_id: str | None = None,
    source_pillar: str | None = None,
    stage: str | None = None,
    partner_id: int | None = None,
    limit: int = 100,
) -> list[CRMDeal]:
    stmt = select(CRMDeal).order_by(CRMDeal.updated_at.desc(), CRMDeal.id.desc())
    if entity_id and entity_id != "all":
        stmt = stmt.where(CRMDeal.entity_id == entity_id)
    if source_pillar and source_pillar != "all":
        stmt = stmt.where(CRMDeal.source_pillar == source_pillar)
    if stage and stage != "all":
        stmt = stmt.where(CRMDeal.stage == stage)
    if partner_id is not None:
        stmt = stmt.where(CRMDeal.partner_id == partner_id)
    return list(db.scalars(stmt.limit(limit)).all())


def create_deal(
    db: Session,
    *,
    entity_id: str = "humble_solutions",
    source_pillar: str = "Pillar 3",
    source_detail: str = "",
    region: str = "US",
    revenue_model: str = "MRR / AMC",
    deal_value: float = 0.0,
    mrr: float = 0.0,
    partner_code: str | None = None,
    partner_id: int | None = None,
    stage: str = "Lead",
    company_name: str = "",
    contact_name: str = "",
    contact_email: str = "",
    domain: str = "",
    notes: str = "",
    pre_call_brief: str = "",
    cal_booking_uid: str = "",
) -> CRMDeal:
    resolved_partner: PartnerAccount | None = None
    if partner_id is not None:
        resolved_partner = db.get(PartnerAccount, partner_id)
    elif partner_code:
        resolved_partner = db.scalar(
            select(PartnerAccount).where(PartnerAccount.partner_code == partner_code.strip().upper())
        )

    commission_rate = resolved_partner.commission_rate if resolved_partner else 0.0
    if resolved_partner and not source_detail:
        source_detail = f"Partner: {resolved_partner.agency_name}"

    deal = CRMDeal(
        entity_id=entity_id,
        company_entity=ENTITY_NAME_MAP.get(entity_id, "Humble Solutions"),
        source_pillar=source_pillar,
        source_detail=source_detail,
        region=normalize_region(region),
        revenue_model=revenue_model,
        deal_value=deal_value,
        mrr=mrr,
        partner_id=resolved_partner.id if resolved_partner else None,
        commission_rate=commission_rate,
        stage=stage if stage in VALID_STAGES else "Lead",
        company_name=company_name,
        contact_name=contact_name,
        contact_email=contact_email,
        domain=domain,
        notes=notes,
        pre_call_brief=pre_call_brief,
        cal_booking_uid=cal_booking_uid,
    )
    db.add(deal)
    db.commit()
    db.refresh(deal)
    return deal


def update_deal_stage(
    db: Session,
    deal_id: int,
    *,
    stage: str | None = None,
    deal_value: float | None = None,
    mrr: float | None = None,
    notes: str | None = None,
) -> CRMDeal:
    deal = db.get(CRMDeal, deal_id)
    if deal is None:
        raise KeyError(f"CRM deal {deal_id} not found")
    became_won = False
    if stage is not None:
        if stage not in VALID_STAGES:
            raise ValueError(f"Invalid CRM stage '{stage}'. Must be one of {VALID_STAGES}.")
        if stage != deal.stage:
            deal.stage_changed_at = datetime.now(timezone.utc)
            became_won = stage == "Won"
            if became_won and deal.won_at is None:
                deal.won_at = deal.stage_changed_at
        deal.stage = stage
    if deal_value is not None:
        deal.deal_value = deal_value
    if mrr is not None:
        deal.mrr = mrr
    if notes is not None:
        deal.notes = notes
    db.commit()
    db.refresh(deal)
    if became_won:
        # Sprint 9: partner commission rows + case-study draft (both idempotent; never block the stage move).
        try:
            from core.money.hooks import on_deal_won

            on_deal_won(db, deal)
        except Exception:  # noqa: BLE001
            db.rollback()
        db.refresh(deal)
    return deal


def convert_opportunity_to_deal(db: Session, opportunity_id: int) -> CRMDeal:
    """Promote a qualified Pillar 3 Q/A opportunity directly into a Central CRM Lead."""
    opp = db.get(OpportunityRecord, opportunity_id)
    if opp is None:
        raise KeyError(f"Opportunity {opportunity_id} not found")
    find = db.get(FindRecord, opp.find_id)
    raw = (find.raw_json or {}) if find else {}
    author = str(raw.get("author") or raw.get("company_name") or "Community lead")
    rev_model = "One-Time" if opp.matched_service == "web_portfolio" else "MRR / AMC"
    return create_deal(
        db,
        entity_id=opp.client_id,
        source_pillar="Pillar 3",
        source_detail=f"{find.platform if find else opp.pillar}: {(find.title if find else '')[:80]}",
        region=opp.region,
        revenue_model=rev_model,
        stage="Lead",
        company_name=author,
        contact_name=author,
        notes=f"Converted from Opportunity #{opp.id} ({find.url if find else ''})\n{'; '.join(opp.reasons_json or [])}",
    )
