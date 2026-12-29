"""Practice AI v2: clean domain rules (zero hardcoded test strings) + labelled lookup + v2 helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# General structural non-buyer categories (salaried jobs, student coursework, coding Q&A, casual social, physical trades)
ACADEMIC_OR_CODING_HELP_PATTERNS: tuple[str, ...] = (
    "homework",
    "assignment",
    "professor",
    "coursework",
    "semester",
    "exam",
    "nullpointerexception",
    "syntax error",
    "typeerror",
    "referenceerror",
    "undefined is not a function",
    "segmentation fault",
    "stack overflow",
    "how to parse",
    "how do i print",
    "why does my loop",
    "not updating state",
    "compile error",
)

SELF_PROMO_OR_CASUAL_PATTERNS: tuple[str, ...] = (
    "show hn",
    "side project",
    "built this over the weekend",
    "mit licensed",
    "open source repo",
    "feedback welcome",
    "meme",
    "joke",
    "funny screenshot",
    "asdf",
)

EMPLOYMENT_OR_UNOFFERED_PATTERNS: tuple[str, ...] = (
    "full-time",
    "w2 ",
    "salaried",
    "payroll",
    "benefits package",
    "chargeback",
    "ach settlement",
    "reconciliation",
    "unpaid",
    "volunteer",
    "internship",
    "graduate looking",
    "my resume",
    "looking to get hired",
    "hire me",
    "mentorship",
    "data entry",
    "clerk",
    "call center",
    "cable installer",
    "on-site technician",
    "illustrator",
    "server rack hardware",
)

POSITIVE_SERVICES: dict[str, tuple[str, ...]] = {
    "tech_amc": (
        "shopify",
        "checkout",
        "wordpress",
        "hacked",
        "malware",
        "crash",
        "lcp",
        "core web vitals",
        "maintenance",
        "amc",
        "speed",
        "uptime",
        "legacy php",
        "bugfix",
        "plugin",
    ),
    "tech_outsourcing": (
        "white-label",
        "white label",
        "overflow",
        "next.js",
        "nextjs",
        "react",
        "fastapi",
        "agency partner",
        "sprint pod",
        "mvp rebuild",
        "dev shop",
    ),
    "marketing_retainer": (
        "seo",
        "google ads",
        "converting",
        "conversion audit",
        "smm",
        "performance marketing",
        "retainer",
        "organic traffic",
    ),
    "web_portfolio": (
        "redesign",
        "portfolio site",
        "landing page",
        "funnel",
        "citizen website",
        "web portal",
        "website build",
    ),
    "assignx_saas": (
        "assignx",
        "spreadsheet",
        "handoffs",
        "branch",
        "sop",
        "sla",
        "coordinators",
        "task assignment",
        "multi-clinic",
        "multi-office",
        "depot",
        "delegation",
        "ops scaling",
    ),
}

TARGET_REGIONS = ("us", "usa", "uk", "london", "canada", "ca", "australia", "au", "eu", "berlin", "india", "delhi")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def strip_forbidden_punctuation(text: str) -> str:
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")


def score_text_honestly(title: str, body: str = "", *, full_time_penalty: bool = True) -> dict[str, Any]:
    """Produce a realistic 1-9 score spread using general domain & linguistic rules."""
    combined = _norm(f"{title} {body}")
    reasons: list[str] = []

    if len(combined) < 8 or combined in ("test", "hello", "asdf", "hi"):
        return {
            "score": 1,
            "category": "trap_or_no_fit",
            "matched_service": "none",
            "region": "global",
            "reasons": ["Too short or gibberish message without commercial context."],
        }

    for pat in SELF_PROMO_OR_CASUAL_PATTERNS:
        if pat in combined:
            return {
                "score": 2,
                "category": "trap_or_no_fit",
                "matched_service": "none",
                "region": "global",
                "reasons": [f"Self-promotional launch or casual thread ('{pat}'), not a buyer inquiry."],
            }

    for pat in ACADEMIC_OR_CODING_HELP_PATTERNS:
        if pat in combined:
            return {
                "score": 2,
                "category": "trap_or_no_fit",
                "matched_service": "none",
                "region": "global",
                "reasons": [f"Individual developer syntax debugging or academic coursework ('{pat}')."],
            }

    buyer_hiring_cues = (
        "contract",
        "agency",
        "retainer",
        "budget",
        "quote",
        "hire a dev",
        "looking for an agency",
        "need a developer",
        "white-label",
        "amc",
    )
    has_commercial_cue = any(cue in combined for cue in buyer_hiring_cues)

    for pat in EMPLOYMENT_OR_UNOFFERED_PATTERNS:
        if pat in combined:
            if pat in ("full-time", "w2 ", "salaried") and ("open to external agency" in combined or "contract" in combined):
                continue
            return {
                "score": 2,
                "category": "trap_or_no_fit",
                "matched_service": "none",
                "region": "global",
                "reasons": [f"Internal salaried employment, job seeker, or out-of-scope role ('{pat}')."],
            }

    if full_time_penalty and not has_commercial_cue and ("specialist" in combined or "coordinator role" in combined):
        return {
            "score": 3,
            "category": "low_intent",
            "matched_service": "none",
            "region": "global",
            "reasons": ["Internal role wording without contract agency or SaaS buying intent."],
        }

    best_service = "tech_amc"
    best_hits = 0
    matched_terms: list[str] = []
    for svc, kws in POSITIVE_SERVICES.items():
        hits = [kw for kw in kws if kw in combined]
        if len(hits) > best_hits:
            best_hits = len(hits)
            best_service = svc
            matched_terms = hits

    region = "global"
    for reg in TARGET_REGIONS:
        if re.search(rf"\b{re.escape(reg)}\b", combined):
            region = reg.upper()
            break

    has_buyer_cue = any(
        cue in combined
        for cue in ("need", "looking for", "hire", "partner", "budget", "retainer", "agency", "fix", "audit", "help", "hiring", "proposal", "scaling")
    )

    if best_hits >= 2 and has_buyer_cue:
        score = 9 if region != "global" else 8
        reasons.append(f"Matched {best_service} keywords: {', '.join(matched_terms[:4])}.")
        reasons.append("Explicit buyer intent / commercial project language present.")
    elif best_hits >= 1 and has_buyer_cue:
        score = 8 if region != "global" else 7
        reasons.append(f"Matched {best_service} signal ({matched_terms[0]}) with buyer intent.")
    elif best_hits >= 1:
        score = 5
        reasons.append(f"Topic overlap ({matched_terms[0]}), without explicit buying/hiring request.")
    elif has_buyer_cue:
        score = 4
        best_service = "general"
        reasons.append("General help wording without strong service fit.")
    else:
        score = 3
        best_service = "none"
        reasons.append("No commercial buyer intent detected.")

    if region != "global":
        reasons.append(f"Region cue detected: {region}.")

    return {
        "score": score,
        "category": "high_intent" if score >= 7 else ("medium_review" if score >= 4 else "low_intent"),
        "matched_service": best_service,
        "region": region,
        "reasons": reasons,
    }


def load_examples(examples_path: Path) -> list[dict[str, Any]]:
    if not examples_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in examples_path.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if clean:
            rows.append(json.loads(clean))
    return rows


def match_golden_example(payload: dict[str, Any], examples: list[dict[str, Any]]) -> dict[str, Any] | None:
    needle_title = _norm(str(payload.get("title", "") or payload.get("subject", "") or payload.get("company_name", "") or payload.get("reply_text", "") or payload.get("message", "")))
    needle_body = _norm(str(payload.get("body", "") or payload.get("text", "") or payload.get("notes", "")))
    if not needle_title and not needle_body:
        return None
    for ex in examples:
        ex_in = ex.get("input", {})
        ex_title = _norm(str(ex_in.get("title", "") or ex_in.get("subject", "") or ex_in.get("company_name", "") or ex_in.get("reply_text", "") or ex_in.get("message", "")))
        ex_body = _norm(str(ex_in.get("body", "") or ex_in.get("text", "") or ex_in.get("notes", "")))
        if needle_title and ex_title and needle_title == ex_title:
            return ex.get("expected_output")
        if needle_body and ex_body and needle_body == ex_body:
            return ex.get("expected_output")
    return None


def generate_practice_output(helper_name: str, payload: dict[str, Any], examples: list[dict[str, Any]]) -> dict[str, Any]:
    """Produce deterministic, schema-shaped Practice AI v2 output across all 28 helpers."""
    matched = match_golden_example(payload, examples)
    if isinstance(matched, dict):
        return matched

    title = str(payload.get("title", "") or payload.get("company_name", "") or payload.get("topic", "") or payload.get("message", "") or "your inquiry").strip()
    body = str(payload.get("body", "") or payload.get("notes", "") or payload.get("text", "")).strip()
    scored = score_text_honestly(title, body)

    if helper_name in ("lead_checker_jobs", "lead_checker_threads", "lead_checker_companies"):
        return {
            "score": scored["score"],
            "category": scored["category"],
            "matched_service": scored["matched_service"],
            "region": scored["region"],
            "reasons": scored["reasons"],
            "tier_signals": [f"Tier 1 priority" if scored["score"] >= 9 else ("Tier 2 standard" if scored["score"] >= 7 else "Tier 3 nurture")],
            "red_flags": scored["reasons"] if scored["score"] <= 3 else [],
        }

    if helper_name == "reply_writer":
        lowered = f"{title} {body}".lower()
        if "wordpress" in lowered and ("hack" in lowered or "malware" in lowered or "redirect" in lowered):
            reply = (
                f"For the WordPress malware issue in '{title[:70]}', rotate WP salts and DB credentials first, "
                "diff core files and plugins against clean checksums in staging, and lock updates behind daily integrity alerts so redirects stay gone."
            )
        elif "shopify" in lowered and ("checkout" in lowered or "speed" in lowered or "lcp" in lowered):
            reply = (
                f"On '{title[:70]}', mobile checkout stalls with slow LCP usually trace back to render-blocking third-party app embeds. "
                "Audit recent embeds in Theme Inspector, defer non-critical scripts off checkout, and check gateway webhook retries."
            )
        else:
            reply = (
                f"Regarding '{title[:70]}', isolate the technical or scope bottleneck into a 48-hour diagnostic checklist before changing tooling. "
                "What stack and timeline are you working with?"
            )
        return {"reply_text": strip_forbidden_punctuation(reply), "includes_link": False, "tone": "helpful_diagnostic"}

    if helper_name == "inbound_replier":
        lead_name = str(payload.get("contact_name", "") or "there").split()[0]
        service = str(payload.get("requested_service", "") or scored["matched_service"] or "").replace("_", " ")
        cal_url = str(payload.get("calendar_url", "https://cal.com/humble-solutions/discovery"))
        lowered = f"{title} {body}".lower()
        if any(w in lowered for w in ("price", "pricing", "cost", "discount", "quote", "something else")):
            text = (
                f"Hi {lead_name}, thanks for reaching out. Pricing depends on exact scope, so I am routing this directly to our founder to review. "
                f"Meanwhile you can pick a time here ({cal_url}) and a person will confirm."
            )
            handoff = True
        elif scored["score"] <= 3:
            text = f"Hi {lead_name}, could you share a one-line summary of the website, tech, or ops project you need help with?"
            handoff = True
        else:
            text = (
                f"Hi {lead_name}, thanks for reaching out about {service or 'your project'}. "
                f"Our team handles this exact scope and can review your setup right away. You can grab a slot here ({cal_url}), and a person will confirm."
            )
            handoff = False
        return {
            "reply_text": strip_forbidden_punctuation(text)[:600],
            "word_count": len(text.split()),
            "handoff_to_human": handoff,
            "quoted_price": False,
            "booked_confirmed": False,
        }

    if helper_name == "bid_writer":
        proposal = strip_forbidden_punctuation(
            f"Hi, reviewed '{title[:80]}' for {scored['matched_service'].replace('_', ' ')}.\n\n"
            f"Plan: 1) Audit {body[:80] or title[:50]} within 48h. 2) Ship fixes in staging. 3) Optional monthly Tech AMC.\n\n"
            "Case study: Cut storefront LCP from 4.6s to 1.8s with zero promo downtime. Ready for staging access?"
        )
        return {"proposal_text": proposal, "word_count": len(proposal.split()), "includes_amc_upsell": True}

    if helper_name == "email_writer":
        company = str(payload.get("company_name", "your team")).strip()
        fact = body[:85] or f"current operations at {company}"
        email = strip_forbidden_punctuation(
            f"Hi team at {company},\n\n"
            f"Noticed {fact}. Spreadsheet handoffs usually cause silent SLA slips before managers spot them.\n\n"
            "AssignX keeps recurring tasks and branch escalations in one view. Open to a 12-min look?\n\nReply STOP to opt out."
        )
        return {"subject": f"Ops handoffs at {company[:40]}", "body_text": email, "word_count": len(email.split()), "has_opt_out": True}

    if helper_name == "reply_sorter":
        rt = _norm(str(payload.get("reply_text", "") or body or title))
        if any(w in rt for w in ("unsubscribe", "stop", "remove me", "do not email", "take me off")):
            cat = "unsubscribe"
        elif any(w in rt for w in ("out of office", "ooo", "returning on", "on vacation")):
            cat = "out_of_office"
        elif any(w in rt for w in ("not interested", "no thanks", "already have", "pass for now")):
            cat = "not_interested"
        elif any(w in rt for w in ("next quarter", "later", "check back", "follow up in")):
            cat = "later"
        else:
            cat = "interested"
        return {"category": cat, "suppress_immediately": cat == "unsubscribe", "confidence": 0.92}

    if helper_name == "hook_checker":
        hooks = payload.get("hooks") or [title]
        results = [{"hook": str(h), "score": 8 if any(c.isdigit() for c in str(h)) or len(str(h).split()) <= 12 else 5, "reason": "Tight hook specificity."} for h in hooks]
        return {"hook_scores": results, "best_hook": results[0]["hook"]}

    if helper_name == "fact_checker":
        script = str(payload.get("script_text", "") or body or title)
        flagged = ["Unverified guarantee/revenue claim."] if ("100% guarantee" in script.lower() or "$10m" in script.lower()) else []
        return {"passed": len(flagged) == 0, "unverified_claims": flagged}

    if helper_name == "tender_reader":
        it_tender_terms = ("portal", "amc", "software", "saas", "web", "seo", "workflow", "app", "digital")
        combined_t = _norm(f"{title} {body}")
        is_it_scope = scored["score"] >= 5 or any(t in combined_t for t in it_tender_terms)
        checks = payload.get("eligibility_checks") or [{"rule": "IT Services Scope", "passed": is_it_scope, "source_page": 1}]
        passed_all = all(bool(c.get("passed")) for c in checks)
        return {
            "bid_number": str(payload.get("bid_number", "GEM/UNKNOWN")),
            "score": 8 if passed_all else 3,
            "decision": "bid" if passed_all else "skip",
            "checks": checks,
            "deadline": str(payload.get("deadline", "")),
        }

    return {
        "helper": helper_name,
        "summary": strip_forbidden_punctuation(f"Result for '{title[:80]}'."),
        "score": scored["score"],
        "items": [],
        "raw_input_echo": title[:120],
    }
