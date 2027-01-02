"""Job scoring (L3): plain-code trap pre-filter, then lead_checker_jobs, then budget / region / client signals.

Traps (full-time / W2 / payroll roles, clerical or data entry, call centre, unpaid / volunteer / internship,
student homework, out-of-scope crafts) are capped at 3 by rule BEFORE any AI runs, so a model can never lift
them into the Freelance teammate's list. Only jobs scoring >= the client's minimum (default 7) qualify.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import FindRecord, OpportunityRecord
from core.workflow.engine import WorkflowEngine
from pillars.jobs.jobs_flow.common import OWNER, get_settings
from pillars.jobs.jobs_flow.money import fmt_with_usd, is_known, job_currency, to_usd

TRAP_CAP = 3

_TRAPS: dict[str, tuple[str, ...]] = {
    "employment": (
        r"\bfull[- ]time\b", r"\bw-?2\b", r"\bpayroll\b", r"\bsalaried\b", r"\bbenefits package\b",
        r"\bpermanent role\b", r"\bin[- ]office\b", r"\bjoin our (product )?team as\b",
    ),
    "clerical": (
        r"\bdata entry\b", r"\bclerk\b", r"\bclerical\b", r"\bcopy[- ]paste\b", r"\bcall cent(er|re)\b",
        r"\bvirtual assistant\b", r"\bcustomer support (agent|specialist)\b", r"\btranscription\b",
        r"\bchargeback\b", r"\bach settlement\b", r"\breconciliation\b",
    ),
    "unpaid": (r"\bunpaid\b", r"\bvolunteer\b", r"\bfor (exposure|equity only)\b", r"\bno budget\b", r"\bfree work\b", r"\bportfolio piece\b", r"\bgreat for your portfolio\b"),
    "student": (
        r"\binternship\b", r"\bintern\b", r"\bstudent project\b", r"\bhomework\b", r"\b(my|university|college|school|class) assignment\b",
        r"\bthesis\b", r"\bcoursework\b", r"\bcollege project\b", r"\bschool project\b",
    ),
    "out_of_scope": (r"\billustrator\b", r"\blogo (design|illustration)\b", r"\bon-site technician\b", r"\bcable installer\b", r"\bvoice ?over\b", r"\btranslation\b"),
}
# A contract role at an agency-friendly company is not an employment trap ("contract, open to external agency").
_CONTRACT_RESCUE = re.compile(r"\b(contract role|open to (an )?external agency|open to agencies|contract basis|freelance contract)\b", re.IGNORECASE)

TRAP_REASONS: dict[str, str] = {
    "employment": "Full-time, W2 or payroll employment, not a freelance project.",
    "clerical": "Clerical, data entry or call-centre work we do not offer.",
    "unpaid": "Unpaid, volunteer or no-budget work.",
    "student": "Student, internship or homework request, not a buyer.",
    "out_of_scope": "A craft or service outside our offer.",
}


@dataclass
class TrapResult:
    is_trap: bool
    category: str = ""
    reason: str = ""
    matched: str = ""


def prefilter(
    title: str, body: str = "", *, job_type: str = "", budget_max: float | None = None, budget_type: str = "", currency: str = "USD"
) -> TrapResult:
    text = f"{title}\n{body}".lower()
    jt = (job_type or "").lower()
    if jt in ("full_time", "internship", "volunteer"):
        cat = {"full_time": "employment", "internship": "student", "volunteer": "unpaid"}[jt]
        return TrapResult(True, cat, TRAP_REASONS[cat], f"job type {jt}")
    rescued = bool(_CONTRACT_RESCUE.search(text))
    for cat in ("unpaid", "student", "employment", "clerical", "out_of_scope"):
        for pat in _TRAPS[cat]:
            m = re.search(pat, text)
            if not m:
                continue
            if cat == "employment" and rescued:
                break
            return TrapResult(True, cat, TRAP_REASONS[cat], m.group(0))
    usd_max = to_usd(budget_max, currency)
    if budget_type in ("fixed", "unspecified") and usd_max is not None and 0 < usd_max < 50:
        return TrapResult(True, "tiny_budget", f"Budget is {fmt_with_usd(budget_max, currency)}, under $50; not worth a proposal.", "budget")
    return TrapResult(False)


def budget_band(budget_min: float | None, budget_max: float | None, budget_type: str = "", currency: str = "USD") -> str:
    """Plain budget bands for win-rate reporting, judged on the approximate USD value. Hourly jobs get their own band."""
    if not is_known(currency):
        return "unknown"
    budget_min, budget_max = to_usd(budget_min, currency), to_usd(budget_max, currency)
    bt = (budget_type or "").lower()
    if bt == "hourly":
        top = budget_max or budget_min or 0
        return "hourly_under_30" if top < 30 else "hourly_30_plus"
    top = budget_max or budget_min
    if not top:
        return "unknown"
    if top < 250:
        return "under_250"
    if top < 1000:
        return "250_1k"
    if top < 5000:
        return "1k_5k"
    return "5k_plus"


BAND_LABELS: dict[str, str] = {
    "under_250": "Under $250",
    "250_1k": "$250 to $1k",
    "1k_5k": "$1k to $5k",
    "5k_plus": "$5k and up",
    "hourly_under_30": "Hourly under $30",
    "hourly_30_plus": "Hourly $30 and up",
    "unknown": "Budget not stated",
}

_REGION_ALIASES: dict[str, str] = {
    "united states": "US", "usa": "US", "us": "US", "america": "US", "united kingdom": "UK", "uk": "UK", "england": "UK",
    "canada": "CA", "australia": "AU", "germany": "DE", "netherlands": "NL", "ireland": "IE", "new zealand": "NZ",
    "france": "EU", "spain": "EU", "italy": "EU", "europe": "EU", "sweden": "EU", "denmark": "EU",
}


def region_code(region: str) -> str:
    key = (region or "").strip().lower()
    return _REGION_ALIASES.get(key, key.upper()[:3] if key else "")


@dataclass
class Signals:
    adjust: int = 0
    reasons: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)


def job_signals(job: dict[str, Any], target_regions: list[str]) -> Signals:
    """Budget, region and client-history signals (plain code). Adjusts the AI score by at most +1 / -2."""
    s = Signals()
    bt = str(job.get("budget_type") or "").lower()
    cur = job_currency(job)
    top = job.get("budget_max") or job.get("budget_min")
    usd = to_usd(top, cur) if top else None
    shown = fmt_with_usd(top, cur) if top else ""
    if top and usd is None:
        s.reasons.append(f"Budget is {shown}; size not judged.")
    elif bt == "hourly" and top:
        if usd < 15:
            s.adjust -= 1
            s.red_flags.append(f"Hourly rate up to {shown} is very low.")
        elif usd >= 35:
            s.reasons.append(f"Healthy hourly rate (up to {shown}).")
    elif top:
        if usd < 150:
            s.adjust -= 1
            s.red_flags.append(f"Small budget ({shown}).")
        elif usd >= 1000:
            s.reasons.append(f"Budget up to {shown}.")
    else:
        s.reasons.append("Budget not stated.")
    code = region_code(str(job.get("client_region") or ""))
    if code:
        if code in {r.upper() for r in target_regions}:
            s.reasons.append(f"Client region {code} is a target region.")
        else:
            s.adjust -= 1
            s.red_flags.append(f"Client region {code} is outside the target regions.")
    if job.get("client_payment_verified") is False:
        s.adjust -= 1
        s.red_flags.append("Client payment method is not verified.")
    hires = job.get("client_hires")
    if isinstance(hires, int) and hires > 0:
        s.reasons.append(f"Client has hired {hires} time(s) before.")
        if hires >= 5:
            s.adjust += 1
    s.adjust = max(-2, min(1, s.adjust))
    return s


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
    budget_band: str = "unknown"
    warnings: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def score_job(
    db: Session,
    client_id: str,
    job: dict[str, Any],
    *,
    find_id: int | None = None,
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> ScoreResult:
    title = str(job.get("title") or "")
    body = str(job.get("body") or job.get("description") or "")
    cur = job_currency(job)
    band = budget_band(job.get("budget_min"), job.get("budget_max"), str(job.get("budget_type") or ""), cur)
    trap = prefilter(
        title, body, job_type=str(job.get("job_type") or ""), budget_max=job.get("budget_max"),
        budget_type=str(job.get("budget_type") or ""), currency=cur,
    )
    if trap.is_trap:
        return ScoreResult(
            score=1 if trap.category in ("unpaid", "student") else 2,
            category="trap_or_no_fit",
            reasons=[f"Rule check: {trap.reason}", f"Matched '{trap.matched}'."],
            tier=3,
            tier_signals=["Trap type: " + trap.category],
            confidence=0.92,
            confidence_reasons=["Plain-code trap rule; no AI needed."],
            ai_mode="none",
            trap=trap.category,
            budget_band=band,
            red_flags=[trap.reason],
        )

    settings = get_settings(db, client_id)
    run = runner or HelperRunner(db, client_id)
    payload = {
        "platform": job.get("platform", ""),
        "title": title,
        "body": body[:3000],
        "budget_label": job.get("budget_label", ""),
        "budget_currency": cur,
        "budget_max_usd_estimate": round(to_usd(job.get("budget_max") or job.get("budget_min"), cur) or 0) or None,
        "budget_type": job.get("budget_type", ""),
        "client_region": job.get("client_region", ""),
        "client_payment_verified": job.get("client_payment_verified"),
        "client_hires": job.get("client_hires"),
        "skills": job.get("skills", []),
    }
    out, ai_mode, warnings = run.run_with_meta("lead_checker_jobs", payload, prefer_real=prefer_real)
    ai_score = max(1, min(10, int(out.get("score", 1) or 1)))
    reasons = [str(r) for r in (out.get("reasons") or [])][:5]
    red_flags = [str(r) for r in (out.get("red_flags") or [])][:4]
    category = str(out.get("category", ""))
    sig = job_signals(job, list(settings.get("target_regions") or []))
    score = max(1, min(10, ai_score + sig.adjust))
    if category == "trap_or_no_fit":
        score = min(score, TRAP_CAP)
    reasons += sig.reasons
    red_flags += sig.red_flags
    if sig.adjust:
        reasons.append(f"Signals moved the score {'+' if sig.adjust > 0 else ''}{sig.adjust} (from {ai_score}).")

    tier = 3
    tier_signals = [str(s) for s in (out.get("tier_signals") or [])][:4]
    try:
        from core.workflow.gates import evaluate_lead_gates

        gate = evaluate_lead_gates(
            db, client_id=client_id, title=title, body=body, score=score,
            requested_service=str(out.get("matched_service", "")), current_find_id=find_id,
            budget_usd=to_usd(job.get("budget_max"), cur) if job.get("budget_max") and str(job.get("budget_type")) != "hourly" else None,
        )
        tier = int(gate.tier)
        tier_signals = list(dict.fromkeys([*gate.tier_signals, *tier_signals]))[:6]
    except Exception as exc:  # noqa: BLE001
        warnings = [*warnings, f"Tier check skipped: {str(exc)[:80]}"]
        tier = 2 if score >= 7 else 3

    return ScoreResult(
        score=score,
        category=category or ("high_intent" if score >= 7 else "low_intent"),
        reasons=reasons or ["No specific reason returned."],
        matched_service=str(out.get("matched_service", "none") or "none"),
        region=str(job.get("client_region") or out.get("region") or "global"),
        tier=tier,
        tier_signals=tier_signals,
        confidence=float(out.get("confidence", 0.5) or 0.5),
        confidence_reasons=[str(r) for r in (out.get("confidence_reasons") or [])][:4],
        ai_mode=ai_mode,
        budget_band=band,
        warnings=list(warnings),
        red_flags=red_flags,
    )


def apply_score(db: Session, engine: WorkflowEngine, find: FindRecord, result: ScoreResult, *, min_score: int) -> OpportunityRecord:
    opp = engine.score_find(
        find,
        score=result.score,
        reasons=result.reasons,
        matched_service=result.matched_service,
        region=result.region,
        min_score=min_score,
        tier=result.tier,
        tier_signals=result.tier_signals,
        assigned_owner=OWNER,
    )
    raw = dict(find.raw_json or {})
    raw["budget_band"] = result.budget_band
    raw["score"] = {
        "confidence": result.confidence,
        "confidence_reasons": result.confidence_reasons,
        "category": result.category,
        "trap": result.trap,
        "ai_mode": result.ai_mode,
        "warnings": result.warnings,
        "red_flags": result.red_flags,
    }
    find.raw_json = raw
    db.flush()
    return opp
