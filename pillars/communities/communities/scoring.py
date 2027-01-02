"""Thread scoring: plain-code trap pre-filter first, then the lead_checker_threads helper, then Gate 2 tier.

Trap types (coding help, homework, self-promo / Show HN, job seekers, memes, news, vendor pitches)
are capped at 3 by rule BEFORE any AI runs, so a model can never lift them into the qualified list.
Traps skip the AI call entirely (cheaper, and the result is deterministic).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import FindRecord, OpportunityRecord, QASetting
from core.workflow.engine import WorkflowEngine

TRAP_CAP = 3

HIRING_CUES: tuple[str, ...] = (
    "hire", "hiring", "looking for a dev", "looking for a developer", "looking for an agency", "looking for someone",
    "need a dev", "need a developer", "need an agency", "need someone", "need help from", "recommend an agency",
    "recommend a developer", "recommend a freelancer", "can anyone recommend", "any recommendations for a",
    "who can", "budget", "paid gig", "will pay", "willing to pay", "quote", "contractor", "freelancer",
    "consultant", "retainer", "agency", "outsource", "white label", "white-label", "dev shop", "partner",
)

_PATTERNS: dict[str, tuple[str, ...]] = {
    "homework": (
        r"\bhomework\b", r"\bassignment\b", r"\bcoursework\b", r"\bprofessor\b", r"\bsemester\b", r"\bexam\b",
        r"\bmy teacher\b", r"\bfor (my )?class\b", r"\bschool project\b", r"\buniversity project\b",
        r"\bcollege project\b", r"\bthesis\b", r"\bfinal year project\b", r"\bbootcamp project\b",
    ),
    "job_seeker": (
        r"\bhire me\b", r"\[for hire\]", r"\bfor hire\b", r"\blooking for (work|a job|job|employment|an internship|gigs)\b",
        r"\bopen to work\b", r"\bmy resume\b", r"\bmy cv\b", r"\bjob hunting\b", r"\bseeking (a )?(job|employment|role)\b",
        r"\bjust got laid off\b", r"\bavailable for (freelance|hire|work)\b", r"\bjunior dev(eloper)? looking\b",
        r"\bhow do i (get|land) (a|my first) (job|client)\b",
    ),
    "vendor_pitch": (
        r"\bwe offer\b", r"\bdm (me |us )?for (rates|pricing|details|a quote)\b", r"\bour services\b", r"\bhire us\b",
        r"\baffordable rates\b", r"\bcontact us\b", r"\boffering my services\b", r"\bi can help you with\b",
        r"\[offer\]", r"\bspecial offer\b", r"\bbook a free (call|audit)\b", r"\bour (rates|packages|pricing) start\b",
    ),
    "vendor_self": (
        r"\bour agency\b", r"\bwe are an? (\w+ )?(agency|dev shop|studio)\b", r"\bwe provide\b", r"\bwe specialize\b",
    ),
    "self_promo": (
        r"^show hn\b", r"^launch hn\b", r"\bshow hn:", r"\bcheck out my\b", r"\bi built this\b", r"\bjust launched\b",
        r"\bwe (just )?launched\b", r"\bfeedback on my (app|tool|saas|product|startup|site)\b", r"\broast my\b",
        r"\bmy side project\b", r"\bproduct hunt\b", r"\bmit licensed\b", r"\bopen[- ]source(d)? (my|our)\b",
        r"\bi made (a|an) (tool|app|extension|saas)\b", r"\bupvote\b",
    ),
    "news": (
        r"\bannounces\b", r"\bannounced\b", r"\bpress release\b", r"\bacquires\b", r"\bacquired by\b", r"\braises \$",
        r"\bfunding round\b", r"\breport finds\b", r"\bsurvey finds\b", r"^breaking:", r"\blaunches new\b",
        r"\breleased today\b", r"\bnow generally available\b",
    ),
    "meme": (
        r"\bmeme\b", r"\bshitpost\b", r"\blmao\b", r"\brofl\b", r"\bjust a joke\b", r"\bfunny\b", r"\bhumor\b",
        r"\bwhen the client\b", r"\bme irl\b", "\U0001F602", "\U0001F923",
    ),
    "coding_help": (
        r"\buseeffect\b", r"\busestate\b", r"\binfinite loop\b", r"\btraceback\b", r"\bstack ?trace\b", r"\bexception\b",
        r"\bsyntax error\b", r"\btypeerror\b", r"\breferenceerror\b", r"\bnullpointer", r"\bsegfault\b",
        r"\bundefined is not\b", r"\bcompile error\b", r"\bnpm (err|install)\b", r"\bpip install\b", r"\bregex\b",
        r"\bwhy does my (code|function|loop|component|query)\b", r"\bhow do i (write|parse|loop|map|filter|debug)\b",
        r"\bmy code\b", r"\bre-?render(s|ing)?\b", r"\bunit test\b", r"\breturns (none|null|undefined)\b",
        r"\bcannot read propert", r"\berror:\s", r"=>", r"\bconsole\.log\b",
    ),
}

# Trap types that a hiring cue can NOT rescue (a job seeker saying "hire me" is still a job seeker).
ALWAYS_TRAP = frozenset({"homework", "job_seeker", "vendor_pitch"})
# A vendor describing itself is fine when it is clearly asking to buy (agencies hiring white-label partners).
STRONG_REQUEST_CUES: tuple[str, ...] = (
    "looking for", "need a ", "need an ", "need someone", "recommend", "who do you use", "who can", "hire a ",
    "hiring a ", "any recommendations", "searching for a", "want to outsource",
)

TRAP_REASONS: dict[str, str] = {
    "homework": "Student homework or coursework, not a buyer.",
    "job_seeker": "Someone looking for work, not someone hiring.",
    "vendor_pitch": "A vendor pitching their own services.",
    "vendor_self": "A vendor describing its own services, with no request to buy.",
    "self_promo": "Self-promotion or a launch post (for example Show HN).",
    "news": "A news article or announcement, not a request.",
    "meme": "A meme or joke with no request.",
    "coding_help": "A coding help question with no hiring or buying request.",
}


@dataclass
class TrapResult:
    is_trap: bool
    category: str = ""
    reason: str = ""
    matched: str = ""


def has_hiring_cue(text: str) -> bool:
    low = text.lower()
    return any(c in low for c in HIRING_CUES)


def prefilter(title: str, body: str = "", *, platform: str = "", url: str = "") -> TrapResult:
    """Plain-code trap check. Order matters: always-traps first, then rescuable traps."""
    title_low = (title or "").strip().lower()
    combined = f"{title_low}\n{(body or '').lower()}"
    if platform == "news":
        return TrapResult(True, "news", TRAP_REASONS["news"] + " (news site)", "news domain")
    if len(re.sub(r"\W", "", combined)) < 12:
        return TrapResult(True, "too_short", "Too little text to judge; nothing to answer.", "")
    hiring = has_hiring_cue(combined)
    strong_request = any(c in combined for c in STRONG_REQUEST_CUES)
    for cat in ("homework", "job_seeker", "vendor_pitch", "vendor_self", "self_promo", "news", "meme", "coding_help"):
        for pat in _PATTERNS[cat]:
            target = title_low if pat.startswith("^") else combined
            m = re.search(pat, target)
            if not m:
                continue
            if cat in ALWAYS_TRAP:
                return TrapResult(True, cat, TRAP_REASONS[cat], m.group(0))
            if cat == "vendor_self":
                if strong_request:
                    break
                return TrapResult(True, cat, TRAP_REASONS[cat], m.group(0))
            if cat in ("self_promo",) and re.search(r"^(show|launch) hn\b|show hn:", title_low):
                return TrapResult(True, cat, TRAP_REASONS[cat], m.group(0))
            if not hiring:
                return TrapResult(True, cat, TRAP_REASONS[cat], m.group(0))
            break  # hiring cue rescues this category; keep checking the others
    return TrapResult(False)


@dataclass
class ScoreResult:
    score: int
    category: str
    reasons: list[str]
    matched_service: str = "none"
    region: str = "global"
    tier: int = 3
    tier_signals: list[str] = field(default_factory=list)
    confidence: float = 0.5
    confidence_reasons: list[str] = field(default_factory=list)
    ai_mode: str = "none"
    trap: str = ""
    warnings: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def min_score_for(db: Session, client_id: str) -> int:
    cfg = db.get(QASetting, client_id)
    return int(cfg.min_intent_score) if cfg is not None else 7


def score_thread(
    db: Session,
    client_id: str,
    *,
    title: str,
    body: str = "",
    platform: str = "web",
    community: str = "",
    url: str = "",
    age_hours: float | None = None,
    find_id: int | None = None,
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> ScoreResult:
    trap = prefilter(title, body, platform=platform, url=url)
    if trap.is_trap:
        return ScoreResult(
            score=2 if trap.category != "too_short" else 1,
            category="trap_or_no_fit",
            reasons=[f"Rule check: {trap.reason}", f"Matched '{trap.matched}'." if trap.matched else "No request found."],
            matched_service="none",
            region="global",
            tier=3,
            tier_signals=["Trap type: " + trap.category],
            confidence=0.9,
            confidence_reasons=["Plain-code trap rule; no AI needed."],
            ai_mode="none",
            trap=trap.category,
            red_flags=[trap.reason],
        )

    run = runner or HelperRunner(db, client_id)
    payload = {
        "platform": platform,
        "community": community,
        "channel_label": community or platform,
        "title": title,
        "body": (body or "")[:3000],
        "url": url,
        "thread_age_hours": age_hours,
    }
    out, ai_mode, warnings = run.run_with_meta("lead_checker_threads", payload, prefer_real=prefer_real)
    score = max(1, min(10, int(out.get("score", 1) or 1)))
    category = str(out.get("category", ""))
    reasons = [str(r) for r in (out.get("reasons") or [])][:6]
    if category == "trap_or_no_fit":
        score = min(score, TRAP_CAP)

    # Gate 2 (tier) is plain code; Gate 1 dedup runs too but community posters rarely share a domain.
    tier = 3
    tier_signals = [str(s) for s in (out.get("tier_signals") or [])][:5]
    try:
        from core.workflow.gates import evaluate_lead_gates

        gate = evaluate_lead_gates(
            db,
            client_id=client_id,
            title=title,
            body=body,
            score=score,
            requested_service=str(out.get("matched_service", "")),
            current_find_id=find_id,
        )
        tier = int(gate.tier)
        tier_signals = list(dict.fromkeys([*gate.tier_signals, *tier_signals]))[:6]
        if gate.dedup_matched and gate.dedup_audit_note:
            reasons.append(gate.dedup_audit_note)
    except Exception as exc:  # noqa: BLE001
        warnings = [*warnings, f"Tier check skipped: {str(exc)[:80]}"]
        tier = 2 if score >= 7 else 3

    if not reasons:
        reasons = ["No specific reason returned."]
    return ScoreResult(
        score=score,
        category=category or ("high_intent" if score >= 7 else "low_intent"),
        reasons=reasons,
        matched_service=str(out.get("matched_service", "none") or "none"),
        region=str(out.get("region", "global") or "global"),
        tier=tier,
        tier_signals=tier_signals,
        confidence=float(out.get("confidence", 0.5) or 0.5),
        confidence_reasons=[str(r) for r in (out.get("confidence_reasons") or [])][:4],
        ai_mode=ai_mode,
        warnings=list(warnings),
        red_flags=[str(r) for r in (out.get("red_flags") or [])][:4],
    )


def watched_service_ids(client_id: str) -> set[str]:
    """Service line ids this client watches communities for (see ServiceLine.community_watch)."""
    try:
        from core.knowledge_base import KnowledgeBase

        profile = KnowledgeBase().get_entity(client_id)
    except Exception:  # noqa: BLE001 - no profile: no gate
        return set()
    return {s.id for s in profile.service_lines if s.community_watch}


def apply_score(
    db: Session,
    engine: WorkflowEngine,
    find: FindRecord,
    result: ScoreResult,
    *,
    min_score: int,
    owner: str = "content_communities",
) -> OpportunityRecord:
    """Persist the score as an Opportunity (qualified / skipped) and keep the details on the Find."""
    score, reasons = result.score, list(result.reasons)
    watched = watched_service_ids(find.client_id)
    if result.ai_mode == "real" and watched and result.matched_service not in watched and score >= min_score:
        # A high score alone is not enough: the thread must be about a service this client sells
        # (e.g. an ad-budget thread must not qualify for a software delivery company).
        score = max(0, min_score - 1)
        reasons.append(f"Not about a service we offer here (matched '{result.matched_service or 'none'}'); kept below the bar.")
    opp = engine.score_find(
        find,
        score=score,
        reasons=reasons,
        matched_service=result.matched_service,
        region=result.region,
        min_score=min_score,
        tier=result.tier,
        tier_signals=result.tier_signals,
        assigned_owner=owner,
    )
    raw = dict(find.raw_json or {})
    raw["score"] = {
        "confidence": result.confidence,
        "confidence_reasons": result.confidence_reasons,
        "category": result.category,
        "trap": result.trap,
        "ai_mode": result.ai_mode,
        "warnings": result.warnings,
    }
    find.raw_json = raw
    db.flush()
    return opp
