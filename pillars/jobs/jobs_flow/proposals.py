"""Proposal drafting (L2), copy-ready payloads, manual "mark submitted" and status tracking.

Submitting is ALWAYS manual (L1): automated bidding breaks platform rules. A person copies the proposal,
submits it on the platform, then pastes the proposal URL; that is recorded as a Send with
``send_mode="manual"``. Later statuses (viewed / replied / interview / hired / lost) update an Outcome.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine, validate_transition
from pillars.jobs.jobs_flow.common import (
    OWNER,
    PILLAR,
    TASK_PROPOSAL,
    WORKFLOW,
    clean_copy,
    iso,
    platform_label,
    utcnow,
)

MAX_WORDS = 180
AMC_RE = re.compile(r"\b(amc|monthly|maintenance|retainer|ongoing support|support plan|care plan)\b", re.IGNORECASE)
_PRICE_STRIP = re.compile(r"\(?\s*(?:US\$|USD\s?|[$€£₹])\s?\d[\d,]*(?:\.\d+)?\s?[kK]?(?:\s*(?:\+|-|to)\s*(?:US\$|USD\s?|[$€£₹])?\s?\d[\d,]*(?:\.\d+)?\s?[kK]?)*(?:\s*/\s*(?:mo|month|hr|hour))?\s*\)?")

TRACK_STATUSES: tuple[str, ...] = ("submitted", "viewed", "replied", "interview", "hired", "lost")

SUBMIT_STEPS: dict[str, list[str]] = {
    "upwork": ["Open the job on Upwork.", "Click 'Apply now' and paste the proposal into the cover letter.", "Set your rate and answer any screening questions yourself.", "Submit, then open 'My proposals', copy the proposal link and paste it here."],
    "freelancer": ["Open the project on Freelancer.com.", "Click 'Place a bid' and paste the proposal.", "Set your bid amount and delivery time yourself.", "Place the bid, then paste the project or bid link here."],
    "fiverr": ["Open the Brief on Fiverr.", "Click 'Send offer' and paste the proposal.", "Pick the gig and price yourself.", "Send, then paste the Brief or offer link here."],
}
DEFAULT_STEPS = ["Open the job.", "Paste the proposal and set the price yourself.", "Submit, then paste the proposal link here."]


@dataclass
class ProposalCheck:
    passed: bool
    violations: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    word_count: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_proposal(db: Session | None, client_id: str, text: str, *, source_text: str = "", has_case_study: bool = True) -> ProposalCheck:
    """Core hard validators (kind=bid: 180 words, prices, dates, links, placeholders, facts, client) + proposal rules."""
    from core.workflow.validators import validate_text, word_count

    extra: list[str] = []
    if db is not None:
        from core.db.models import EntityRecord

        ent = db.get(EntityRecord, client_id)
        extra = list((ent.reply_rules_json or {}).get("banned_phrases", [])) if ent else []
    res = validate_text(client_id=client_id, text=text, kind="bid", pillar=PILLAR, source_text=source_text, extra_banned=extra)
    v = list(res.violations)
    q = (text or "").count("?")
    if q == 0:
        v.append({"code": "one_question", "message": "End with one question to the client."})
    elif q > 1:
        v.append({"code": "one_question", "message": f"{q} questions; keep exactly one so the client answers it."})
    if not AMC_RE.search(text or ""):
        v.append({"code": "amc_upsell", "message": "Add the monthly support (AMC) offer in one line."})
    warnings: list[str] = []
    if not has_case_study:
        warnings.append("No real case study matches this service yet; add one to the Business Profile to make proposals stronger.")
    wc = word_count(text)
    if wc < 60:
        warnings.append(f"Only {wc} words; most winning proposals are 90 to 180 words.")
    return ProposalCheck(passed=not v, violations=v, warnings=warnings, word_count=wc)


def _load(db: Session, client_id: str, opp_id: int) -> tuple[OpportunityRecord, FindRecord]:
    opp = verify_client_record(db, OpportunityRecord, opp_id, client_id)
    if opp is None or opp.pillar != PILLAR:
        raise KeyError(f"Job {opp_id} not found for this client")
    find = db.get(FindRecord, opp.find_id)
    if find is None:
        raise KeyError(f"Job {opp_id} has no source record")
    return opp, find


def inbox_for(db: Session, client_id: str, opp_id: int) -> InboxItemRecord | None:
    return db.scalars(scoped_select(InboxItemRecord, client_id, InboxItemRecord.opportunity_id == opp_id)).first()


def match_case_study(client_id: str, text: str, service: str) -> Any:
    """Highest-relevance usable (non-placeholder, approved) case study, or None."""
    try:
        from core.knowledge_base import KnowledgeBase

        return KnowledgeBase().match_case_study(client_id, text, service_line=service if service not in ("", "none", "general") else None)
    except Exception:  # noqa: BLE001
        return None


def write_proposal(
    db: Session,
    client_id: str,
    find: FindRecord,
    opp: OpportunityRecord,
    *,
    note: str = "",
    previous: str = "",
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> tuple[str, str, dict[str, Any], Any]:
    raw = find.raw_json or {}
    cs = match_case_study(client_id, f"{find.title} {find.body}", opp.matched_service)
    body_for_writer = _PRICE_STRIP.sub(" ", find.body or "")
    payload: dict[str, Any] = {
        "platform": find.platform,
        "platform_label": platform_label(find.platform),
        "title": find.title,
        "body": re.sub(r"\s+", " ", body_for_writer).strip()[:2500],
        "matched_service": cs.service_line if cs else opp.matched_service,
        "score": opp.score,
        "budget_label": raw.get("budget_label", ""),
        "client_region": raw.get("client_region", ""),
        "case_study": {"id": cs.id, "title": cs.title, "problem": cs.problem, "outcome_metric": cs.outcome_metric} if cs else None,
        "_case_studies": [{"id": cs.id, "service_line": cs.service_line, "title": cs.title, "outcome_metric": cs.outcome_metric}] if cs else [],
        "rules": (
            "Max 180 words. Open on the client's actual problem. 2-3 line plan. Cite only the case study given. "
            "One line offering monthly support (AMC). End with exactly one question. No prices, no dates, no links, no em dashes."
        ),
    }
    if note.strip():
        payload["fix_note"] = note.strip()[:500]
        payload["previous_draft"] = previous[:1500]
    run = runner or HelperRunner(db, client_id)
    out, ai_mode, warnings = run.run_with_meta("bid_writer", payload, prefer_real=prefer_real)
    text = clean_copy(str(out.get("proposal_text") or ""))
    svc_id = str(payload["matched_service"] or "")
    if svc_id and "_" in svc_id:
        text = text.replace(f"current {svc_id.replace('_', ' ')}", "current setup")  # never show internal ids
    source = f"{find.title}\n{find.body}"
    check = validate_proposal(db, client_id, text, source_text=source, has_case_study=cs is not None)
    checks = {
        "confidence": float(out.get("confidence", 0.5) or 0.5),
        "confidence_reasons": list(out.get("confidence_reasons") or []),
        "violations": check.violations,
        "validator_warnings": check.warnings,
        "warnings": list(warnings),
        "passed": check.passed,
        "word_count": check.word_count,
        "case_study_id": cs.id if cs else "",
        "case_study_title": cs.title if cs else "",
        "source_text": source[:3000],
        "fix_note": note.strip()[:500] if note else "",
    }
    return text, ai_mode, checks, cs


def draft_proposal(
    db: Session,
    client_id: str,
    opp_id: int,
    *,
    note: str = "",
    force: bool = False,
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> InboxItemRecord:
    """Draft (or redraft with a note) and place the proposal in the Inbox (L2). Never submits."""
    cid = require_client_id(client_id)
    opp, find = _load(db, cid, opp_id)
    engine = WorkflowEngine(db, cid)
    existing = inbox_for(db, cid, opp.id)
    if opp.status in ("sent", "replied", "won", "lost"):
        raise ValueError("This proposal is already submitted; a new draft would not change it.")
    if opp.status == "skipped":
        if not force:
            raise ValueError("This job scored below the bar. Use 'Draft anyway' if a person decided it is worth a bid.")
        validate_transition("skipped", "qualified")
        opp.status = "qualified"
        opp.reasons_json = [*list(opp.reasons_json or []), "A person chose to bid on this job anyway."]
    if opp.status == "found":
        raise ValueError("Score this job before drafting.")

    # A template (practice) draft is not worth revising: let the AI write fresh instead of
    # polishing sample text (same fix as Communities replies).
    previous = (
        ((existing.edited_text or "").strip() or existing.draft_text)
        if existing and (existing.ai_mode != "practice" or (existing.edited_text or "").strip())
        else ""
    )
    text, ai_mode, checks, cs = write_proposal(db, cid, find, opp, note=note, previous=previous, prefer_real=prefer_real, runner=runner)
    flags = sorted({v["code"] for v in checks["violations"]})
    if existing is None:
        draft = engine.save_draft(opp, kind="bid", text=text, ai_mode=ai_mode, checks_passed=checks)
        item = engine.push_to_inbox(
            opp, draft, assignee=OWNER, priority=3 if opp.score >= 9 else 5,
            channel_label=platform_label(find.platform), safety_flags=flags,
            matched_case_study_id=cs.id if cs else "", workflow_name=WORKFLOW,
            auto_dispatch_if_earned=False,  # proposals are submitted by a person, always
            task_key=TASK_PROPOSAL,
        )
        item.automation_level = "L2"
        db.flush()
        return item

    draft = db.get(DraftRecord, existing.draft_id) if existing.draft_id else None
    if draft is None:
        draft = engine.save_draft(opp, kind="bid", text=text, ai_mode=ai_mode, checks_passed=checks)
        existing.draft_id = draft.id
    else:
        draft.text = text
        draft.versions_json = [*list(draft.versions_json or []), text][-10:]
        draft.ai_mode = ai_mode
        draft.checks_passed_json = checks
        if opp.status in ("rejected", "qualified"):
            validate_transition(opp.status, "drafted")
            opp.status = "drafted"
    if opp.status in ("drafted", "rejected", "approved"):
        if opp.status == "approved":
            opp.status = "in_inbox"  # a redraft needs a fresh approval
        else:
            validate_transition(opp.status, "in_inbox")
            opp.status = "in_inbox"
    existing.draft_text = text
    existing.edited_text = ""
    existing.ai_mode = ai_mode
    existing.decision = "pending"
    existing.violations_json = checks["violations"]
    existing.safety_flags_json = flags
    existing.matched_case_study_id = cs.id if cs else ""
    existing.confidence = round(float(checks["confidence"]), 3)
    existing.automation_level = "L2"
    db.flush()
    return existing


# ---------------------------------------------------------------- review, copy, submit


def _final_text(item: InboxItemRecord) -> str:
    return (item.edited_text or "").strip() or (item.draft_text or "")


def item_parts(db: Session, client_id: str, inbox_id: int) -> tuple[InboxItemRecord, OpportunityRecord, FindRecord]:
    item = verify_client_record(db, InboxItemRecord, inbox_id, client_id)
    if item is None or (item.pillar or "") != PILLAR or item.opportunity_id is None:
        raise KeyError(f"Proposal {inbox_id} not found for this client")
    opp, find = _load(db, client_id, item.opportunity_id)
    return item, opp, find


def save_edit(db: Session, client_id: str, inbox_id: int, text: str, editor: str = "operator") -> InboxItemRecord:
    item, _opp, find = item_parts(db, client_id, inbox_id)
    clean = clean_copy(text)
    if not clean:
        raise ValueError("The proposal cannot be empty.")
    try:
        from core.workflow.accuracy import record_edit_pair

        record_edit_pair(db, item, before=item.draft_text, after=clean, editor=editor)
    except Exception:  # noqa: BLE001
        pass
    item.edited_text = clean
    check = validate_proposal(db, client_id, clean, source_text=f"{find.title}\n{find.body}", has_case_study=bool(item.matched_case_study_id))
    item.violations_json = check.violations
    item.safety_flags_json = sorted({v["code"] for v in check.violations})
    db.flush()
    return item


def approve_proposal(db: Session, client_id: str, inbox_id: int, by: str = "operator") -> InboxItemRecord:
    """L2 approve: the text is ready to copy. Submitting stays manual."""
    item, opp, find = item_parts(db, client_id, inbox_id)
    if opp.status in ("approved", "sent", "replied", "won", "lost"):
        return item
    check = validate_proposal(db, client_id, _final_text(item), source_text=f"{find.title}\n{find.body}", has_case_study=bool(item.matched_case_study_id))
    if not check.passed:
        codes = ", ".join(sorted({v["code"] for v in check.violations}))
        raise ValueError(f"Fix the proposal first ({codes}).")
    validate_transition(opp.status, "approved")
    opp.status = "approved"
    item.decision = "approved"
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return item


def skip_proposal(db: Session, client_id: str, inbox_id: int, reason: str = "Skipped", by: str = "operator") -> InboxItemRecord:
    item, opp, _find = item_parts(db, client_id, inbox_id)
    if opp.status in ("sent", "replied", "won", "lost"):
        raise ValueError("Already submitted; it cannot be skipped.")
    validate_transition(opp.status, "rejected")
    opp.status = "rejected"
    item.decision = "rejected"
    item.reason = reason[:500]
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return item


def copy_payload(db: Session, client_id: str, inbox_id: int, *, copied_by: str = "", record: bool = True) -> dict[str, Any]:
    item, opp, find = item_parts(db, client_id, inbox_id)
    text = _final_text(item)
    check = validate_proposal(db, client_id, text, source_text=f"{find.title}\n{find.body}", has_case_study=bool(item.matched_case_study_id))
    stopped = ""
    try:
        from core.workflow.accuracy import is_sending_stopped, is_workflow_paused

        if is_sending_stopped(db):
            stopped = "Stop all sending is on. Do not submit until it is turned off."
        elif is_workflow_paused(db, client_id, WORKFLOW):
            stopped = "Jobs is paused. Do not submit until it is resumed."
    except Exception:  # noqa: BLE001
        pass
    if record:
        res = dict(item.publish_result_json or {})
        res["copied_at"] = iso(utcnow())
        res["copied_by"] = copied_by
        item.publish_result_json = res
        db.flush()
    return {
        "inbox_id": item.id,
        "opportunity_id": opp.id,
        "proposal_text": text,
        "job_url": find.url,
        "open_label": f"Open job on {platform_label(find.platform)}" if find.url else "No link (open the alert email)",
        "platform": find.platform,
        "platform_label": platform_label(find.platform),
        "title": find.title,
        "submit_steps": SUBMIT_STEPS.get(find.platform, DEFAULT_STEPS),
        "word_count": check.word_count,
        "violations": check.violations,
        "warnings": check.warnings,
        "ready": check.passed and not stopped,
        "sending_stopped": bool(stopped),
        "stopped_reason": stopped,
        "send_mode": "manual",
        "origin": find.origin,
        "ai_mode": item.ai_mode,
    }


def _tracker(db: Session, client_id: str, opp_id: int) -> OutcomeRecord | None:
    rows = db.scalars(scoped_select(OutcomeRecord, client_id, OutcomeRecord.opportunity_id == opp_id).order_by(OutcomeRecord.id.desc())).all()
    return next((r for r in rows if (r.metadata_json or {}).get("kind") == "proposal_tracker"), None)


def mark_submitted(db: Session, client_id: str, inbox_id: int, proposal_url: str, *, submitted_by: str = "operator", final_text: str = "") -> dict[str, Any]:
    """A person submitted the proposal on the platform: record a manual Send and start tracking."""
    cid = require_client_id(client_id)
    item, opp, find = item_parts(db, cid, inbox_id)
    url = (proposal_url or "").strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise ValueError("Paste the full link to your submitted proposal (it starts with https://).")
    prior = db.scalars(scoped_select(SendRecord, cid, SendRecord.inbox_item_id == item.id, SendRecord.live_url != "").order_by(SendRecord.id.desc())).first()
    if prior is not None:
        if prior.live_url == url:
            return {"send_id": prior.id, "status": opp.status, "duplicate": True, "warnings": ["Already marked as submitted with this link."]}
        raise ValueError("This proposal is already marked as submitted with a different link.")
    if opp.status not in ("in_inbox", "approved", "handed_off"):
        raise ValueError("Draft and review the proposal before marking it submitted.")
    if final_text.strip() and final_text.strip() != _final_text(item):
        save_edit(db, cid, item.id, final_text, editor=submitted_by)
    warnings: list[str] = []
    host_ok = {"upwork": "upwork.com", "freelancer": "freelancer.", "fiverr": "fiverr.com"}.get(find.platform)
    if host_ok and host_ok not in url.lower():
        warnings.append(f"The link is not on {platform_label(find.platform)}; check it is your proposal link.")
    engine = WorkflowEngine(db, cid)
    send = engine.record_send(opp, channel=find.platform, send_mode="manual", inbox_item=item, live_url=url)
    send.idempotency_key = f"jobs:{item.id}:manual"
    item.reviewed_by = submitted_by or item.reviewed_by
    item.decided_at = item.decided_at or utcnow()
    res = dict(item.publish_result_json or {})
    res.update({"submitted_by": submitted_by, "proposal_url": url, "job_url": find.url, "submitted_at": iso(utcnow())})
    item.publish_result_json = res
    tracker = OutcomeRecord(
        client_id=cid, send_id=send.id, opportunity_id=opp.id, replied=False,
        metadata_json={
            "kind": "proposal_tracker", "status": "submitted", "inbox_id": item.id, "proposal_url": url, "job_url": find.url,
            "platform": find.platform, "service": opp.matched_service, "budget_band": (find.raw_json or {}).get("budget_band", "unknown"),
            "submitted_by": submitted_by, "history": [{"status": "submitted", "at": iso(utcnow()), "by": submitted_by}],
        },
    )
    db.add(tracker)
    db.flush()
    return {"send_id": send.id, "tracker_id": tracker.id, "status": opp.status, "send_mode": "manual", "proposal_url": url, "duplicate": False, "warnings": warnings}


def update_status(db: Session, client_id: str, opp_id: int, status: str, *, by: str = "operator", won_value: float = 0.0, note: str = "") -> dict[str, Any]:
    """viewed / replied / interview / hired / lost. Hired creates a review-request task."""
    cid = require_client_id(client_id)
    if status not in TRACK_STATUSES or status == "submitted":
        raise ValueError(f"Status must be one of: {', '.join(s for s in TRACK_STATUSES if s != 'submitted')}.")
    opp, find = _load(db, cid, opp_id)
    tracker = _tracker(db, cid, opp.id)
    if tracker is None:
        raise ValueError("Mark the proposal as submitted first.")
    meta = dict(tracker.metadata_json or {})
    if meta.get("status") in ("hired", "lost") and status != meta.get("status"):
        raise ValueError(f"This proposal is already closed as {meta['status']}.")
    target = {"replied": "replied", "interview": "replied", "hired": "won", "lost": "lost"}.get(status)
    if target and opp.status != target:
        if target == "won" and opp.status not in ("sent", "replied"):
            raise ValueError("Only a submitted proposal can be marked hired.")
        validate_transition(opp.status, target)
        opp.status = target
    meta["status"] = status
    meta["history"] = [*list(meta.get("history") or []), {"status": status, "at": iso(utcnow()), "by": by, "note": note[:300]}]
    tracker.metadata_json = meta
    if status in ("replied", "interview", "hired"):
        tracker.replied = True
    if status == "interview":
        tracker.call_booked = True
    if status == "hired" and won_value > 0:
        tracker.won_value = float(won_value)
    task_id = None
    if status == "hired":
        from pillars.jobs.jobs_flow.team_tasks import create_task

        task, _ = create_task(
            db, cid, pillar=PILLAR, kind="review_request", owner=OWNER, ref=f"opp:{opp.id}",
            title=f"Ask for a review after the job: {find.title[:80]}",
            details={"platform": find.platform, "template": review_request_template(find.platform)},
            dedupe_key=f"review:{opp.id}",
        )
        task_id = task.id
    db.flush()
    return {"opportunity_id": opp.id, "status": status, "workflow_status": opp.status, "review_task_id": task_id}


def review_request_template(platform: str) -> str:
    where = platform_label(platform)
    return (
        f"Thanks again for working with us. If you were happy with the result, a short review on {where} would help us a lot. "
        "One or two lines on what changed for you is perfect."
    )


def win_rates(db: Session, client_id: str) -> dict[str, Any]:
    """Win rate by service and by budget band from proposal trackers. win_rate = hired / submitted."""
    from pillars.jobs.jobs_flow.scoring import BAND_LABELS

    cid = require_client_id(client_id)
    trackers = [r for r in db.scalars(scoped_select(OutcomeRecord, cid)).all() if (r.metadata_json or {}).get("kind") == "proposal_tracker"]

    def bucket() -> dict[str, Any]:
        return {"submitted": 0, "viewed": 0, "replied": 0, "interview": 0, "hired": 0, "lost": 0, "open": 0, "won_value": 0.0}

    total = bucket()
    by_service: dict[str, dict[str, Any]] = {}
    by_band: dict[str, dict[str, Any]] = {}
    by_platform: dict[str, dict[str, Any]] = {}
    for t in trackers:
        m = t.metadata_json or {}
        st = str(m.get("status", "submitted"))
        hist = {h.get("status") for h in (m.get("history") or [])}
        for b in (total, by_service.setdefault(str(m.get("service") or "none"), bucket()), by_band.setdefault(str(m.get("budget_band") or "unknown"), bucket()), by_platform.setdefault(str(m.get("platform") or "unknown"), bucket())):
            b["submitted"] += 1
            if "viewed" in hist or st in ("viewed", "replied", "interview", "hired"):
                b["viewed"] += 1
            if hist & {"replied", "interview", "hired"} or st in ("replied", "interview", "hired"):
                b["replied"] += 1
            if "interview" in hist or st == "interview":
                b["interview"] += 1
            if st == "hired":
                b["hired"] += 1
                b["won_value"] += float(t.won_value or 0.0)
            elif st == "lost":
                b["lost"] += 1
            else:
                b["open"] += 1

    def rates(b: dict[str, Any]) -> dict[str, Any]:
        n = b["submitted"]
        return {
            **b,
            "view_rate": round(b["viewed"] / n, 3) if n else 0.0,
            "reply_rate": round(b["replied"] / n, 3) if n else 0.0,
            "win_rate": round(b["hired"] / n, 3) if n else 0.0,
        }

    return {
        "total": rates(total),
        "by_service": [{"service": k, **rates(v)} for k, v in sorted(by_service.items())],
        "by_budget_band": [{"band": k, "band_label": BAND_LABELS.get(k, k), **rates(v)} for k, v in sorted(by_band.items())],
        "by_platform": [{"platform": k, "platform_label": platform_label(k), **rates(v)} for k, v in sorted(by_platform.items())],
    }


def tracker_list(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    out: list[dict[str, Any]] = []
    for t in db.scalars(scoped_select(OutcomeRecord, cid).order_by(OutcomeRecord.id.desc())).all():
        m = t.metadata_json or {}
        if m.get("kind") != "proposal_tracker":
            continue
        opp = db.get(OpportunityRecord, t.opportunity_id) if t.opportunity_id else None
        find = db.get(FindRecord, opp.find_id) if opp else None
        out.append({
            "tracker_id": t.id, "opportunity_id": t.opportunity_id, "inbox_id": m.get("inbox_id"), "title": find.title if find else "",
            "platform": m.get("platform", ""), "platform_label": platform_label(str(m.get("platform", ""))), "status": m.get("status", "submitted"),
            "proposal_url": m.get("proposal_url", ""), "job_url": m.get("job_url", ""), "service": m.get("service", ""),
            "budget_band": m.get("budget_band", "unknown"), "history": m.get("history", []), "won_value": float(t.won_value or 0.0),
            "submitted_by": m.get("submitted_by", ""), "origin": find.origin if find else "manual", "send_mode": "manual",
            "ai_mode": (db.get(InboxItemRecord, m.get("inbox_id")).ai_mode if m.get("inbox_id") and db.get(InboxItemRecord, m.get("inbox_id")) else "none"),
        })
    return out
