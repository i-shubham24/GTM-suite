"""Email sequence (3-4 steps) + 60-second call brief per qualified lead.

Step 1 (L2): <= 110 words, one real personal fact from the lead's own data, exactly one question, opt-out line.
Steps 2-4 (L3-eligible follow-ups): short, same fact, opt-out line, stop when the lead replies.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import FindRecord, OpportunityRecord
from pillar4_outbound.outbound_flow.common import PILLAR, clean_copy

OPT_OUT_RE = re.compile(r"(reply ['\"]?(no|stop|unsubscribe)['\"]?|unsubscribe|opt out|not relevant\?|won't email again|will not (email|follow up))", re.I)
OPT_OUT_LINE = "Not relevant? Reply 'no' and I will not email again."
FOLLOWUP_WAIT_DAYS = (3, 4, 7)


def personal_fact(find: FindRecord) -> str:
    raw = find.raw_json or {}
    facts = [str(f).strip() for f in (raw.get("facts") or []) if str(f).strip()]
    signals = str(raw.get("signals") or "")
    first = facts[0] if facts else signals.split(";")[0].strip()
    return re.sub(r"\s+", " ", first)[:140]


def validate_email_step(client_id: str, text: str, *, step: int, source_text: str, subject: str = "") -> dict[str, Any]:
    from core.workflow.validators import validate_text, word_count

    res = validate_text(client_id=client_id, text=text, kind="email", pillar=PILLAR, source_text=source_text)
    v = list(res.violations)
    if step > 1:
        v = [x for x in v if x["code"] != "personal_fact"] if word_count(text) < 40 else v
    if not OPT_OUT_RE.search(text or ""):
        v.append({"code": "opt_out", "message": "Every email needs an opt-out line."})
    q = (text or "").count("?") - (1 if "not relevant?" in (text or "").lower() else 0)
    if step == 1 and q != 1:
        v.append({"code": "one_question", "message": f"The first email needs exactly one question ({q} found)."})
    if subject and len(subject) > 60:
        v.append({"code": "subject_length", "message": "Keep the subject under 60 characters."})
    return {"passed": not v, "violations": v, "word_count": word_count(text)}


def _ensure_opt_out(text: str) -> str:
    return text if OPT_OUT_RE.search(text) else f"{text.rstrip()}\n\n{OPT_OUT_LINE}"


def _followups(company: str, first: str, fact: str) -> list[dict[str, Any]]:
    hi = f"Hi {first}," if first else "Hi,"
    fact_short = fact.rstrip(".")
    bodies = [
        f"{hi}\n\nQuick follow up on my note about {fact_short[:90].lower()}. Is this on your list for the next few months?\n\n{OPT_OUT_LINE}",
        f"{hi}\n\nOne idea that often helps teams like {company}: put every recurring handoff in one shared view with an owner and a due time, so nothing waits in an inbox. Worth comparing notes?\n\n{OPT_OUT_LINE}",
        f"{hi}\n\nI will stop here so I do not fill your inbox. If handoffs at {company} become a priority later, just reply to this email.\n\n{OPT_OUT_LINE}",
    ]
    subj = [f"Re: handoffs at {company[:30]}", f"An idea for {company[:35]}", f"Closing the loop, {company[:30]}"]
    return [{"step": i + 2, "subject": subj[i], "body": clean_copy(b), "wait_days": FOLLOWUP_WAIT_DAYS[i]} for i, b in enumerate(bodies)]


def call_brief(find: FindRecord, opp: OpportunityRecord, *, prefer_real: bool = False, runner: HelperRunner | None = None, db: Session | None = None, client_id: str = "") -> dict[str, Any]:
    """60-second brief: facts only from the lead's own data, each with its source."""
    raw = find.raw_json or {}
    facts: list[dict[str, str]] = []
    for f in raw.get("facts") or []:
        facts.append({"fact": str(f), "source": raw.get("website") or "website"})
    if raw.get("signals"):
        facts.append({"fact": str(raw["signals"]).split(";")[0], "source": "Apollo record" if find.origin == "live" else "practice sample record"})
    brief = {
        "who": f"{raw.get('contact_name', '')}, {raw.get('contact_title', '')} at {raw.get('company_name', '')}".strip(", "),
        "company": {"name": raw.get("company_name", ""), "industry": raw.get("industry", ""), "employees": raw.get("employees"), "country": raw.get("country", ""), "website": raw.get("website", "")},
        "facts": facts[:4],
        "opener": f"I am calling because {personal_fact(find).lower()}, and we help teams keep those handoffs on time.",
        "question": "How do you track who owns each handoff today?",
        "likely_objection": "We already use a spreadsheet. Answer: ask what happens when the owner is away, then offer a short look.",
        "score": opp.score,
        "ai_mode": "none",
    }
    if prefer_real and db is not None and client_id:
        run = runner or HelperRunner(db, client_id)
        out, ai_mode, _w = run.run_with_meta("call_prep", {"title": brief["who"], "body": "; ".join(f["fact"] for f in facts), "company_name": raw.get("company_name", "")}, prefer_real=True)
        if ai_mode == "real" and out.get("summary"):
            brief["ai_summary"] = str(out["summary"])[:800]
            brief["ai_mode"] = "real"
    return brief


def write_sequence(db: Session, client_id: str, find: FindRecord, opp: OpportunityRecord, *, prefer_real: bool = True, runner: HelperRunner | None = None, note: str = "") -> dict[str, Any]:
    raw = find.raw_json or {}
    company = str(raw.get("company_name") or "your team")
    first = str(raw.get("first_name") or "")
    fact = personal_fact(find)
    payload = {
        "company_name": company, "contact_name": raw.get("contact_name", ""), "first_name": first, "title": raw.get("contact_title", ""),
        "industry": raw.get("industry", ""), "notes": fact, "matched_service": opp.matched_service, "score": opp.score,
        "rules": "Max 110 words. Use this one personal fact. Exactly one question. Opt-out line. No links, prices, dates or em dashes.",
    }
    if note.strip():
        payload["fix_note"] = note.strip()[:400]
    run = runner or HelperRunner(db, client_id)
    out, ai_mode, warnings = run.run_with_meta("email_writer", payload, prefer_real=prefer_real)
    body = clean_copy(str(out.get("body_text") or ""))
    if first:
        body = re.sub(r"^Hi team at [^,\n]+,", f"Hi {first},", body)
    body = _ensure_opt_out(body)
    subject = clean_copy(str(out.get("subject") or f"Handoffs at {company[:40]}"))[:80]
    source = f"{find.title}\n{find.body}\n{fact}"
    step1 = {"step": 1, "subject": subject, "body": body, "wait_days": 0, "checks": validate_email_step(client_id, body, step=1, source_text=source, subject=subject)}
    steps = [step1]
    for f in _followups(company, first, fact):
        f["checks"] = validate_email_step(client_id, f["body"], step=f["step"], source_text=source, subject=f["subject"])
        steps.append(f)
    return {
        "steps": steps,
        "ai_mode": ai_mode,
        "warnings": list(warnings),
        "confidence": float(out.get("confidence", 0.5) or 0.5),
        "confidence_reasons": list(out.get("confidence_reasons") or []),
        "personal_fact": fact,
        "source_text": source[:3000],
        "call_brief": call_brief(find, opp, prefer_real=prefer_real, runner=run, db=db, client_id=client_id),
    }
