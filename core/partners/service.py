"""Partner onboarding, PBKDF2 authentication, lead attribution, and 20% commission ledger."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.crm.notifier import send_operator_alert
from core.crm.service import create_deal, to_partner_milestone
from core.db.models import CRMDeal, PartnerAccount, PartnerCommission

VALID_COMMISSION_STATUSES = ("Pending", "Ready for Payout", "Paid")


def hash_partner_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_partner_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(actual, expected)


def create_partner_account(
    db: Session,
    *,
    agency_name: str,
    contact_name: str,
    contact_email: str,
    password: str,
    partner_code: str | None = None,
    commission_rate: float = 0.20,
) -> PartnerAccount:
    code = (partner_code or agency_name[:8]).upper()
    cleaned_code = "".join(ch for ch in code if ch.isalnum()) or f"PARTNER{secrets.token_hex(2).upper()}"
    partner = PartnerAccount(
        partner_code=cleaned_code,
        agency_name=agency_name.strip(),
        contact_name=contact_name.strip(),
        contact_email=contact_email.strip().lower(),
        password_hash=hash_partner_password(password),
        commission_rate=commission_rate,
        active=True,
    )
    db.add(partner)
    db.commit()
    db.refresh(partner)
    return partner


def build_partner_tracking_link(partner_code: str) -> str:
    hub = get_settings().conversion_hub_url.rstrip("/")
    return f"{hub}/?partner={partner_code}"


def submit_partner_lead(
    db: Session,
    *,
    partner: PartnerAccount,
    company_name: str,
    contact_name: str,
    contact_email: str,
    service_interest: str,
    region: str = "US",
) -> CRMDeal:
    """Create a 20%-attributed CRM deal from the 4-field Partner Portal form."""
    rev_model = "One-Time" if "build" in service_interest.lower() or "website" in service_interest.lower() else "MRR / AMC"
    return create_deal(
        db,
        entity_id="humble_solutions",
        source_pillar="Offline",
        source_detail=f"Partner: {partner.agency_name}",
        region=region,
        revenue_model=rev_model,
        partner_id=partner.id,
        stage="Lead",
        company_name=company_name.strip(),
        contact_name=contact_name.strip(),
        contact_email=contact_email.strip(),
        notes=f"Partner portal submission | Service interest: {service_interest.strip()}",
    )


def record_partner_commission(
    db: Session,
    *,
    partner_id: int,
    deal_id: int | None,
    invoice_type: str,
    invoice_amount: float,
    status: str = "Pending",
    notes: str = "",
) -> PartnerCommission:
    partner = db.get(PartnerAccount, partner_id)
    if partner is None:
        raise KeyError(f"Partner {partner_id} not found")
    if status not in VALID_COMMISSION_STATUSES:
        raise ValueError(f"Invalid status '{status}'")

    rate = partner.commission_rate
    commission_amount = round(invoice_amount * rate, 2)
    now = datetime.now(timezone.utc)
    entry = PartnerCommission(
        partner_id=partner_id,
        deal_id=deal_id,
        invoice_type=invoice_type,
        invoice_amount=invoice_amount,
        commission_rate=rate,
        commission_amount=commission_amount,
        status=status,
        notes=notes,
        cleared_at=now if status in ("Ready for Payout", "Paid") else None,
        paid_at=now if status == "Paid" else None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    if status == "Ready for Payout":
        send_operator_alert(
            title=f"Partner Commission Ready: {partner.agency_name}",
            body=f"{invoice_type} invoice ${invoice_amount:.2f} cleared -> 20% payout ${commission_amount:.2f}",
        )
    return entry


def update_commission_status(db: Session, commission_id: int, status: str) -> PartnerCommission:
    if status not in VALID_COMMISSION_STATUSES:
        raise ValueError(f"Invalid status '{status}'")
    entry = db.get(PartnerCommission, commission_id)
    if entry is None:
        raise KeyError(f"Commission {commission_id} not found")
    now = datetime.now(timezone.utc)
    entry.status = status
    if status in ("Ready for Payout", "Paid") and entry.cleared_at is None:
        entry.cleared_at = now
    if status == "Paid" and entry.paid_at is None:
        entry.paid_at = now
    db.commit()
    db.refresh(entry)
    if status == "Ready for Payout":
        partner = db.get(PartnerAccount, entry.partner_id)
        if partner is not None:
            send_operator_alert(
                title=f"Commission Ready for Payout: {partner.agency_name}",
                body=f"Invoice #{entry.id} ({entry.invoice_type}) cleared | payout ${entry.commission_amount:.2f}",
            )
    return entry


def get_scoped_partner_dashboard(db: Session, partner: PartnerAccount) -> dict:
    """Return strictly partner-scoped deals (client-safe milestones) and 20% ledger."""
    deals = list(
        db.scalars(
            select(CRMDeal).where(CRMDeal.partner_id == partner.id).order_by(CRMDeal.updated_at.desc())
        ).all()
    )
    commissions = list(
        db.scalars(
            select(PartnerCommission)
            .where(PartnerCommission.partner_id == partner.id)
            .order_by(PartnerCommission.created_at.desc())
        ).all()
    )

    safe_pipeline = [
        {
            "id": d.id,
            "client_name": d.company_name or d.contact_name,
            "service_track": d.revenue_model,
            "milestone": to_partner_milestone(d),
            "submitted_at": d.created_at,
            "updated_at": d.updated_at,
        }
        for d in deals
    ]
    ledger = [
        {
            "id": c.id,
            "deal_id": c.deal_id,
            "invoice_type": c.invoice_type,
            "period": c.period or "",
            "invoice_amount": c.invoice_amount,
            "commission_rate": c.commission_rate,
            "commission_amount": c.commission_amount,
            "status": c.status,
            "notes": c.notes,
            "created_at": c.created_at,
        }
        for c in commissions
    ]
    totals = {
        "pending_usd": round(sum(c.commission_amount for c in commissions if c.status == "Pending"), 2),
        "ready_usd": round(sum(c.commission_amount for c in commissions if c.status == "Ready for Payout"), 2),
        "paid_usd": round(sum(c.commission_amount for c in commissions if c.status == "Paid"), 2),
    }
    return {
        "partner": {
            "id": partner.id,
            "partner_code": partner.partner_code,
            "agency_name": partner.agency_name,
            "contact_name": partner.contact_name,
            "contact_email": partner.contact_email,
            "commission_rate": partner.commission_rate,
            "tracking_link": build_partner_tracking_link(partner.partner_code),
        },
        "pipeline": safe_pipeline,
        "commissions": ledger,
        "totals": totals,
    }
