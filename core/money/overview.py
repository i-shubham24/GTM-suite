"""Money view ("Business is nothing without cash flow"): every figure from the database, samples excluded.

Extends the earlier ``core.autonomy.service.compute_money_overview`` (same keys kept, so old callers keep
working) with renewals, client-scoped payouts, spend per pillar, revenue and cost per qualified lead per
pillar, and a month-by-month cash-flow trend.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.autonomy.service import compute_money_overview
from core.db.models import AICallRecord, CRMDeal
from core.models.scope import require_client_id
from core.money.commissions import cash_activities, client_commissions, payout_totals
from core.money.common import (
    OPEN_STAGES,
    aware,
    client_deals,
    get_rules,
    has_only_sample_deals,
    iso,
    money,
    month_label,
    renewal_date,
    utcnow,
    won_time,
)
from core.money.report import _qualified_leads_by_pillar
from core.workflow.pillars import CANONICAL_PILLARS, normalize_pillar

# Which pillar an AI helper's spend belongs to (shared helpers are not split).
HELPER_PILLAR: dict[str, str] = {
    "lead_checker_jobs": "jobs", "bid_writer": "jobs", "profile_writer": "jobs", "job_finder": "jobs",
    "lead_checker_threads": "communities", "reply_writer": "communities",
    "lead_checker_companies": "outbound", "email_writer": "outbound", "reply_sorter": "outbound", "call_prep": "outbound", "lead_finder": "outbound",
    "inbound_replier": "inbound", "call_summary": "inbound",
    "topic_finder": "content", "competitor_watcher": "content", "script_writer": "content", "hook_checker": "content", "results_reader": "content",
    "tender_reader": "tenders", "shop_finder": "offline",
}


def _months_back(now: datetime, count: int) -> list[tuple[str, datetime, datetime]]:
    out = []
    y, m = now.year, now.month
    for _ in range(count):
        start = datetime(y, m, 1, tzinfo=timezone.utc)
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        out.append((f"{y:04d}-{m:02d}", start, datetime(ny, nm, 1, tzinfo=timezone.utc)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return list(reversed(out))


def renewals_due(db: Session, client_id: str, *, now: datetime | None = None, include_sample: bool = False) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    window = int(get_rules(db, cid)["renewal_window_days"])
    out = []
    for d in client_deals(db, cid, include_sample=include_sample):
        if d.stage != "Won":
            continue
        when, source = renewal_date(d)
        if when is None:
            continue
        days_left = (when - cur).days
        if -60 <= days_left <= window:
            out.append({
                "deal_id": d.id, "company": d.company_name, "renewal_date": iso(when), "days_left": days_left,
                "source": source, "mrr_usd": money(d.mrr), "origin": d.origin,
            })
    return sorted(out, key=lambda r: r["days_left"])


def money_overview(db: Session, client_id: str, *, now: datetime | None = None, months: int = 6) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    base = compute_money_overview(db, cid)
    rules = get_rules(db, cid)
    deals = client_deals(db, cid)
    won = [d for d in deals if d.stage == "Won"]

    pairs = client_commissions(db, cid, include_sample=False)
    payouts = payout_totals(pairs)
    cash = cash_activities(db, cid)

    ai_rows = db.scalars(select(AICallRecord).where(AICallRecord.client_id == cid)).all()
    spend_by_pillar: dict[str, float] = {}
    for r in ai_rows:
        key = HELPER_PILLAR.get(r.helper_name, "shared")
        spend_by_pillar[key] = spend_by_pillar.get(key, 0.0) + float(r.cost_usd or 0.0)
    leads = _qualified_leads_by_pillar(db, cid, None, None)
    revenue: dict[str, float] = {}
    for d in won:
        key = normalize_pillar(d.source_pillar)
        revenue[key] = revenue.get(key, 0.0) + float(d.deal_value or 0) + float(d.mrr or 0)
    per_pillar = []
    for p in CANONICAL_PILLARS:
        n = int(leads.get(p, 0))
        spend = round(spend_by_pillar.get(p, 0.0), 4)
        rev = money(revenue.get(p, 0.0))
        per_pillar.append({
            "pillar": p,
            "won_deals": sum(1 for d in won if normalize_pillar(d.source_pillar) == p),
            "revenue_usd": rev,
            "qualified_leads": n,
            "ai_spend_usd": spend,
            "revenue_per_lead_usd": money(rev / n) if n else None,
            "cost_per_lead_usd": round(spend / n, 4) if n else None,
        })

    tools_monthly = {k: money(v) for k, v in (rules.get("tool_costs_monthly_usd") or {}).items()}
    tool_total = money(sum(tools_monthly.values()))
    trend = []
    for label, start, end in _months_back(cur, max(1, min(24, months))):
        one_time = money(sum(d.deal_value for d in won if won_time(d) and start <= won_time(d) < end))
        mrr_active = money(sum(d.mrr for d in won if won_time(d) and won_time(d) < end))
        collected = money(sum(float((a.metadata_json or {}).get("amount_usd", 0) or 0) for a, _d in cash if aware(a.occurred_at) and start <= aware(a.occurred_at) < end))
        paid_out = money(sum(c.commission_amount for c, _d in pairs if c.status == "Paid" and aware(c.paid_at) and start <= aware(c.paid_at) < end))
        ai_month = round(sum(float(r.cost_usd or 0) for r in ai_rows if aware(r.created_at) and start <= aware(r.created_at) < end), 4)
        money_in = collected if cash else money(one_time + mrr_active)
        trend.append({
            "month": label,
            "one_time_won_usd": one_time,
            "mrr_active_usd": mrr_active,
            "cash_collected_usd": collected if cash else None,
            "money_in_usd": money_in,
            "partner_payouts_paid_usd": paid_out,
            "ai_spend_usd": ai_month,
            "tool_spend_usd": tool_total,
            "net_usd": money(money_in - paid_out - ai_month - tool_total),
        })

    month_start = datetime(cur.year, cur.month, 1, tzinfo=timezone.utc)
    ai_this_month = round(sum(float(r.cost_usd or 0) for r in ai_rows if aware(r.created_at) and aware(r.created_at) >= month_start), 4)
    renewals = renewals_due(db, cid, now=cur)
    sample_only = has_only_sample_deals(db, cid)
    return {
        **base,
        "partner_payouts_due_usd": payouts["due_usd"],
        "partner_payouts_paid_usd": payouts["paid_usd"],
        "partner_payouts": payouts,
        "mrr_usd": base["active_mrr_usd"],
        "won_deals_count": len(won),
        "open_deals_count": sum(1 for d in deals if d.stage in OPEN_STAGES),
        "amc_renewals_due": renewals,
        "amc_renewals_due_count": len(renewals),
        "amc_renewals_mrr_at_stake_usd": money(sum(r["mrr_usd"] for r in renewals)),
        "ai_spend_this_month_usd": ai_this_month,
        "tool_costs_monthly_usd": tools_monthly,
        "tool_spend_monthly_usd": tool_total,
        "per_pillar": per_pillar,
        "cash_flow_trend": trend,
        "cash_basis": "cash_collected" if cash else "won_value",
        "cash_tracked": bool(cash),
        "sample_only": sample_only,
        "practice_note": (
            "Practice sample: only sample deals exist, so the numbers stay at zero until real deals are added."
            if sample_only
            else ""
        ),
        "rules": rules,
        "month": month_label(cur),
        "computed_at": cur.isoformat(),
        "window_days": int(rules["renewal_window_days"]),
    }


def deal_options(db: Session, client_id: str) -> list[dict[str, Any]]:
    """Small list of deals for the Money screen pickers (renewal date, cash received, draft follow-up)."""
    cid = require_client_id(client_id)
    return [
        {
            "id": d.id, "company": d.company_name or d.contact_name or f"Deal {d.id}", "stage": d.stage, "origin": d.origin,
            "deal_value": money(d.deal_value), "mrr": money(d.mrr), "partner_id": d.partner_id,
            "contact_email": d.contact_email, "amc_renewal_date": iso(d.amc_renewal_date), "won_at": iso(won_time(d)),
        }
        for d in client_deals(db, cid, include_sample=True)
    ]


def set_renewal_date(db: Session, client_id: str, deal_id: int, when: datetime | None) -> dict[str, Any]:
    from core.models.scope import verify_client_record

    cid = require_client_id(client_id)
    deal = verify_client_record(db, CRMDeal, deal_id, cid)
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    deal.amc_renewal_date = aware(when)
    db.flush()
    return {"deal_id": deal.id, "amc_renewal_date": iso(deal.amc_renewal_date)}
