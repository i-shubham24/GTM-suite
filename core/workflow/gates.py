"""The 3 Lead Gates (Section 2): deterministic dedup, tier routing, and AI speech eligibility."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, EntityRecord, FindRecord, PartnerAccount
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


# Gate 3: inquiry types the AI may never answer (always a person).
HUMAN_ONLY_INQUIRY_TYPES: frozenset[str] = frozenset({"partnership", "pricing", "support", "complaint", "legal"})

DEFAULT_TIER1_BUDGET_USD = 5000.0

_BUDGET_RE = re.compile(
    r"(?:[$€£]\s?(\d[\d,]*(?:\.\d+)?)\s?(k|m)?\b)|(?:\b(\d[\d,]*(?:\.\d+)?)\s?(k|m)?\s?(?:usd|dollars|eur|gbp)\b)|(?:\bbudget\D{0,12}(\d[\d,]*(?:\.\d+)?)\s?(k|m)?\b)",
    re.I,
)
_AMC_RE = re.compile(r"\b(amc|annual maintenance|maintenance contract|monthly maintenance|ongoing maintenance|retainer|monthly support)\b", re.I)
_BUILD_RE = re.compile(r"\b(build|rebuild|redesign|new website|new site|develop|development|migration|migrate|launch)\b", re.I)


def _has_word(haystack: str, needle: str) -> bool:
    clean = (needle or "").strip().lower()
    return bool(clean) and re.search(rf"(?<![a-z0-9]){re.escape(clean)}(?![a-z0-9])", haystack) is not None


def extract_budgets_usd(text: str) -> list[float]:
    """Budget amounts mentioned in text ($12k, 8000 USD, budget: 5,000)."""
    out: list[float] = []
    for m in _BUDGET_RE.finditer(text or ""):
        groups = m.groups()
        for num_i, suf_i in ((0, 1), (2, 3), (4, 5)):
            if groups[num_i]:
                try:
                    val = float(groups[num_i].replace(",", ""))
                except ValueError:
                    continue
                suf = (groups[suf_i] or "").lower()
                val *= 1000 if suf == "k" else (1_000_000 if suf == "m" else 1)
                out.append(val)
                break
    return out


def tier1_settings(db: Session, client_id: str) -> dict[str, Any]:
    """Per-client Tier 1 rules stored in entities.reply_rules_json['tier1'] (editable in entity settings)."""
    ent = db.get(EntityRecord, client_id)
    cfg = dict(((ent.reply_rules_json or {}) if ent else {}).get("tier1", {}) or {})
    return {
        "budget_line_usd": float(cfg.get("budget_line_usd", DEFAULT_TIER1_BUDGET_USD) or DEFAULT_TIER1_BUDGET_USD),
        "target_accounts": [str(x).strip() for x in cfg.get("target_accounts", []) if str(x).strip()],
        "partner_agencies": [str(x).strip() for x in cfg.get("partner_agencies", []) if str(x).strip()],
    }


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
    budget_usd: float | None = None,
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
        kept_owner = "operator"
    if clean_email and not domain and company_name:
        needs_human = True
        audit_note = (audit_note + " Personal email with company name; human verify.").strip()

    # --- GATE 2: Tier = explicit strategic signals only (a high score alone is NOT Tier 1) ---
    rules = tier1_settings(db, cid)
    signals: list[str] = []
    strategic: list[str] = []
    budgets = extract_budgets_usd(f"{title} {body}")
    if budget_usd:
        budgets.append(float(budget_usd))
    if budgets and max(budgets) >= rules["budget_line_usd"]:
        strategic.append(f"Budget {max(budgets):,.0f} USD is above the Tier 1 line ({rules['budget_line_usd']:,.0f} USD)")
    company_hay = f"{company_name} {domain} {clean_email}".lower()
    for acct in rules["target_accounts"]:
        if _has_word(company_hay, acct) or _has_word(combined, acct):
            strategic.append(f"Named target account: {acct}")
            break
    partner_names = list(rules["partner_agencies"])
    try:
        partner_names += [p.agency_name for p in db.scalars(select(PartnerAccount).where(PartnerAccount.active.is_(True))).all()]
        partner_domains = [
            extract_company_domain(email=p.contact_email)
            for p in db.scalars(select(PartnerAccount).where(PartnerAccount.active.is_(True))).all()
        ]
    except Exception:  # noqa: BLE001
        partner_domains = []
    if any(_has_word(company_hay, n) for n in partner_names if n) or (domain and domain in [d for d in partner_domains if d]):
        strategic.append("Known partner agency")
    elif (inquiry_type or "").strip().lower() == "partnership" and _has_word(combined, "agency"):
        strategic.append("Agency partnership enquiry")
    if _AMC_RE.search(combined) and _BUILD_RE.search(combined):
        strategic.append("AMC plus build together")

    if strategic:
        tier = 1
        if not dedup_matched:
            kept_owner = "founder"
        signals.extend(strategic)
    elif score >= 7:
        tier = 2
        signals.append("Qualified standard fit (score >= 7, no strategic signal)")
    else:
        tier = 3
        signals.append("Low intent, exploring, or outside immediate buying window")

    if do_not_offer and any(_has_word(combined, bad) for bad in do_not_offer if bad.strip()):
        tier = 3
        signals.append("Matches do-not-offer list")

    # --- GATE 3: May AI speak? Never for Tier 1, human-only inquiry types, or human-only triggers ---
    may_speak = True
    block_reason = ""
    inq = (inquiry_type or "").strip().lower()
    if tier == 1:
        may_speak = False
        block_reason = "Tier 1 strategic lead: a person replies first (instant alert to the owner)."
    elif inq in HUMAN_ONLY_INQUIRY_TYPES:
        may_speak = False
        block_reason = f"Inquiry type '{inq}' is human-only; the AI never answers {inq} questions."
    if may_speak:
        for trig in HUMAN_ONLY_TRIGGERS:
            if _has_word(combined, trig):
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
