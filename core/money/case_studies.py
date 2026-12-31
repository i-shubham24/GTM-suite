"""Case-study drafts from won deals (Sprint 9, task 18, L2).

On a win, the ``case_study_writer`` helper (practice: a plain template) drafts Problem / Solution / Result
using ONLY facts on the deal: its notes, service and source. Every number in the draft must appear in those
facts (validators + fact checker); placeholders block approval. Money amounts are not copied in: the
grounding text holds the notes, not the invoice values.

The draft lands in the Inbox for the founder. Approving marks it "ready to publish" for the website and the
platform profiles. Publishing itself stays a manual hand-off: nothing is posted by the tool, and it is only
marked published when a person pastes the live link.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import CRMDeal, InboxItemRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.money.common import TASK_CASE_STUDIES, WF_CASE_STUDIES, clean_copy, iso, utcnow
from core.workflow.engine import VALID_ORIGINS, WorkflowEngine
from core.workflow.validators import _CURRENCY_RE, PLACEHOLDER_PATTERNS, extract_numbers, ungrounded_numbers

NAMING_OK = ("ok to name", "okay to name", "naming approved", "can name", "approved to be named", "may name")
ACTION_WORDS = ("built", "moved", "migrated", "set up", "setup", "added", "fixed", "rebuilt", "launched", "automated", "onboarded", "replaced", "cleaned", "designed")
REGION_WORDS = {"US": "US", "CA": "Canadian", "EU": "European", "AU": "Australian", "UK": "UK", "IN": "Indian"}


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", (text or "").strip())
    return [p.strip(" -*\t") for p in parts if p.strip(" -*\t")]


def grounding_for(deal: CRMDeal) -> str:
    """The only facts a case study may use."""
    return clean_copy(
        f"Client: {deal.company_name}\nService: {deal.revenue_model}\nSource: {deal.source_detail or deal.source_pillar}\n"
        f"Region: {deal.region}\nNotes: {deal.notes}"
    )


def _label(deal: CRMDeal) -> str:
    notes = (deal.notes or "").lower()
    if deal.company_name and any(k in notes for k in NAMING_OK):
        return deal.company_name
    region = REGION_WORDS.get((deal.region or "").upper(), "")
    return f"a {region} client".replace("  ", " ") if region else "a client"


def template_case_study(deal: CRMDeal) -> tuple[str, list[str], float]:
    """(text, numbers_used, confidence) from the deal notes only. No number is ever added."""
    # Never copy placeholder sentences or invoice amounts into a public case study.
    sents = [
        s for s in _sentences(deal.notes)
        if not any(p in s.lower() for p in PLACEHOLDER_PATTERNS) and not _CURRENCY_RE.search(s)
        and not any(k in s.lower() for k in NAMING_OK)
    ]
    with_numbers = [s for s in sents if extract_numbers(s)]
    actions = [s for s in sents if s not in with_numbers and any(w in s.lower() for w in ACTION_WORDS)]
    problems = [s for s in sents if s not in with_numbers and s not in actions]
    service = (deal.revenue_model or "project").replace("MRR / AMC", "monthly support plan (AMC)")
    label = _label(deal)
    problem = problems[0] if problems else f"{label[0].upper() + label[1:]} needed help with a {service.lower()} project."
    solution = " ".join(actions[:2]) if actions else f"Our team delivered the work as a {service.lower()} engagement, with a person reviewing every step."
    if with_numbers:
        result = " ".join(with_numbers[:3])
        confidence = 0.8
    elif float(deal.mrr or 0) > 0:
        result = "The work was delivered and the client stayed on with us for ongoing monthly support."
        confidence = 0.55
    else:
        result = "The work was delivered and accepted by the client."
        confidence = 0.5
    text = clean_copy(f"Case study: {label}\n\nProblem\n{problem}\n\nSolution\n{solution}\n\nResult\n{result}")
    return text, extract_numbers(result), confidence


def _ai_text(out: dict[str, Any]) -> str:
    parts: dict[str, str] = {}
    for item in out.get("items") or []:
        if isinstance(item, dict):
            for key in ("problem", "solution", "result"):
                if isinstance(item.get(key), str) and item[key].strip():
                    parts[key] = item[key].strip()
    for key in ("problem", "solution", "result"):
        if isinstance(out.get(key), str) and out[key].strip():
            parts[key] = out[key].strip()
    if len(parts) == 3:
        return f"Problem\n{parts['problem']}\n\nSolution\n{parts['solution']}\n\nResult\n{parts['result']}"
    return ""


def check_case_study(text: str, grounding: str) -> list[dict[str, str]]:
    """Case-study specific checks on top of the shared validators: real numbers only, no placeholders."""
    v: list[dict[str, str]] = []
    low = (text or "").lower()
    for pat in PLACEHOLDER_PATTERNS:
        if pat in low:
            v.append({"code": "placeholder", "message": f"Contains placeholder text ('{pat}'). Replace it with a real fact."})
            break
    if re.search(r"\[[^\]]{2,40}\]|\bTBD\b|\bXX+\b", text or ""):
        v.append({"code": "placeholder", "message": "Contains a [bracketed] gap, TBD or XX. Fill it with a real fact or remove it."})
    missing = ungrounded_numbers(text, grounding)
    if missing:
        v.append({"code": "invented_number", "message": f"Numbers not on the deal: {', '.join(missing[:6])}."})
    if "\u2014" in (text or "") or "\u2013" in (text or ""):
        v.append({"code": "em_dash", "message": "Contains an em or en dash."})
    return v


def draft_case_study(db: Session, client_id: str, deal_id: int, *, trigger: str = "deal_won") -> InboxItemRecord:
    """One case-study draft per won deal (idempotent), into the Inbox for the founder."""
    cid = require_client_id(client_id)
    deal = verify_client_record(db, CRMDeal, deal_id, cid)
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    if deal.stage != "Won":
        raise ValueError("Case studies are drafted only for won deals.")
    ref = f"case_study:{deal.id}"
    existing = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.source_ref == ref)).first()
    if existing is not None:
        return existing

    grounding = grounding_for(deal)
    out, ai_mode = HelperRunner(db, cid).run(
        "case_study_writer",
        {"title": f"Case study for a won deal ({deal.source_pillar})", "company_name": deal.company_name, "body": grounding, "naming_approved": _label(deal) == deal.company_name},
        prefer_real=True,
    )
    text = _ai_text(out) if ai_mode == "real" else ""
    numbers_used: list[str]
    if text:
        text = clean_copy(f"Case study: {_label(deal)}\n\n{text}")
        numbers_used = extract_numbers(text)
        confidence = float(out.get("confidence", 0.6) or 0.6)
    else:
        text, numbers_used, confidence = template_case_study(deal)
        ai_mode = "practice" if ai_mode == "practice" else "none"
    extra = check_case_study(text, grounding)

    origin = deal.origin if deal.origin in VALID_ORIGINS else "live"
    engine = WorkflowEngine(db, cid)
    find, _ = engine.ingest_find(
        pillar="content", platform="website", external_id=f"case-study-{deal.id}",
        title=f"Case study: {deal.company_name or 'won deal'}", body=grounding, origin=origin,
        raw_json={"deal_id": deal.id, "kind": "case_study"},
    )
    opp = engine.score_find(find, score=9, reasons=["Won deal"], matched_service="", tier=2, assigned_owner="founder")
    draft = engine.save_draft(opp, kind="case_study", text=text, ai_mode=ai_mode, checks_passed={
        "confidence": confidence, "source_text": grounding, "numbers_used": numbers_used, "trigger": trigger,
    })
    item = engine.push_to_inbox(
        opp, draft, assignee="founder", priority=6, channel_label="Website & Portfolio", source_ref=ref,
        safety_flags=["case_study", "real_numbers_only"] + (["blocked_needs_fix"] if extra else []),
        workflow_name=WF_CASE_STUDIES, task_key=TASK_CASE_STUDIES, auto_dispatch_if_earned=False, human_only=True,
    )
    if extra:
        item.violations_json = list(item.violations_json or []) + extra
    res = dict(item.publish_result_json or {})
    res["case_study"] = {"status": "draft", "deal_id": deal.id, "numbers_used": numbers_used, "targets": ["website", "platform_profiles"]}
    item.publish_result_json = res
    db.flush()
    return item


def _client_case_item(db: Session, cid: str, item_id: int) -> InboxItemRecord:
    item = verify_client_record(db, InboxItemRecord, item_id, cid)
    if item is None or item.task_key != TASK_CASE_STUDIES:
        raise KeyError(f"Case study {item_id} not found")
    return item


def approve_case_study(db: Session, client_id: str, item_id: int, *, edited_text: str | None = None, by: str = "founder") -> dict[str, Any]:
    """Approve -> 'ready to publish' (manual hand-off). Blocked while any check fails."""
    from core.workflow.accuracy import evaluate_item
    from core.workflow.inbox_service import approve_inbox_item

    cid = require_client_id(client_id)
    item = _client_case_item(db, cid, item_id)
    if item.decision not in ("pending", "failed"):
        raise ValueError(f"This case study is already '{item.decision}'.")
    text = clean_copy((edited_text or "").strip() or (item.edited_text or "").strip() or item.draft_text)
    grounding = ""
    if item.opportunity_id:
        from core.db.models import FindRecord, OpportunityRecord

        opp = db.get(OpportunityRecord, item.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        grounding = find.body if find else ""
    ev = evaluate_item(db, item, text=text, check_delivery=False)
    problems = [x for x in ev["validators"].violations] + check_case_study(text, grounding)
    if problems:
        item.violations_json = problems
        db.flush()
        codes = ", ".join(sorted({p["code"] for p in problems}))
        raise ValueError(f"Blocked by checks ({codes}). Fix the draft and approve again.")
    item = approve_inbox_item(db, item.id, edited_text=text if text != item.draft_text else None, reviewed_by=by, publish_now=False, commit=False)
    item.send_mode = "not_sent"
    res = dict(item.publish_result_json or {})
    res.update({"mode": "ready_to_publish", "detail": "Approved. Publish it on the website and profiles by hand, then paste the live link."})
    res["case_study"] = {**(res.get("case_study") or {}), "status": "ready_to_publish", "approved_by": by, "approved_at": utcnow().isoformat()}
    item.publish_result_json = res
    item.violations_json = []
    db.flush()
    return case_study_dict(item)


def mark_case_study_published(db: Session, client_id: str, item_id: int, *, live_url: str, by: str = "founder") -> dict[str, Any]:
    from core.workflow.inbox_service import approve_inbox_item

    cid = require_client_id(client_id)
    item = _client_case_item(db, cid, item_id)
    url = (live_url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("Paste the live link (starting with https://) where the case study is published.")
    if item.decision != "handed_off":
        raise ValueError("Approve the case study first.")
    item = approve_inbox_item(db, item.id, mark_posted=True, live_url=url, reviewed_by=by, commit=False)
    res = dict(item.publish_result_json or {})
    res["case_study"] = {"status": "published", "live_url": url, "published_by": by}
    item.publish_result_json = res
    db.flush()
    return case_study_dict(item)


def case_study_dict(item: InboxItemRecord) -> dict[str, Any]:
    cs = dict((item.publish_result_json or {}).get("case_study") or {})
    status = cs.get("status") or ("published" if item.decision == "sent" else "ready_to_publish" if item.decision == "handed_off" else "draft")
    if item.decision == "rejected":
        status = "rejected"
    return {
        "id": item.id,
        "deal_id": cs.get("deal_id"),
        "title": item.title,
        "text": (item.edited_text or "").strip() or item.draft_text,
        "status": status,
        "decision": item.decision,
        "origin": item.origin,
        "ai_mode": item.ai_mode,
        "send_mode": item.send_mode,
        "numbers_used": cs.get("numbers_used", []),
        "live_url": cs.get("live_url") or (item.source_url if item.decision == "sent" else ""),
        "violations": item.violations_json or [],
        "blocked": bool(item.violations_json),
        "created_at": iso(item.created_at),
    }


def list_case_studies(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(
        scoped_select(InboxItemRecord, cid, InboxItemRecord.task_key == TASK_CASE_STUDIES).order_by(InboxItemRecord.id.desc()).limit(limit)
    ).all()
    return [case_study_dict(r) for r in rows]
