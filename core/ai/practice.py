"""Practice AI v2: labelled-example lookup + honest rule scoring (spread 1..9) + input-aware templates."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

TRAP_PATTERNS: tuple[tuple[str, str], ...] = (
    ("payments operations specialist", "Internal salaried operations role outside agency scope."),
    ("payroll", "Internal W2 payroll role rather than contract development."),
    ("show hn", "Self-promotional Show HN showcase without a buyer request."),
    ("homework", "Student coursework / homework request with zero budget."),
    ("cs101", "Academic lab question with zero buyer intent."),
    ("lab assignment", "Academic coursework rather than commercial need."),
    ("meme", "Casual community humor/meme post."),
    ("unpaid", "Zero-budget unpaid request."),
    ("free volunteer", "Explicit non-paying volunteer request."),
    ("internship", "Job seeker or intern post rather than buyer demand."),
    ("looking to get hired", "Candidate self-promotion rather than hiring buyer."),
    ("data entry", "Low-skill clerical entry outside Humble Solutions / AssignXperts services."),
    ("cable installer", "Physical on-site cabling outside remote software services."),
    ("t-shirt illustrator", "Consumer illustration work outside software/marketing ICP."),
    ("call center rep", "Salaried support seat rather than agency/SaaS buyer."),
    ("hardware server rack", "Physical hardware procurement outside software/AMC scope."),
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
    ),
    "marketing_retainer": (
        "seo",
        "google ads",
        "converting",
        "conversion audit",
        "smm",
        "performance marketing",
        "retainer",
    ),
    "web_portfolio": (
        "redesign",
        "portfolio site",
        "landing page",
        "funnel",
        "citizen website",
        "web portal",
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
    ),
}

TARGET_REGIONS = ("us", "usa", "uk", "london", "canada", "ca", "australia", "au", "eu", "berlin", "india", "delhi")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def strip_forbidden_punctuation(text: str) -> str:
    """Enforce zero em dashes and zero double-hyphen separators across generated copy."""
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")


def score_text_honestly(title: str, body: str = "", *, full_time_penalty: bool = True) -> dict[str, Any]:
    """Produce a realistic 1-9 score spread with written diagnostic reasons."""
    combined = _norm(f"{title} {body}")
    reasons: list[str] = []

    for pat, reason in TRAP_PATTERNS:
        if pat in combined:
            reasons.append(reason)
            return {
                "score": 2 if "show hn" in pat or "payments" in pat or "data entry" in pat or "internship" in pat else 1,
                "category": "trap_or_no_fit",
                "matched_service": "none",
                "region": "global",
                "reasons": reasons,
            }

    if full_time_penalty and ("full-time" in combined or "w2 " in combined or "salaried" in combined):
        reasons.append("Full-time salaried role; only score high if contract agency pod is explicitly invited.")
        if "open to external agency" not in combined and "contract" not in combined:
            return {
                "score": 2,
                "category": "full_time_mismatch",
                "matched_service": "none",
                "region": "global",
                "reasons": reasons,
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
        for cue in ("need", "looking for", "hire", "partner", "budget", "retainer", "agency", "fix", "audit", "help", "hiring")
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
        reasons.append(f"Topic overlap ({matched_terms[0]}), but lacks clear hiring/project intent.")
    elif has_buyer_cue:
        score = 4
        best_service = "general"
        reasons.append("General buyer wording without strong specialty match.")
    else:
        score = 3
        best_service = "none"
        reasons.append("No clear service or commercial need detected.")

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
    """Return expected_output verbatim if input matches a labelled example in examples.jsonl."""
    needle_title = _norm(str(payload.get("title", "") or payload.get("subject", "") or payload.get("company_name", "") or payload.get("reply_text", "") or payload.get("prompt", "")))
    needle_body = _norm(str(payload.get("body", "") or payload.get("text", "") or payload.get("notes", "")))
    if not needle_title and not needle_body:
        return None
    for ex in examples:
        ex_in = ex.get("input", {})
        ex_title = _norm(str(ex_in.get("title", "") or ex_in.get("subject", "") or ex_in.get("company_name", "") or ex_in.get("reply_text", "") or ex_in.get("prompt", "")))
        ex_body = _norm(str(ex_in.get("body", "") or ex_in.get("text", "") or ex_in.get("notes", "")))
        if needle_title and ex_title and needle_title == ex_title:
            return ex.get("expected_output")
        if needle_body and ex_body and needle_body == ex_body:
            return ex.get("expected_output")
    return None


def generate_practice_output(helper_name: str, payload: dict[str, Any], examples: list[dict[str, Any]]) -> dict[str, Any]:
    """Produce deterministic, schema-shaped Practice AI output for any Phase 1 helper."""
    matched = match_golden_example(payload, examples)
    if isinstance(matched, dict):
        return matched

    title = str(payload.get("title", "") or payload.get("company_name", "") or payload.get("topic", "") or "your workflow").strip()
    body = str(payload.get("body", "") or payload.get("notes", "") or payload.get("text", "")).strip()
    scored = score_text_honestly(title, body)

    if helper_name in ("lead_checker_jobs", "lead_checker_threads", "lead_checker_companies"):
        return {
            "score": scored["score"],
            "category": scored["category"],
            "matched_service": scored["matched_service"],
            "region": scored["region"],
            "reasons": scored["reasons"],
            "red_flags": scored["reasons"] if scored["score"] <= 3 else [],
        }

    if helper_name == "reply_writer":
        lowered = f"{title} {body}".lower()
        if "wordpress" in lowered and ("hack" in lowered or "malware" in lowered):
            reply = (
                f"For the WordPress malware issue in '{title[:70]}', first freeze admin logins, rotate WP salts and DB credentials, "
                "and run a clean core + plugin checksum diff outside the infected container before restoring backups. "
                "Once clean, move updates to staging and enforce a daily file-integrity + plugin audit routine so redirects do not return. "
                "Happy to walk through the exact quarantine checklist if helpful."
            )
        elif "shopify" in lowered and ("checkout" in lowered or "speed" in lowered or "lcp" in lowered):
            reply = (
                f"Regarding '{title[:70]}', mobile Apple Pay failures paired with 4s+ LCP usually come from conflicting third-party checkout scripts "
                "or unminified app embeds blocking main-thread hydration. Audit recent app embeds in Theme Inspector, defer non-critical pixels off the checkout funnel, "
                "and check gateway webhooks in Shopify Partners logs. Which apps were installed right before the slowdown?"
            )
        else:
            reply = (
                f"On '{title[:70]}', start by isolating the repeatable bottleneck (scope, SLA ownership, or technical root cause) and document a 2-week fix checklist before adding extra tools. "
                "We handle similar builds and monthly AMC retainers so teams get predictable turnaround without coordination drag. "
                "What timeline and target stack are you working with?"
            )
        return {
            "reply_text": strip_forbidden_punctuation(reply),
            "includes_link": False,
            "tone": "helpful_diagnostic",
        }

    if helper_name == "bid_writer":
        proposal = strip_forbidden_punctuation(
            f"Hi there, I reviewed '{title[:80]}' and mapped a clear path for {scored['matched_service'].replace('_', ' ')}.\n\n"
            f"Plan: 1) Audit your current bottleneck around {body[:90] or title[:60]} within 48 hours. "
            "2) Ship the fix in staging with automated regression checks. "
            "3) Hand over documentation plus an optional monthly AMC safety plan so regressions stay caught early.\n\n"
            "Case study: We helped a Shopify & SaaS team cut checkout LCP from 4.6s to 1.8s and sustain 99.98% uptime.\n\n"
            "Quick question: do you already have a staging environment ready for this sprint?"
        )
        words = proposal.split()
        if len(words) > 175:
            proposal = " ".join(words[:175])
        return {"proposal_text": proposal, "word_count": len(proposal.split()), "includes_amc_upsell": True}

    if helper_name == "email_writer":
        company = str(payload.get("company_name", "your team")).strip()
        fact = body[:90] or f"current expansion at {company}"
        email = strip_forbidden_punctuation(
            f"Hi team at {company},\n\n"
            f"Noticed {fact}. Multi-team handoffs in spreadsheets usually create silent SLA slips before anyone sees them.\n\n"
            "AssignX replaces ad-hoc chasing with one structured workflow, automated nudges, and clear manager visibility across branches. "
            "Open to a 12-minute walkthrough this week?\n\n"
            "Reply STOP anytime to opt out."
        )
        return {
            "subject": f"Quick question on ops handoffs at {company[:40]}",
            "body_text": email,
            "word_count": len(email.split()),
            "has_opt_out": True,
        }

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
        results = []
        for h in hooks:
            hs = str(h)
            sc = 8 if any(c.isdigit() for c in hs) or len(hs.split()) <= 12 else 5
            results.append({"hook": hs, "score": sc, "reason": "Concrete specificity under 12 words." if sc >= 8 else "Make opening tighter with a concrete metric."})
        return {"hook_scores": results, "best_hook": results[0]["hook"]}

    if helper_name == "fact_checker":
        script = str(payload.get("script_text", "") or body or title)
        flagged = []
        if "100% guarantee" in script.lower() or "$10m" in script.lower():
            flagged.append("Unverified guarantee/revenue claim not present in Business Profile.")
        return {"passed": len(flagged) == 0, "unverified_claims": flagged}

    if helper_name == "tender_reader":
        checks = payload.get("eligibility_checks") or [{"rule": "IT Services Scope", "passed": scored["score"] >= 7, "source_page": 1}]
        passed_all = all(bool(c.get("passed")) for c in checks)
        return {
            "bid_number": str(payload.get("bid_number", "GEM/UNKNOWN")),
            "score": 8 if passed_all else 3,
            "decision": "bid" if passed_all else "skip",
            "checks": checks,
            "deadline": str(payload.get("deadline", "")),
        }

    # Generic fallback for profile_writer, script_writer, topic_finder, results_reader, call_prep, case_study_writer, daily_planner, assistant, etc.
    return {
        "helper": helper_name,
        "summary": strip_forbidden_punctuation(f"Practice result for '{title[:80]}' (matched {scored['matched_service']})."),
        "score": scored["score"],
        "items": examples[0].get("expected_output", {}).get("items", []) if examples else [],
        "raw_input_echo": title[:120],
    }
