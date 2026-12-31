"""Money view API (Sprint 9): overview, Monday report, follow-ups, commission ledger, case studies.

Every number comes from database queries (``core.money``); practice samples are excluded from KPIs.
Nothing here sends to a prospect: follow-up drafts are approved and sent only through the Inbox
(``core.workflow.inbox_service``). Team messages go through the per-person Telegram path (practice: logged).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.models.scope import require_client_id
from core.money import case_studies as cs
from core.money import commissions as cm
from core.money import followups as fu
from core.money import report as rp
from core.money.common import get_rules, save_rules, week_bounds
from core.money.overview import deal_options, money_overview, renewals_due, set_renewal_date
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/money", tags=["money"])


class RulesIn(BaseModel):
    entity_id: str = "humble_solutions"
    stale_days: int | None = None
    proposal_no_reply_days: int | None = None
    renewal_window_days: int | None = None
    cooldown_days: int | None = None
    default_commission_rate: float | None = None
    tool_costs_monthly_usd: dict[str, float] | None = None


class ReportIn(BaseModel):
    entity_id: str = "humble_solutions"
    week: str | None = None  # e.g. 2026-W52; empty = the last full week
    send: bool = False  # False = preview only (stored, not sent)


class StatusIn(BaseModel):
    entity_id: str = "humble_solutions"
    status: str


class CashIn(BaseModel):
    entity_id: str = "humble_solutions"
    amount: float = Field(gt=0)
    kind: str = "one_time"  # one_time | monthly
    period: str | None = None  # YYYY-MM for monthly
    note: str = ""
    received_at: datetime | None = None


class RenewalIn(BaseModel):
    entity_id: str = "humble_solutions"
    amc_renewal_date: datetime | None = None


class DraftIn(BaseModel):
    entity_id: str = "humble_solutions"
    reason: str = "stale_deal"


class CaseApproveIn(BaseModel):
    entity_id: str = "humble_solutions"
    edited_text: str | None = None


class PublishedIn(BaseModel):
    entity_id: str = "humble_solutions"
    live_url: str


def _who(user: Any) -> str:
    return str(user or "operator")[:64]


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    return HTTPException(status_code=422, detail=str(exc))


# ---------------------------------------------------------------- overview + rules


@router.get("/overview")
def get_overview(entity_id: str = Query(default="humble_solutions"), months: int = Query(default=6, ge=1, le=24), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Superset of the earlier /api/money/overview (same keys kept) plus renewals, payouts, per pillar, trend."""
    return money_overview(db, entity_id, months=months)


@router.get("/deals")
def get_deals(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> list[dict[str, Any]]:
    return deal_options(db, entity_id)


@router.get("/rules")
def get_money_rules(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return get_rules(db, entity_id)


@router.put("/rules")
def put_money_rules(payload: RulesIn, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        rules = save_rules(db, payload.entity_id, payload.model_dump(exclude={"entity_id"}, exclude_none=True))
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return rules


# ---------------------------------------------------------------- Monday report


@router.get("/reports")
def get_reports(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    label, start, end = week_bounds(None)
    return {"reports": rp.list_reports(db, entity_id), "last_full_week": label, "period_start": start.isoformat(), "period_end": end.isoformat()}


@router.post("/reports/run")
def post_report(payload: ReportIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    """Preview (stored, not sent) or "Send this week's report now" to the founder and sales."""
    try:
        if payload.send:
            res = rp.send_weekly_report(db, payload.entity_id, payload.week or week_bounds(None)[0], trigger="button")
        else:
            res = {**rp.build_weekly_report(db, payload.entity_id, payload.week, trigger="button"), "delivered": [], "recipients": 0}
    except ValueError as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


# ---------------------------------------------------------------- follow-ups (stale deals + renewals)


@router.get("/followups")
def get_followups(entity_id: str = Query(default="humble_solutions"), status: str = Query(default="open"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    rows = fu.list_followups(db, entity_id, status=status)
    db.commit()
    return {"followups": rows, "renewals": renewals_due(db, entity_id, include_sample=True), "rules": get_rules(db, entity_id)}


@router.post("/followups/check")
def post_followup_check(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    res = fu.run_followup_check(db, require_client_id(entity_id), trigger="button")
    db.commit()
    return res


@router.post("/followups/{followup_id}/draft")
def post_followup_draft(followup_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = fu.redraft_followup(db, entity_id, followup_id)
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/followups/{followup_id}/status")
def post_followup_status(followup_id: int, payload: StatusIn, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = fu.resolve_followup(db, payload.entity_id, followup_id, status=payload.status)
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/deals/{deal_id}/draft-followup")
def post_deal_draft(deal_id: int, payload: DraftIn, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = fu.draft_for_deal(db, payload.entity_id, deal_id, reason=payload.reason)
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/deals/{deal_id}/renewal")
def post_deal_renewal(deal_id: int, payload: RenewalIn, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = set_renewal_date(db, payload.entity_id, deal_id, payload.amc_renewal_date)
    except KeyError as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/deals/{deal_id}/cash")
def post_deal_cash(deal_id: int, payload: CashIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = cm.record_cash_received(
            db, payload.entity_id, deal_id, amount=payload.amount, kind=payload.kind, period=payload.period,
            note=payload.note, by=_who(user), received_at=payload.received_at,
        )
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


# ---------------------------------------------------------------- commission ledger


@router.get("/commissions")
def get_commissions(
    entity_id: str = Query(default="humble_solutions"),
    status: str | None = Query(default=None),
    partner_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return cm.commission_ledger(db, entity_id, status=status, partner_id=partner_id)


@router.post("/commissions/sync")
def post_commissions_sync(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    res = cm.run_monthly_commissions(db, entity_id)
    db.commit()
    return res


@router.post("/commissions/{commission_id}/cash-received")
def post_commission_cash(commission_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = cm.mark_commission_cash_received(db, entity_id, commission_id, by=_who(user))
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/commissions/{commission_id}/status")
def post_commission_status(commission_id: int, payload: StatusIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = cm.set_commission_status(db, payload.entity_id, commission_id, payload.status, by=_who(user))
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/commissions/payout-reminder")
def post_payout_reminder(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Preview the 1st-of-the-month reminder text (the scheduler sends it to Ops)."""
    from core.money.common import month_label, utcnow

    text, data = cm.payout_reminder_text(db, require_client_id(entity_id), month_label(utcnow()))
    return {"text": text, **data}


# ---------------------------------------------------------------- case studies


@router.get("/case-studies")
def get_case_studies(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> list[dict[str, Any]]:
    return cs.list_case_studies(db, entity_id)


@router.post("/case-studies/from-deal/{deal_id}")
def post_case_study(deal_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        item = cs.draft_case_study(db, entity_id, deal_id, trigger="button")
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return cs.case_study_dict(item)


@router.post("/case-studies/{item_id}/approve")
def post_case_study_approve(item_id: int, payload: CaseApproveIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = cs.approve_case_study(db, payload.entity_id, item_id, edited_text=payload.edited_text, by=_who(user))
    except (KeyError, ValueError) as exc:
        db.commit()  # keep the stored violations so the reviewer sees them
        raise _err(exc) from exc
    db.commit()
    return res


@router.post("/case-studies/{item_id}/published")
def post_case_study_published(item_id: int, payload: PublishedIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        res = cs.mark_case_study_published(db, payload.entity_id, item_id, live_url=payload.live_url, by=_who(user))
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise _err(exc) from exc
    db.commit()
    return res
