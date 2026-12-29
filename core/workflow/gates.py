"""The 3 Lead Gates (Section 2): deterministic dedup, tier routing, and AI speech eligibility."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from core.db.models import CRMDeal, FindRecord
from core.models.scope import require_client_id, scoped_select

PERSONAL_MAIL_DOMAINS: frozenset[str] = frozenset({
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "live.com",
    "aol.com",
})

HUMAN_ONLY_TRIGGERS: tuple[str, ...] = (
    "something else",
    "custom price",
    "exact price",
    "pricing quote",
    "discount",
    "contract terms",
    "legal",
    "nda",
    "sla penalty",
    "refund",
    "complaint",
    "angry",
    "unacceptable",
    "enterprise procurement",
)


@dataclass(frozen=True)
class GateEvaluation:
    """Deterministic result across Gate 1 (Dedup), Gate 2 (Tier), and Gate 3 (AI Eligible)."""

    dedup_matched: bool = False
    matched_account_name: str = ""
    kept_owner: str = "operator"
    dedup_audit_note: str = ""
    needs_human_review: bool = False
    tier: int = 2  # 1=Strategic, 2=Standard Qualified, 3=Not a fit / Exploring
    tier_signals: list[str] = field(default_factory=list)
    may_ai_speak: bool = True
    ai_block_reason: str = ""


def extract_company_domain(email: str = "", website_url: str = "") -> str:
    """Extract normalized domain from work email or website URL; ignore personal webmail domains."""
    clean_email = (email or "").strip().lower()
    if "@" in clean_email:
        dom = clean_email.split("@", 1)[1].strip()
        if dom in PERSONAL_MAIL_DOMAINS:
            return ""
        return dom.lstrip("www.")

    clean_url = (website_url or "").strip().lower()
    if clean_url:
        parsed = urlparse(clean_url if "://" in clean_url else f"https://{clean_url}")
        host = (parsed.netloc or parsed.path.split("/")[0]).split(":")[0].lstrip("www.")
        if host and "." in host and "example.invalid" not in host:
            return host
    return ""


def evaluate_lead_gates(
    db: Session,
    *,
    client_id: str,
    title: str = "",
    body: str = "",
    score: int = 5,
    email: str = "",
    website_url: str = "",
    company_name: str = "",
    inquiry_type: str = "",
    requested_service: str = "",
    approved_services: list[str] | None = None,
    do_not_offer: list[str] | None = None,
    current_find_id: int | None = None,
) -> GateEvaluation:
    """Run hard-coded Gate 1 (Dedup), Gate 2 (Tier), and Gate 3 (AI Speech) before any AI writes."""
    cid = require_client_id(client_id)
    combined = re.sub(r"\s+", " ", f"{title} {body} {inquiry_type} {requested_service}".lower())
    domain = extract_company_domain(email=email, website_url=website_url)
    clean_email = (email or "").strip().lower()

    # --- GATE 1: Dedup across ALL pillars on company domain (or exact email for personal mailboxes) ---
    matched_name = ""
    kept_owner = ""
    audit_note = ""
    needs_human = False
    dedup_matched = False

    deals = db.scalars(scoped_select(CRMDeal, cid)).all()
    for d in deals:
        deal_dom = extract_company_domain(email=d.contact_email, website_url=d.domain)
        same_domain = bool(domain and deal_dom and domain == deal_dom)
        same_email = bool(clean_email and d.contact_email and clean_email == d.contact_email.strip().lower())
        if same_domain or same_email:
            dedup_matched = True
            matched_name = d.company_name or domain or clean_email
            kept_owner = d.account_owner or "founder"
            audit_note = f"Matched on {'company domain' if same_domain else 'full email'}, owner kept ({kept_owner})."
            break

    if not dedup_matched and domain:
        existing_finds = db.scalars(scoped_select(FindRecord, cid).limit(250)).all()
        for f in existing_finds:
            if current_find_id is not None and f.id == current_find_id:
                continue
            if domain in (f.url or "").lower() or domain in (f.body or "").lower():
                dedup_matched = True
                matched_name = company_name or domain
                kept_owner = "operator"
                audit_note = f"Matched existing pillar '{f.pillar}' record on {domain}, owner kept."
                break

    if not kept_owner:
        kept_owner = "founder" if score >= 9 else "operator"
    if clean_email and not domain and company_name:
        needs_human = True
        audit_note = (audit_note + " Personal email with company name; human verify.").strip()

    # --- GATE 2: Tier classification (Strategic / Standard / Nurture) ---
    signals: list[str] = []
    tier = 2
    strategic_cues = ("amc", "retainer", "white-label", "white label", "agency partner", "enterprise", "multi-branch", "$10k", "$12k", "$5,000")
    if score >= 9 or any(cue in combined for cue in strategic_cues):
        tier = 1
        if not dedup_matched:
            kept_owner = "founder"
        signals.append("High-value retainer, strategic partnership, or priority ICP score >= 9")
    elif score >= 7:
        tier = 2
        signals.append("Qualified standard fit (score >= 7)")
    else:
        tier = 3
        signals.append("Low intent, exploring, or outside immediate buying window")

    if do_not_offer and any(bad.lower() in combined for bad in do_not_offer if bad.strip()):
        tier = 3
        signals.append("Matches do-not-offer list")

    # --- GATE 3: May AI speak? ---
    may_speak = True
    block_reason = ""
    for trig in HUMAN_ONLY_TRIGGERS:
        if trig in combined:
            may_speak = False
            block_reason = f"Human-only trigger matched ('{trig}'); never invent prices, terms, or timelines."
            break
    if may_speak and requested_service and approved_services:
        req_low = requested_service.strip().lower()
        if req_low == "something else" or (req_low not in [s.lower() for s in approved_services] and req_low not in ("general", "")):
            may_speak = False
            block_reason = f"Service '{requested_service}' is outside approved offer list; route to human."
    if may_speak and tier == 3 and score <= 3:
        may_speak = False
        block_reason = "Score <= 3 trap or non-fit; suppress AI reply."

    return GateEvaluation(
        dedup_matched=dedup_matched,
        matched_account_name=matched_name,
        kept_owner=kept_owner,
        dedup_audit_note=audit_note,
        needs_human_review=needs_human,
        tier=tier,
        tier_signals=signals,
        may_ai_speak=may_speak,
        ai_block_reason=block_reason,
    )
