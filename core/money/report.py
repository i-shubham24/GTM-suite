"""The Monday report (Sprint 9, task 15, L3): every number comes from a database query, nothing from AI.

``build_weekly_report(db, client_id, week)`` computes the metrics for one ISO week (Monday 00:00 UTC to the
next Monday 00:00 UTC), stores them in ``weekly_reports`` (one row per client and week, rebuilt on request)
and renders a plain-text and a Telegram HTML version. ``send_weekly_report`` delivers it to the founder and
sales through the per-person Telegram path (practice: logged in Activity, nothing leaves the computer).

Practice samples (``origin='sample'``) never count in any number. When only sample data exists the report
says so instead of showing zeros as if they were real.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.db.models import (
    AICallRecord,
    FindRecord,
    InboundLead,
    InboxItemRecord,
    OpportunityRecord,
    TelegramMessageLog,
    WeeklyReport,
)
from core.models.scope import require_client_id, scoped_select
from core.money.commissions import cash_activities, client_commissions, payout_totals
from core.money.common import (
    ALL_STAGES,
    OPEN_STAGES,
    aware,
    client_deals,
    clean_copy,
    get_rules,
    has_only_sample_deals,
    in_range,
    iso,
    money,
    recipients_for_roles,
    renewal_date,
    utcnow,
    week_bounds,
    won_time,
)
from core.workflow.pillars import normalize_pillar
from core.workflow.tasks import SCAN_TASK_PILLAR, TASKS

REPORT_ROLES: tuple[str, ...] = ("founder", "sales")
PILLAR_LABELS: dict[str, str] = {
    "jobs": "Get Listed & Win Jobs",
    "content": "Content",
    "communities": "Communities",
    "outbound": "Outbound",
    "tenders": "Govt Tenders",
    "offline": "Offline & Partners",
    "inbound": "Inbound Desk",
}


def _sum_ai_spend(db: Session, cid: str, start: datetime, end: datetime) -> float:
    return float(
        db.scalar(
            select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(
                AICallRecord.client_id == cid, AICallRecord.created_at >= start, AICallRecord.created_at < end
            )
        )
        or 0.0
    )


def hours_saved_between(db: Session, client_id: str, start: datetime, end: datetime) -> dict[str, Any]:
    """Same method as the AI Accuracy view (``core.workflow.accuracy``), for any week; practice samples excluded."""
    cid = require_client_id(client_id)
    by_task: dict[str, float] = {}
    for t in TASKS:
        key = t["key"]
        actions = 0
        if key in SCAN_TASK_PILLAR:
            actions += int(
                db.scalar(
                    select(func.count(OpportunityRecord.id))
                    .join(FindRecord, OpportunityRecord.find_id == FindRecord.id)
                    .where(
                        FindRecord.origin != "sample",
                        OpportunityRecord.client_id == cid,
                        OpportunityRecord.pillar == SCAN_TASK_PILLAR[key],
                        OpportunityRecord.created_at >= start,
                        OpportunityRecord.created_at < end,
                    )
                )
                or 0
            )
        actions += int(
            db.scalar(
                select(func.count(InboxItemRecord.id)).where(
                    InboxItemRecord.client_id == cid,
                    InboxItemRecord.task_key == key,
                    InboxItemRecord.origin != "sample",
                    InboxItemRecord.decision.in_(("approved", "handed_off", "sent")),
                    InboxItemRecord.created_at >= start,
                    InboxItemRecord.created_at < end,
                )
            )
            or 0
        )
        minutes = actions * float(t["minutes_saved_per_action"])
        if minutes:
            by_task[key] = round(minutes / 60.0, 2)
    return {"hours": round(sum(by_task.values()), 2), "by_task": by_task, "method": "actions x minutes saved per action (Settings -> Automation)"}


def _qualified_leads_by_pillar(db: Session, cid: str, start: datetime | None, end: datetime | None) -> dict[str, int]:
    stmt = (
        select(OpportunityRecord.pillar, func.count(OpportunityRecord.id))
        .join(FindRecord, OpportunityRecord.find_id == FindRecord.id)
        .where(OpportunityRecord.client_id == cid, OpportunityRecord.score >= 7, FindRecord.origin != "sample")
        .group_by(OpportunityRecord.pillar)
    )
    if start is not None:
        stmt = stmt.where(OpportunityRecord.created_at >= start)
    if end is not None:
        stmt = stmt.where(OpportunityRecord.created_at < end)
    out: dict[str, int] = {}
    for pillar, cnt in db.execute(stmt).all():
        key = normalize_pillar(pillar)
        out[key] = out.get(key, 0) + int(cnt)
    return out


def _first_reply_stats(db: Session, cid: str, start: datetime, end: datetime) -> dict[str, Any]:
    leads = db.scalars(scoped_select(InboundLead, cid, InboundLead.origin != "sample")).all()
    week = [lead for lead in leads if in_range(lead.received_at, start, end)]
    mins = []
    for lead in week:
        if lead.first_reply_at is not None and lead.received_at is not None:
            mins.append(max(0.0, (aware(lead.first_reply_at) - aware(lead.received_at)).total_seconds() / 60.0))
    return {
        "leads": len(week),
        "replied": len(mins),
        "average_minutes": round(sum(mins) / len(mins), 1) if mins else None,
        "median_minutes": round(float(median(mins)), 1) if mins else None,
    }


def compute_weekly_metrics(db: Session, client_id: str, week: str | datetime | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    """All Monday report numbers for one week, straight from the database (no AI, no estimates)."""
    cid = require_client_id(client_id)
    label, start, end = week_bounds(week, now=now)
    rules = get_rules(db, cid)
    deals = client_deals(db, cid)  # origin != sample

    pipeline = []
    for stage in ALL_STAGES:
        rows = [d for d in deals if d.stage == stage]
        pipeline.append({
            "stage": stage,
            "count": len(rows),
            "one_time_usd": money(sum(d.deal_value for d in rows)),
            "mrr_usd": money(sum(d.mrr for d in rows)),
        })
    open_rows = [d for d in deals if d.stage in OPEN_STAGES]

    new_deals = [d for d in deals if in_range(d.created_at, start, end)]
    wins = [d for d in deals if d.stage == "Won" and in_range(won_time(d), start, end)]
    lost = [d for d in deals if d.stage == "Lost" and in_range(d.stage_changed_at or d.updated_at, start, end)]
    mrr_start = money(sum(d.mrr for d in deals if d.stage == "Won" and (won_time(d) is not None and won_time(d) < start)))
    mrr_end = money(sum(d.mrr for d in deals if d.stage == "Won" and (won_time(d) is not None and won_time(d) < end)))

    cash = cash_activities(db, cid)
    cash_week = [a for a, _d in cash if in_range(a.occurred_at, start, end)]
    cash_collected = money(sum(float((a.metadata_json or {}).get("amount_usd", 0) or 0) for a in cash_week))

    horizon = end + timedelta(days=int(rules["renewal_window_days"]))
    renewals = []
    for d in deals:
        if d.stage != "Won":
            continue
        when, source = renewal_date(d)
        if when is not None and when < horizon and when >= start - timedelta(days=60):
            renewals.append({"deal_id": d.id, "company": d.company_name, "renewal_date": iso(when), "source": source, "mrr_usd": money(d.mrr)})
    renewals.sort(key=lambda r: r["renewal_date"] or "")

    pairs = client_commissions(db, cid, include_sample=False)
    payouts = payout_totals(pairs)
    paid_week = money(sum(c.commission_amount for c, _d in pairs if c.status == "Paid" and in_range(c.paid_at, start, end)))

    ai_spend = money(_sum_ai_spend(db, cid, start, end))
    tools_monthly = {k: money(v) for k, v in (rules.get("tool_costs_monthly_usd") or {}).items()}
    tool_week = money(sum(tools_monthly.values()) * 7 / 30)

    rev_by_pillar: dict[str, float] = {}
    for d in wins:
        key = normalize_pillar(d.source_pillar)
        rev_by_pillar[key] = money(rev_by_pillar.get(key, 0.0) + float(d.deal_value or 0) + float(d.mrr or 0))
    leads_by_pillar = _qualified_leads_by_pillar(db, cid, start, end)
    top_rev = max(rev_by_pillar.items(), key=lambda kv: (kv[1], kv[0]), default=None)
    top_leads = max(leads_by_pillar.items(), key=lambda kv: (kv[1], kv[0]), default=None)

    return {
        "entity_id": cid,
        "week": label,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "pipeline_by_stage": pipeline,
        "open_deals": len(open_rows),
        "open_pipeline_usd": money(sum(float(d.deal_value or 0) + float(d.mrr or 0) for d in open_rows)),
        "new_deals": len(new_deals),
        "wins": [{"deal_id": d.id, "company": d.company_name, "one_time_usd": money(d.deal_value), "mrr_usd": money(d.mrr), "pillar": normalize_pillar(d.source_pillar)} for d in wins],
        "wins_count": len(wins),
        "lost_count": len(lost),
        "one_time_revenue_usd": money(sum(d.deal_value for d in wins)),
        "mrr_added_usd": money(sum(d.mrr for d in wins)),
        "mrr_start_usd": mrr_start,
        "mrr_end_usd": mrr_end,
        "mrr_change_usd": money(mrr_end - mrr_start),
        "cash_tracked": bool(cash),
        "cash_collected_usd": cash_collected if cash else None,
        "amc_renewals_due": renewals,
        "amc_renewals_due_count": len(renewals),
        "partner_payouts": {**payouts, "paid_this_week_usd": paid_week},
        "ai_spend_usd": ai_spend,
        "tool_spend_usd": tool_week,
        "tool_costs_monthly_usd": tools_monthly,
        "hours_saved": hours_saved_between(db, cid, start, end),
        "revenue_by_pillar": rev_by_pillar,
        "qualified_leads_by_pillar": leads_by_pillar,
        "top_pillar_by_revenue": {"pillar": top_rev[0], "revenue_usd": top_rev[1]} if top_rev and top_rev[1] > 0 else None,
        "top_pillar_by_qualified_leads": {"pillar": top_leads[0], "leads": top_leads[1]} if top_leads and top_leads[1] > 0 else None,
        "first_reply": _first_reply_stats(db, cid, start, end),
        "sample_only": has_only_sample_deals(db, cid),
        "computed_at": utcnow().isoformat(),
    }


def _usd(v: float | None) -> str:
    return "not tracked" if v is None else f"${float(v):,.2f}"


def _pillar(name: str | None) -> str:
    return PILLAR_LABELS.get(name or "", name or "")


def render_report(m: dict[str, Any], *, client_name: str = "") -> tuple[str, str]:
    """(plain text, Telegram HTML). Plain language, no em dashes."""
    head = f"Monday report {m['week']}" + (f" for {client_name}" if client_name else "")
    lines: list[str] = [head]
    if m.get("sample_only"):
        lines.append("Practice sample only: there are no real deals yet, so every number below is zero on purpose.")
    lines.append("")
    stage_bits = [f"{p['stage']} {p['count']}" for p in m["pipeline_by_stage"] if p["count"]]
    lines.append(f"Pipeline: {m['open_deals']} open deal(s) worth {_usd(m['open_pipeline_usd'])}" + (f" ({', '.join(stage_bits)})" if stage_bits else ""))
    lines.append(f"New deals this week: {m['new_deals']}")
    lines.append(f"Won this week: {m['wins_count']}" + (" (" + ", ".join(w["company"] or f"Deal {w['deal_id']}" for w in m["wins"][:5]) + ")" if m["wins"] else ""))
    sign = "+" if m["mrr_change_usd"] >= 0 else "-"
    lines.append(f"Monthly revenue (MRR): {_usd(m['mrr_end_usd'])} ({sign}{_usd(abs(m['mrr_change_usd']))} this week)")
    lines.append(f"One-time revenue won: {_usd(m['one_time_revenue_usd'])}")
    lines.append(f"Cash collected: {_usd(m['cash_collected_usd'])}")
    lines.append(f"AMC renewals due in the next weeks: {m['amc_renewals_due_count']}")
    pp = m["partner_payouts"]
    lines.append(f"Partner payouts due: {_usd(pp['due_usd'])} ({_usd(pp['ready_usd'])} ready to pay)")
    lines.append(f"AI spend: {_usd(m['ai_spend_usd'])}. Tool costs (entered by you): {_usd(m['tool_spend_usd'])}")
    lines.append(f"Hours saved by the tool: {m['hours_saved']['hours']}")
    tr = m.get("top_pillar_by_revenue")
    tl = m.get("top_pillar_by_qualified_leads")
    lines.append(f"Top pillar by revenue: {_pillar(tr['pillar']) + ' (' + _usd(tr['revenue_usd']) + ')' if tr else 'none this week'}")
    lines.append(f"Top pillar by qualified leads: {_pillar(tl['pillar']) + ' (' + str(tl['leads']) + ')' if tl else 'none this week'}")
    fr = m["first_reply"]
    if fr["replied"]:
        lines.append(f"Inbound first reply: median {fr['median_minutes']} min ({fr['replied']} of {fr['leads']} lead(s) replied)")
    else:
        lines.append(f"Inbound first reply: no replies recorded ({fr['leads']} lead(s))")
    text = clean_copy("\n".join(lines))

    html_lines = [f"<b>{html.escape(lines[0])}</b>"] + [html.escape(x) for x in lines[1:]]
    return text, clean_copy("\n".join(html_lines))


def build_weekly_report(
    db: Session,
    client_id: str,
    week: str | datetime | None = None,
    *,
    now: datetime | None = None,
    trigger: str = "button",
    store: bool = True,
) -> dict[str, Any]:
    """Compute, render and (by default) store the report for one week. Re-building refreshes the numbers."""
    cid = require_client_id(client_id)
    metrics = compute_weekly_metrics(db, cid, week, now=now)
    try:
        from core.knowledge_base import KnowledgeBase

        client_name = KnowledgeBase().get_entity(cid).name
    except Exception:  # noqa: BLE001
        client_name = cid
    text, html_body = render_report(metrics, client_name=client_name)
    row = None
    if store:
        row = db.scalars(scoped_select(WeeklyReport, cid, WeeklyReport.week_label == metrics["week"])).first()
        _label, start, end = week_bounds(metrics["week"])
        if row is None:
            row = WeeklyReport(client_id=cid, week_label=metrics["week"], period_start=start, period_end=end, trigger=trigger, sent_to_json=[])
            db.add(row)
        row.metrics_json = metrics
        row.text_body = text
        row.html_body = html_body
        row.sample_only = bool(metrics["sample_only"])
        db.flush()
    return {"id": row.id if row else None, "week": metrics["week"], "metrics": metrics, "text": text, "html": html_body}


def send_weekly_report(db: Session, client_id: str, week: str, *, users: list | None = None, trigger: str = "schedule") -> dict[str, Any]:
    """Deliver the stored report to the founder and sales (once per person per week)."""
    from core.team.telegram import send_text

    cid = require_client_id(client_id)
    report = build_weekly_report(db, cid, week, trigger=trigger)
    row = db.get(WeeklyReport, report["id"])
    ref = f"weekly:{cid}:{report['week']}"
    targets = users if users is not None else recipients_for_roles(db, cid, REPORT_ROLES)
    delivered = []
    for user in targets:
        already = db.scalars(
            select(TelegramMessageLog.id).where(
                TelegramMessageLog.user_id == user.id, TelegramMessageLog.kind == "weekly_report", TelegramMessageLog.item_ref == ref
            )
        ).first()
        if already is not None:
            continue
        log = send_text(db, client_id=cid, user=user, kind="weekly_report", text=report["html"], item_ref=ref)
        delivered.append({"user_id": user.id, "name": user.name, "delivered_via": log.delivered_via, "at": iso(log.created_at)})
    if row is not None and delivered:
        row.sent_to_json = list(row.sent_to_json or []) + delivered
    db.flush()
    return {**report, "delivered": delivered, "recipients": len(targets)}


def report_dict(row: WeeklyReport) -> dict[str, Any]:
    m = row.metrics_json or {}
    return {
        "id": row.id,
        "week": row.week_label,
        "period_start": iso(row.period_start),
        "period_end": iso(row.period_end),
        "sample_only": bool(row.sample_only),
        "text": row.text_body,
        "sent_to": row.sent_to_json or [],
        "trigger": row.trigger,
        "headline": {
            "wins": m.get("wins_count", 0),
            "mrr_end_usd": m.get("mrr_end_usd", 0.0),
            "mrr_change_usd": m.get("mrr_change_usd", 0.0),
            "one_time_revenue_usd": m.get("one_time_revenue_usd", 0.0),
            "new_deals": m.get("new_deals", 0),
        },
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def list_reports(db: Session, client_id: str, limit: int = 20) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(WeeklyReport, cid).order_by(WeeklyReport.period_start.desc()).limit(limit)).all()
    return [report_dict(r) for r in rows]
