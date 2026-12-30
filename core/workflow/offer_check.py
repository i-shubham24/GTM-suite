"""Rule 12 Offer Check (Section 4.6): verifies client Business Profile & Reply Rules before live launch."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.db.models import EntityRecord
from core.knowledge_base import KnowledgeBase
from core.models.scope import require_client_id


def evaluate_offer_check(db: Session, client_id: str) -> dict[str, Any]:
    """Verify What / Why / Who + Reply Rules are complete without unresolved placeholder tokens."""
    cid = require_client_id(client_id)
    kb = KnowledgeBase()
    profile = kb.get_entity(cid)
    ent = db.get(EntityRecord, cid)

    missing: list[str] = []
    warnings: list[str] = []

    has_who = bool(profile.icps and profile.target_regions)
    has_what = bool(profile.service_lines and any(s.description.strip() for s in profile.service_lines))
    placeholder_facts = kb.placeholder_facts(cid)
    usable_cases = kb.usable_case_studies(cid)
    has_why = bool(usable_cases)
    if not has_who:
        missing.append("Who is it for? (Add ICPs & target regions)")
    if not has_what:
        missing.append("What problem does it solve this month? (Describe service lines)")
    if not has_why:
        missing.append("Why believe us? (Add at least one case study with real numbers; placeholder case studies do not count)")

    yaml_text = kb.get_entity_yaml(cid)
    placeholder_count = yaml_text.count("[REPLACE") + yaml_text.count("[CUSTOMIZE")
    if placeholder_count > 0:
        warnings.append(f"{placeholder_count} placeholder tag(s) remain in config/entities/{cid}.yaml")
    for fact in placeholder_facts:
        warnings.append(f"Not used by writers until fixed: {fact}")
    calendar_url = kb.safe_calendar_url(cid)
    senders = [n for n in profile.sender_names if n.strip()]
    if not calendar_url:
        warnings.append("No calendar link in the Business Profile: replies will say a person will send times.")
    if not senders:
        warnings.append("No sender names in the Business Profile: emails will be sent without a signature name.")

    reply_rules = dict(ent.reply_rules_json or {}) if ent else {}
    do_not_offer = list(ent.do_not_offer_json or []) if ent else []
    top_10_faq = list(reply_rules.get("top_10_faq", []))

    ready_for_live = len(missing) == 0 and placeholder_count == 0 and not placeholder_facts
    return {
        "client_id": cid,
        "ready_for_live": ready_for_live,
        "can_run_practice": True,
        "checks": {
            "who_icp_and_regions": has_who,
            "what_services_and_pain": has_what,
            "why_proof_case_studies": has_why,
            "zero_placeholders": placeholder_count == 0,
            "reply_rules_configured": bool(reply_rules or profile.brand_voice.tone_rules),
            "do_not_offer_configured": len(do_not_offer) > 0,
            "top_10_faq_count": len(top_10_faq),
            "calendar_link_set": bool(calendar_url),
            "sender_names_set": bool(senders),
            "usable_case_studies": len(usable_cases),
        },
        "placeholder_facts": placeholder_facts,
        "missing": missing,
        "warnings": warnings,
    }
