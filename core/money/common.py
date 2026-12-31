"""Shared helpers for the money package: rules per client, time windows, deal queries, owners."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import CRMDeal, DealActivity, EntityRecord, UserAccount
from core.models.scope import require_client_id, scoped_select
from core.team.service import list_teammates, teammate_for_role

OPEN_STAGES: tuple[str, ...] = ("Lead", "Replied", "Call Booked", "Proposal")
ALL_STAGES: tuple[str, ...] = ("Lead", "Replied", "Call Booked", "Proposal", "Won", "Lost")

# Workflow keys (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WF_REPORT = "money_weekly_report"
WF_FOLLOWUPS = "money_followups"
WF_COMMISSIONS = "money_commissions"
WF_CASE_STUDIES = "money_case_studies"

TASK_REPORT = "weekly_reporting"
TASK_FOLLOWUPS = "stale_deal_chasing"
TASK_COMMISSIONS = "partner_commissions"
TASK_CASE_STUDIES = "case_studies"

DEFAULT_RULES: dict[str, Any] = {
    "stale_days": 7,  # open deal with no stage change or activity for this many days
    "proposal_no_reply_days": 5,  # proposal stage with no reply for this many days
    "renewal_window_days": 30,  # AMC renewal due within this many days
    "cooldown_days": 7,  # never alert the same deal + reason again inside this window
    "default_commission_rate": 0.20,
    "tool_costs_monthly_usd": {},  # e.g. {"Instantly": 37, "Apollo": 49}; entered by the team
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def iso(dt: datetime | None) -> str | None:
    a = aware(dt)
    return a.isoformat() if a else None


def money(value: float | int | None) -> float:
    return round(float(value or 0.0), 2)


def clean_copy(text: str) -> str:
    """No em or en dashes in anything we generate."""
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace(" -- ", ", ")


# ---------------------------------------------------------------- rules


def get_rules(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    saved = dict(((ent.reply_rules_json or {}) if ent else {}).get("money") or {})
    rules = {**DEFAULT_RULES, **{k: v for k, v in saved.items() if k in DEFAULT_RULES}}
    return rules


def save_rules(db: Session, client_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    if ent is None:
        raise KeyError(f"Client {cid} not found")
    current = get_rules(db, cid)
    for key, value in (updates or {}).items():
        if key not in DEFAULT_RULES or value is None:
            continue
        if key == "tool_costs_monthly_usd":
            if not isinstance(value, dict):
                raise ValueError("Tool costs must be a list of tool names and monthly amounts.")
            current[key] = {str(k).strip()[:60]: money(v) for k, v in value.items() if str(k).strip() and float(v or 0) >= 0}
        elif key == "default_commission_rate":
            rate = float(value)
            if not 0 <= rate <= 1:
                raise ValueError("Commission rate must be between 0 and 1 (0.20 = 20%).")
            current[key] = rate
        else:
            days = int(value)
            if days < 1 or days > 365:
                raise ValueError(f"{key} must be between 1 and 365 days.")
            current[key] = days
    rules = dict(ent.reply_rules_json or {})
    rules["money"] = current
    ent.reply_rules_json = rules
    db.flush()
    return current


# ---------------------------------------------------------------- time windows


def week_bounds(week: str | date | datetime | None = None, *, now: datetime | None = None) -> tuple[str, datetime, datetime]:
    """(label, start, end) for an ISO week; Monday 00:00 UTC to the next Monday 00:00 UTC.

    ``week`` may be a label like "2026-W52", any date inside the week, or None (the last full week).
    """
    if isinstance(week, str) and week.strip():
        raw = week.strip().upper()
        try:
            year_s, wk_s = raw.split("-W", 1)
            monday = date.fromisocalendar(int(year_s), int(wk_s), 1)
        except (ValueError, TypeError) as exc:
            raise ValueError("Week must look like 2026-W52.") from exc
    elif isinstance(week, datetime):
        d = (aware(week) or utcnow()).astimezone(timezone.utc).date()
        monday = d - timedelta(days=d.weekday())
    elif isinstance(week, date):
        monday = week - timedelta(days=week.weekday())
    else:
        cur = (aware(now) or utcnow()).astimezone(timezone.utc).date()
        monday = cur - timedelta(days=cur.weekday()) - timedelta(days=7)
    start = datetime(monday.year, monday.month, monday.day, tzinfo=timezone.utc)
    end = start + timedelta(days=7)
    iso_cal = monday.isocalendar()
    return f"{iso_cal[0]}-W{iso_cal[1]:02d}", start, end


def in_range(dt: datetime | None, start: datetime, end: datetime) -> bool:
    a = aware(dt)
    return a is not None and start <= a < end


def month_label(dt: datetime) -> str:
    a = aware(dt) or utcnow()
    return f"{a.year:04d}-{a.month:02d}"


# ---------------------------------------------------------------- deals


def client_deals(db: Session, client_id: str, *, include_sample: bool = False) -> list[CRMDeal]:
    cid = require_client_id(client_id)
    stmt = scoped_select(CRMDeal, cid)
    if not include_sample:
        stmt = stmt.where(CRMDeal.origin != "sample")
    return list(db.scalars(stmt.order_by(CRMDeal.id)).all())


def has_only_sample_deals(db: Session, client_id: str) -> bool:
    cid = require_client_id(client_id)
    real = db.scalars(scoped_select(CRMDeal, cid, CRMDeal.origin != "sample").limit(1)).first()
    if real is not None:
        return False
    return db.scalars(scoped_select(CRMDeal, cid, CRMDeal.origin == "sample").limit(1)).first() is not None


def won_time(deal: CRMDeal) -> datetime | None:
    """When the deal was won. Deals marked Won before Sprint 9 have no won_at: fall back to the last change."""
    if deal.stage != "Won":
        return None
    return aware(deal.won_at) or aware(deal.stage_changed_at) or aware(deal.updated_at) or aware(deal.created_at)


def last_activity_at(db: Session, client_id: str, deal_id: int, kinds: tuple[str, ...] | None = None) -> datetime | None:
    stmt = scoped_select(DealActivity, client_id, DealActivity.deal_id == deal_id)
    if kinds:
        stmt = stmt.where(DealActivity.kind.in_(kinds))
    rows = db.scalars(stmt.order_by(DealActivity.occurred_at.desc()).limit(1)).all()
    return aware(rows[0].occurred_at) if rows else None


def renewal_date(deal: CRMDeal) -> tuple[datetime | None, str]:
    """(date, source). An explicit AMC renewal date wins; else 12 months after the win for monthly deals."""
    if deal.amc_renewal_date is not None:
        return aware(deal.amc_renewal_date), "set_on_deal"
    wt = won_time(deal)
    if deal.stage == "Won" and float(deal.mrr or 0) > 0 and wt is not None:
        try:
            return wt.replace(year=wt.year + 1), "12_months_after_win"
        except ValueError:  # 29 Feb
            return wt + timedelta(days=365), "12_months_after_win"
    return None, ""


def owner_for_deal(db: Session, client_id: str, deal: CRMDeal) -> UserAccount | None:
    """The teammate who owns a deal: account_owner matched by email, name, id or role; else sales, else founder."""
    cid = require_client_id(client_id)
    key = (deal.account_owner or "").strip().lower()
    team = list_teammates(db, cid)
    for u in team:
        if key and key in (u.email.lower(), (u.name or "").lower(), str(u.id), (u.team_role or "").lower()):
            return u
    return teammate_for_role(db, cid, "sales") or teammate_for_role(db, cid, "founder")


def recipients_for_roles(db: Session, client_id: str, roles: tuple[str, ...]) -> list[UserAccount]:
    return [u for u in list_teammates(db, client_id) if (u.team_role or "") in roles]
