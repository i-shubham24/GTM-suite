"""Cold Call List (Sprint 5): 60-second ``call_prep`` brief per prospect + one-tap outcome logging."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.crm.activity import log_activity, match_deal
from core.crm.service import create_deal
from core.db.models import (
    CRMDeal,
    FindRecord,
    OpportunityRecord,
    RunRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine
from pillars.outbound.outbound_flow.common import (
    CALL_RUN,
    PILLAR,
    iso,
    raw_update,
    utcnow,
)
from pillars.outbound.outbound_flow.sequences import call_brief

CALL_OUTCOMES: tuple[str, ...] = ("connected", "voicemail", "no_answer", "booked", "not_interested")


def _prospect_find_and_opp(db: Session, client_id: str, opportunity_id: int) -> tuple[FindRecord, OpportunityRecord]:
    opp = verify_client_record(db, OpportunityRecord, opportunity_id, client_id)
    if opp is None or opp.pillar != PILLAR:
        raise KeyError(f"Outbound prospect {opportunity_id} not found")
    find = db.get(FindRecord, opp.find_id)
    if find is None:
        raise KeyError(f"Find record missing for prospect {opportunity_id}")
    return find, opp


def get_or_generate_call_brief(
    db: Session,
    client_id: str,
    opportunity_id: int,
    *,
    force: bool = False,
    prefer_real: bool = True,
) -> dict[str, Any]:
    """Return cached 60-second call brief or generate one via ``call_prep``."""
    cid = require_client_id(client_id)
    find, opp = _prospect_find_and_opp(db, cid, opportunity_id)
    raw = dict(find.raw_json or {})
    existing = raw.get("call_brief")
    if isinstance(existing, dict) and existing.get("opener") and not force:
        return existing

    runner = HelperRunner(db, cid)
    brief = call_brief(find, opp, prefer_real=prefer_real, runner=runner, db=db, client_id=cid)
    raw_update(find, call_brief=brief)
    db.flush()
    return brief


def list_call_queue(
    db: Session,
    client_id: str,
    *,
    include_completed: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return qualified outbound prospects ordered by ICP score with 60-second call brief and call history."""
    cid = require_client_id(client_id)
    opps = db.scalars(
        scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR)
        .order_by(OpportunityRecord.score.desc(), OpportunityRecord.id.asc())
        .limit(limit * 2)
    ).all()

    suppressed_emails = {
        s.email.lower()
        for s in db.scalars(scoped_select(SuppressionEntry, cid)).all()
    }

    queue: list[dict[str, Any]] = []
    for opp in opps:
        if opp.status == "skipped":
            continue
        find = db.get(FindRecord, opp.find_id)
        if find is None:
            continue
        raw = dict(find.raw_json or {})
        if raw.get("record_kind") == "outbound_reply":
            continue
        email = str(raw.get("contact_email") or "").strip().lower()
        if email and email in suppressed_emails:
            continue
        last_outcome = str(raw.get("last_call_outcome") or "")
        if not include_completed and last_outcome in ("booked", "not_interested"):
            continue
        brief = raw.get("call_brief")
        if not isinstance(brief, dict) or not brief.get("opener"):
            brief = call_brief(find, opp, prefer_real=False)
            raw_update(find, call_brief=brief)
        queue.append(
            {
                "opportunity_id": opp.id,
                "find_id": find.id,
                "company_name": raw.get("company_name", find.title),
                "contact_name": raw.get("contact_name", ""),
                "contact_title": raw.get("contact_title", ""),
                "contact_email": email,
                "phone": raw.get("phone", ""),
                "website": raw.get("website", find.url),
                "industry": raw.get("industry", ""),
                "employees": raw.get("employees"),
                "country": raw.get("country", opp.region),
                "score": opp.score,
                "tier": opp.tier,
                "status": opp.status,
                "origin": find.origin,
                "call_brief": brief,
                "last_outcome": last_outcome,
                "last_called_at": raw.get("last_called_at"),
                "call_attempts": len(raw.get("call_history") or []),
                "deal_id": raw.get("deal_id"),
            }
        )
        if len(queue) >= limit:
            break
    db.flush()
    return queue


def log_call_outcome(
    db: Session,
    client_id: str,
    opportunity_id: int,
    *,
    outcome: str,
    notes: str = "",
    actor: str = "sales",
) -> dict[str, Any]:
    """One-tap cold call outcome logging: updates OutcomeRecord, CRMDeal, DealActivity, and sequence state."""
    cid = require_client_id(client_id)
    clean_outcome = (outcome or "").strip().lower()
    if clean_outcome not in CALL_OUTCOMES:
        raise ValueError(f"Unsupported call outcome '{outcome}'. Use one of: {', '.join(CALL_OUTCOMES)}.")

    find, opp = _prospect_find_and_opp(db, cid, opportunity_id)
    raw = dict(find.raw_json or {})
    email = str(raw.get("contact_email") or "").strip().lower()
    company = str(raw.get("company_name") or find.title).strip()
    contact = str(raw.get("contact_name") or "").strip()
    now = utcnow()

    deal: CRMDeal | None = None
    if raw.get("deal_id"):
        deal = verify_client_record(db, CRMDeal, int(raw["deal_id"]), cid)
    if deal is None and email:
        deal, _, _ = match_deal(db, cid, [email])

    if deal is None and clean_outcome in ("connected", "booked"):
        brief = raw.get("call_brief") or call_brief(find, opp, prefer_real=False)
        deal = create_deal(
            db,
            entity_id=cid,
            source_pillar="Pillar 4",
            source_detail="Outbound Cold Call",
            company_name=company,
            contact_name=contact,
            contact_email=email,
            domain=str(raw.get("domain") or ""),
            region=str(raw.get("country") or opp.region or "US"),
            stage="Call Booked" if clean_outcome == "booked" else "Replied",
            notes=notes.strip() or f"Cold call outcome: {clean_outcome}",
            pre_call_brief=str(brief.get("opener") or ""),
        )
    elif deal is not None and clean_outcome == "booked" and deal.stage in ("Lead", "Replied"):
        deal.stage = "Call Booked"

    activity_id: int | None = None
    if deal is not None:
        act, _created = log_activity(
            db,
            client_id=cid,
            deal=deal,
            kind="call_summary",
            source="cold_call",
            external_id=f"call-{opp.id}-{uuid.uuid4().hex[:10]}",
            subject=f"Cold call ({clean_outcome}): {company}",
            summary=notes.strip() or f"Call logged as {clean_outcome} by {actor}.",
            actor=actor,
            match_rule="manual",
            occurred_at=now,
        )
        activity_id = act.id

    eng = WorkflowEngine(db, cid)
    out_rec = eng.record_outcome(
        opp,
        replied=clean_outcome in ("connected", "booked", "not_interested"),
        call_booked=clean_outcome == "booked",
        metadata={
            "channel": "cold_call",
            "call_outcome": clean_outcome,
            "notes": notes.strip(),
            "actor": actor,
            "deal_id": deal.id if deal else None,
        },
    )
    if clean_outcome == "not_interested" and opp.status in ("qualified", "drafted", "in_inbox", "approved", "sent", "replied"):
        opp.status = "lost"

    history = list(raw.get("call_history") or [])
    history.append({"outcome": clean_outcome, "notes": notes.strip(), "actor": actor, "at": iso(now)})
    updates: dict[str, Any] = {
        "call_history": history[-20:],
        "last_call_outcome": clean_outcome,
        "last_called_at": iso(now),
    }
    if deal is not None:
        updates["deal_id"] = deal.id
    if clean_outcome in ("booked", "not_interested"):
        updates["sequence_stopped"] = True
        updates["stop_reason"] = f"call:{clean_outcome}"
    raw_update(find, **updates)

    run = RunRecord(
        client_id=cid,
        workflow=CALL_RUN,
        trigger="button",
        counts_json={"found": 1, "outcome": clean_outcome, "booked": 1 if clean_outcome == "booked" else 0},
        warnings_json=[],
        status="completed",
        summary=f"Logged call with {company}: {clean_outcome}",
        duration_ms=1,
        started_at=now,
        finished_at=now,
    )
    db.add(run)
    db.flush()

    return {
        "opportunity_id": opp.id,
        "outcome_id": out_rec.id,
        "outcome": clean_outcome,
        "deal_id": deal.id if deal else None,
        "activity_id": activity_id,
        "call_attempts": len(history),
        "last_called_at": iso(now),
    }
