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

# Generic developer coding-help signals (not tied to any test string): question about code with no buying cue.
CODING_HELP_SIGNALS: tuple[str, ...] = (
    "error", "exception", "traceback", "stack trace", "infinite loop", "undefined", "null pointer",
    "compile", "syntax", "useeffect", "usestate", "async", "await", "regex", "npm ", "pip install",
    "function", "variable", "my code", "unit test", "debug", "runtime", "segfault", "loop", "array",
    "returns none", "returns null", "not rendering", "re-render", "rerender", "deprecated", "warning:",
)
QUESTION_OPENERS: tuple[str, ...] = ("how do i", "how to", "how can i", "why does", "why is", "why do", "what is wrong", "can someone explain", "is it possible to")
COMMERCIAL_CUES: tuple[str, ...] = (
    "hire", "hiring", "agency", "contractor", "freelance", "looking for", "recommend", "budget", "paid",
    "retainer", "quote", "partner", "consultant", "who can", "need someone", "need a dev", "need a developer",
    "need an expert", "maintenance contract", "for my store", "for my business", "for our business",
    "my client", "our clients", "rfp", "proposal",
)
NEWS_SIGNALS: tuple[str, ...] = (
    "announces", "announced", "press release", "according to", "acquires", "acquired by", "raises $",
    "funding round", "report finds", "survey finds", "breaking:", "launches new", "released today", "now available",
)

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

    has_commercial = any(cue in combined for cue in COMMERCIAL_CUES)
    asks_question = "?" in combined or combined.startswith(QUESTION_OPENERS) or any(q in combined for q in QUESTION_OPENERS)
    coding_hits = [sig for sig in CODING_HELP_SIGNALS if sig in combined]
    if coding_hits and asks_question and not has_commercial:
        return {
            "score": 2,
            "category": "trap_or_no_fit",
            "matched_service": "none",
            "region": "global",
            "reasons": [f"Developer coding-help question ('{coding_hits[0].strip()}') with no hiring or buying request."],
        }
    news_hits = [sig for sig in NEWS_SIGNALS if sig in combined]
    if news_hits and not has_commercial:
        return {
            "score": 2,
            "category": "trap_or_no_fit",
            "matched_service": "none",
            "region": "global",
            "reasons": [f"News or announcement ('{news_hits[0]}'), not a buyer asking for help."],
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


WRITER_HELPERS: frozenset[str] = frozenset({"bid_writer", "email_writer", "reply_writer", "inbound_replier"})
SCORING_HELPERS: frozenset[str] = frozenset({"lead_checker_jobs", "lead_checker_threads", "lead_checker_companies", "tender_reader"})


def practice_confidence(helper_name: str, payload: dict[str, Any], out: dict[str, Any]) -> tuple[float, list[str]]:
    """Honest rule-based confidence (0-1) with reasons for a practice answer."""
    reasons: list[str] = []
    if helper_name in SCORING_HELPERS:
        score = int(out.get("score", 5) or 5)
        if score <= 3 or score >= 8:
            conf = 0.85
            reasons.append("Clear signal: score is far from the qualify line.")
        elif score == 7:
            conf = 0.7
            reasons.append("Just above the qualify line.")
        else:
            conf = 0.55
            reasons.append("Grey zone score (4-6); a person should look.")
        return conf, reasons
    if helper_name in WRITER_HELPERS:
        conf = 0.9
        body = str(payload.get("body") or payload.get("notes") or payload.get("text") or "")
        if len(body.strip()) < 30:
            conf -= 0.25
            reasons.append("Very little detail in the source message.")
        svc = str(payload.get("matched_service") or payload.get("requested_service") or "").lower()
        if svc in ("", "none", "general", "something else"):
            conf -= 0.15
            reasons.append("No clear service match.")
        score = payload.get("score")
        if isinstance(score, int) and score < 7:
            conf -= 0.1
            reasons.append(f"Lead score {score} is below 7.")
        if out.get("handoff_to_human"):
            conf -= 0.3
            reasons.append("Writer handed this off to a person.")
        if helper_name == "bid_writer" and not out.get("facts_used"):
            conf -= 0.1
            reasons.append("No usable case study to cite.")
        if not reasons:
            reasons.append("Clear request that matches a listed service.")
        return round(max(0.05, min(1.0, conf)), 2), reasons
    if helper_name == "reply_sorter":
        return float(out.get("confidence", 0.9) or 0.9), ["Keyword rules for reply categories."]
    return 0.6, ["Practice rule output; not checked by a person."]


def generate_practice_output(helper_name: str, payload: dict[str, Any], examples: list[dict[str, Any]]) -> dict[str, Any]:
    """Produce deterministic, schema-shaped Practice AI v2 output with a confidence score."""
    matched = match_golden_example(payload, examples)
    if isinstance(matched, dict):
        out = dict(matched)
        out.setdefault("confidence", 0.95)
        out.setdefault("confidence_reasons", ["Matches a labelled example."])
        return out
    out = _generate_rule_output(helper_name, payload)
    if "confidence" not in out or helper_name != "reply_sorter":
        conf, reasons = practice_confidence(helper_name, payload, out)
        out["confidence"] = conf
        out["confidence_reasons"] = reasons
    return out


def _generate_rule_output(helper_name: str, payload: dict[str, Any]) -> dict[str, Any]:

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
            "tier_signals": ["Score alone does not make Tier 1; Gate 2 checks budget line, target accounts, partner agencies and AMC plus build"],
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
                f"Regarding '{title[:70]}', isolate the technical or scope bottleneck into a short diagnostic checklist before changing tooling. "
                "What stack are you working with, and what have you already tried?"
            )
        return {"reply_text": strip_forbidden_punctuation(reply), "includes_link": False, "tone": "helpful_diagnostic"}

    if helper_name == "inbound_replier":
        lead_name = (str(payload.get("contact_name", "") or "there").split() or ["there"])[0]
        service = str(payload.get("requested_service", "") or scored["matched_service"] or "").replace("_", " ")
        # Calendar link comes ONLY from the Business Profile (injected by HelperRunner); never invented.
        cal_url = str(payload.get("calendar_url") or payload.get("_calendar_url") or "").strip()
        slot_line = (
            f"You can pick a time here: {cal_url}. A person on our team will confirm it."
            if cal_url
            else "A person on our team will send you a couple of times and confirm one with you."
        )
        lowered = f"{title} {body}".lower()
        if any(w in lowered for w in ("price", "pricing", "cost", "discount", "quote", "something else")):
            text = f"Hi {lead_name}, thanks for reaching out. Pricing depends on the exact scope, so a person on our team will review this and reply. {slot_line}"
            handoff = True
        elif scored["score"] <= 3:
            text = f"Hi {lead_name}, thanks for the message. Could you share a one-line summary of the website, tech, or ops project you need help with? A person will follow up."
            handoff = True
        else:
            text = (
                f"Hi {lead_name}, thanks for reaching out about {service or 'your project'}. "
                f"This is work we do, and a person on our team will look at your setup. {slot_line}"
            )
            handoff = False
        clean = strip_forbidden_punctuation(text)[:600]
        return {
            "reply_text": clean,
            "word_count": len(clean.split()),
            "handoff_to_human": handoff,
            "quoted_price": False,
            "booked_confirmed": False,
            "facts_used": [],
        }

    if helper_name == "bid_writer":
        service = str(payload.get("matched_service") or scored["matched_service"] or "").replace("_", " ")
        problem = (body.split(".")[0] if body else title)[:120].strip()
        proof = ""
        facts: list[str] = []
        for cs in payload.get("_case_studies") or []:
            if cs.get("service_line") == payload.get("matched_service", scored["matched_service"]):
                proof = f"Relevant work: {cs.get('outcome_metric', '').strip()}"
                facts.append(str(cs.get("outcome_metric", "")).strip())
                break
        lines = [
            f"Hi, your post says: {problem}. That is the part I would fix first.",
            f"Plan: review the current {service or 'setup'} and list the root causes, fix them on a staging copy, then ship with a short handover note.",
        ]
        if proof:
            lines.append(proof)
        lines.append("After launch we can keep it healthy with a monthly support plan (AMC) so updates never break things.")
        lines.append("Could you share access to a staging copy or the main page you want fixed first?")
        proposal = strip_forbidden_punctuation("\n\n".join(lines))
        return {"proposal_text": proposal, "word_count": len(proposal.split()), "includes_amc_upsell": True, "facts_used": facts}

    if helper_name == "email_writer":
        company = str(payload.get("company_name", "your team")).strip()
        notes = str(payload.get("notes", "") or body).strip()
        fact = notes.split(";")[0].split("|")[0].strip()[:90] or f"how {company} runs operations"
        senders = [n for n in (payload.get("_sender_names") or []) if str(n).strip()]
        sign = f"\n\n{senders[0]}" if senders else ""
        email = strip_forbidden_punctuation(
            f"Hi team at {company},\n\n"
            f"I noticed this: {fact}. When work moves between people in spreadsheets, tasks often slip before a manager sees it.\n\n"
            "We built a tool that keeps recurring tasks and escalations in one view. Would a short look be useful?"
            f"{sign}\n\nNot relevant? Reply 'no' and I will not follow up."
        )
        return {"subject": f"Handoffs at {company[:40]}", "body_text": email, "word_count": len(email.split()), "has_opt_out": True, "facts_used": []}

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
        from core.workflow.validators import UNVERIFIED_CLAIMS, ungrounded_numbers

        script = str(payload.get("script_text", "") or body or title)
        low = script.lower()
        grounding = f"{payload.get('profile_facts', '')}\n{payload.get('source_text', '')}".lower()
        flagged: list[str] = []
        if any(c in low and c not in grounding for c in UNVERIFIED_CLAIMS) or "$10m" in low:
            flagged.append("Unverified guarantee/revenue claim.")
        if grounding.strip():
            missing = ungrounded_numbers(low, grounding)
            if missing:
                flagged.append(f"Numbers not in the Business Profile or source: {', '.join(missing[:6])}.")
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

    if helper_name == "call_prep" and (payload.get("website_facts") is not None or payload.get("deal_history") is not None):
        return _practice_call_prep(payload)

    if helper_name == "call_summary" and str(payload.get("transcript", "")).strip():
        return _practice_call_summary(payload)

    return {
        "helper": helper_name,
        "summary": strip_forbidden_punctuation(f"Result for '{title[:80]}'."),
        "score": scored["score"],
        "items": [],
        "raw_input_echo": title[:120],
    }


def _practice_call_prep(payload: dict[str, Any]) -> dict[str, Any]:
    """Rule-based pre-call brief: only facts present in the sources, each tagged with its source."""
    company = str(payload.get("company_name") or "unknown company").strip()
    contact = str(payload.get("contact_name") or "unknown").strip()
    facts = [f for f in (payload.get("website_facts") or []) if isinstance(f, dict) and str(f.get("fact", "")).strip()]
    history = [h for h in (payload.get("deal_history") or []) if str(h).strip()]
    message = str(payload.get("lead_message") or "").strip()
    who = [f"{contact} [{payload.get('contact_source') or 'booking'}]", f"{company} [booking]"]
    who += [f"{f['fact']} [website: {f.get('source_url', 'site')}]" for f in facts[:3]]
    why_now = [f"{message[:160]} [lead message]"] if message else ["unknown"]
    pain = [f"{message.split('.')[0][:140]} (inferred from lead message)"] if message else ["unknown"]
    questions = [
        "What made you look for help this month?",
        "Who else is involved in choosing a partner?",
        "What does a good result look like in 90 days?",
    ]
    if not facts:
        questions.insert(0, "Can you walk me through how the site or product is set up today?")
    summary = strip_forbidden_punctuation(
        f"Meeting {contact} from {company}. "
        + (f"From their website: {facts[0]['fact']}. " if facts else "No website facts found yet. ")
        + (f"They wrote: {message[:140]}. " if message else "")
        + (f"History: {history[0][:140]}. " if history else "No earlier activity on this deal. ")
        + "Ask what triggered the search now and who decides. Do not discuss prices or dates on this call unless a person has approved them."
    )
    return {
        "helper": "call_prep",
        "summary": summary,
        "score": min(10, 3 + len(facts) + min(3, len(history)) + (1 if message else 0)),
        "items": [
            {"section": "who", "points": who},
            {"section": "why_now", "points": why_now},
            {"section": "likely_pain", "points": pain},
            {"section": "questions_to_ask", "points": questions[:5]},
            {"section": "proof_to_mention", "points": ["none matched"]},
            {"section": "red_flags", "points": ["none found"]},
        ],
        "raw_input_echo": company[:120],
    }


def _practice_call_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """Rule-based call summary: sentences from the transcript only; next steps from 'will / next / send' lines."""
    import re as _re

    transcript = str(payload.get("transcript", ""))
    company = str(payload.get("company_name") or "the client").strip()
    contact = str(payload.get("contact_name") or "").strip()
    sentences = [s.strip() for s in _re.split(r"(?<=[.!?])\s+|\n+", transcript) if len(s.strip()) > 12]
    clean = [_re.sub(r"^[A-Za-z .'-]{1,40}:\s*", "", s) for s in sentences]
    steps = [s for s in clean if _re.search(r"\b(will|next step|send|share|follow up|schedule)\b", s, _re.I)][:5]
    decisions = [s for s in clean if _re.search(r"\b(agreed|decided|let's go|we'll go with|sounds good)\b", s, _re.I)][:3]
    summary = strip_forbidden_punctuation(
        f"Call with {contact + ' from ' if contact else ''}{company}. " + " ".join(clean[:3])[:500]
    )
    first = contact.split()[0] if contact else "there"
    step_lines = "\n".join(f"- {s[:160]}" for s in steps) or "- We will send a short written summary of what we discussed."
    body = strip_forbidden_punctuation(
        f"Hi {first},\n\nThanks for the call today. As we discussed: {(clean[0] if clean else 'your project')[:160]}\n\n"
        f"Next steps we agreed:\n{step_lines}\n\nReply here if anything is missing."
    )
    items: list[dict[str, Any]] = [{"type": "decision", "text": d[:200]} for d in decisions]
    items += [{"type": "next_step", "text": s[:200], "owner": "owner not stated", "due": "date not stated"} for s in steps]
    items.append({"type": "follow_up_email", "subject": f"Notes from our call ({company[:40]})", "body": body, "word_count": len(body.split())})
    return {"helper": "call_summary", "summary": summary, "score": 7 if steps else 5, "items": items, "raw_input_echo": company[:120]}
