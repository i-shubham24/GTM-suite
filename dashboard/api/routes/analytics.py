"""Unified telemetry, pipeline funnel, and connector readiness analytics from shared core tables."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings, load_routing_config
from core.connectors.registry import is_practice_mode_active
from core.db.connection import get_db
from core.db.models import (
    AICallRecord,
    CRMDeal,
    InboxItemRecord,
    OpportunityRecord,
    PartnerCommission,
    RunRecord,
)
from core.workflow.inbox_service import get_inbox_counts
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def get_analytics_overview(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    settings = get_settings()
    routing = load_routing_config()
    tiers_cfg = routing.get("tiers", {})
    fast_rates = tiers_cfg.get("fast_cheap", {})
    writer_rates = tiers_cfg.get("writer", {})
    g_in_rate = float(fast_rates.get("input_cost_per_1m_usd", 0.15))
    g_out_rate = float(fast_rates.get("output_cost_per_1m_usd", 0.60))
    c_in_rate = float(writer_rates.get("input_cost_per_1m_usd", 3.00))
    c_out_rate = float(writer_rates.get("output_cost_per_1m_usd", 15.00))

    opp_stmt = select(OpportunityRecord.status, func.count(OpportunityRecord.id)).group_by(OpportunityRecord.status)
    if entity_id:
        opp_stmt = opp_stmt.where(OpportunityRecord.client_id == entity_id)
    opp_by_status = {str(s): int(c) for s, c in db.execute(opp_stmt).all()}

    approvals_by_status = get_inbox_counts(db, entity_id=entity_id)

    ai_stmt = select(
        AICallRecord.ai_mode,
        AICallRecord.helper_name,
        func.count(AICallRecord.id),
        func.coalesce(func.sum(AICallRecord.input_tokens), 0),
        func.coalesce(func.sum(AICallRecord.output_tokens), 0),
        func.coalesce(func.sum(AICallRecord.cost_usd), 0.0),
    ).group_by(AICallRecord.ai_mode, AICallRecord.helper_name)
    if entity_id:
        ai_stmt = ai_stmt.where(AICallRecord.client_id == entity_id)
    ai_rows = db.execute(ai_stmt).all()

    llm_breakdown = [
        {
            "provider": mode,
            "task_tier": helper_name,
            "calls": int(calls),
            "input_tokens": int(in_tok),
            "output_tokens": int(out_tok),
            "cost_usd": round(float(cost), 6),
        }
        for mode, helper_name, calls, in_tok, out_tok, cost in ai_rows
    ]

    llm_by_pillar = []
    actual_cost_total = 0.0
    projected_hybrid_total = 0.0
    projected_all_claude_total = 0.0
    for mode, helper_name, calls, in_tok, out_tok, cost in ai_rows:
        in_t = int(in_tok)
        out_t = int(out_tok)
        actual = float(cost)
        actual_cost_total += actual
        is_fast = "checker" in str(helper_name) or "sorter" in str(helper_name) or "finder" in str(helper_name)
        proj_cost = (
            (in_t / 1_000_000) * g_in_rate + (out_t / 1_000_000) * g_out_rate
            if is_fast
            else (in_t / 1_000_000) * c_in_rate + (out_t / 1_000_000) * c_out_rate
        )
        all_claude = (in_t / 1_000_000) * c_in_rate + (out_t / 1_000_000) * c_out_rate
        projected_hybrid_total += proj_cost
        projected_all_claude_total += all_claude
        llm_by_pillar.append({
            "pillar": str(helper_name),
            "task_tier": "fast_cheap" if is_fast else "writer",
            "calls": int(calls),
            "input_tokens": in_t,
            "output_tokens": out_t,
            "actual_cost_usd": round(actual, 6),
            "projected_cost_usd": round(proj_cost, 6),
        })

    savings_usd = max(0.0, projected_all_claude_total - projected_hybrid_total)
    savings_pct = round((savings_usd / projected_all_claude_total) * 100, 1) if projected_all_claude_total > 0 else 0.0

    recent_ai_stmt = select(AICallRecord).order_by(AICallRecord.created_at.desc(), AICallRecord.id.desc()).limit(15)
    if entity_id:
        recent_ai_stmt = recent_ai_stmt.where(AICallRecord.client_id == entity_id)
    recent_ai = db.scalars(recent_ai_stmt).all()

    recent_runs_stmt = select(RunRecord).order_by(RunRecord.started_at.desc()).limit(10)
    if entity_id:
        recent_runs_stmt = recent_runs_stmt.where(RunRecord.client_id == entity_id)
    recent_runs = db.scalars(recent_runs_stmt).all()

    deals_stmt = select(func.count(CRMDeal.id))
    booked_stmt = select(func.count(CRMDeal.id)).where(CRMDeal.stage == "Call Booked")
    mrr_stmt = select(func.coalesce(func.sum(CRMDeal.mrr), 0.0)).where(CRMDeal.stage == "Won")
    if entity_id:
        deals_stmt = deals_stmt.where(CRMDeal.entity_id == entity_id)
        booked_stmt = booked_stmt.where(CRMDeal.entity_id == entity_id)
        mrr_stmt = mrr_stmt.where(CRMDeal.entity_id == entity_id)
    total_deals = db.scalar(deals_stmt) or 0
    booked_calls = db.scalar(booked_stmt) or 0
    won_mrr = db.scalar(mrr_stmt) or 0.0
    pending_payouts = (
        db.scalar(
            select(func.coalesce(func.sum(PartnerCommission.commission_amount), 0.0)).where(
                PartnerCommission.status == "Ready for Payout"
            )
        )
        or 0.0
    )

    practice_info = is_practice_mode_active(db, entity_id or "humble_solutions")

    return {
        "funnel": {
            "total_opportunities": sum(opp_by_status.values()),
            "filtered_out": opp_by_status.get("skipped", 0),
            "qualified_or_drafted": sum(
                opp_by_status.get(k, 0) for k in ("qualified", "drafted", "in_inbox", "approved", "handed_off", "sent")
            ),
            "pending_approval": approvals_by_status.get("pending", 0),
            "copy_ready": approvals_by_status.get("copy_ready", 0),
            "published": approvals_by_status.get("published", 0),
            "rejected": approvals_by_status.get("rejected", 0),
        },
        "crm_summary": {
            "total_deals": int(total_deals),
            "booked_calls": int(booked_calls),
            "won_mrr_usd": round(float(won_mrr), 2),
            "ready_partner_payouts_usd": round(float(pending_payouts), 2),
        },
        "llm_breakdown": llm_breakdown,
        "llm_by_pillar": llm_by_pillar,
        "savings_summary": {
            "actual_cost_usd": round(actual_cost_total, 6),
            "projected_hybrid_cost_usd": round(projected_hybrid_total, 6),
            "projected_all_claude_cost_usd": round(projected_all_claude_total, 6),
            "savings_usd": round(savings_usd, 6),
            "savings_pct": savings_pct,
        },
        "recent_llm_runs": [
            {
                "id": r.id,
                "pillar": r.helper_name,
                "entity_id": r.client_id,
                "task_tier": r.ai_mode,
                "task_name": r.helper_name,
                "provider": r.ai_mode,
                "model": r.model,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "estimated_cost_usd": r.cost_usd,
                "latency_ms": r.latency_ms,
                "status": "ok" if not r.error else "warning",
                "created_at": r.created_at,
            }
            for r in recent_ai
        ],
        "provider_status": {
            "mode": {
                "configured": settings.llm_mode,
                "mock_fallback_active": practice_info["in_practice"],
            },
            "gemini": {"configured": bool(settings.gemini_api_key)},
            "claude": {"configured": bool(settings.anthropic_api_key)},
            "reddit_oauth": {"configured": settings.has_reddit_publish_creds},
            "discord_bot": {"configured": settings.has_discord_creds},
            "twenty_crm": {"configured": bool(settings.twenty_crm_url and settings.twenty_crm_api_key)},
            "hubspot": {"configured": bool(settings.hubspot_access_token)},
            "calcom_webhook": {"configured": bool(settings.calcom_webhook_secret)},
            "n8n": {"configured": bool(settings.n8n_webhook_url)},
            "worker": {
                "enabled": settings.worker_enabled,
                "poll_interval_minutes": settings.pillar3_poll_interval_minutes,
            },
            "hosting": {
                "app_domain": settings.app_domain,
                "conversion_hub_url": settings.conversion_hub_url,
                "auth_enabled": settings.auth_enabled,
                "environment": settings.environment,
            },
        },
        "recent_pipeline_runs": [
            {
                "id": r.id,
                "pillar": r.workflow,
                "entity_id": r.client_id,
                "trigger": r.trigger,
                "ingested_count": (r.counts_json or {}).get("found", 0),
                "triaged_count": (r.counts_json or {}).get("found", 0),
                "qualified_count": (r.counts_json or {}).get("qualified", 0),
                "drafted_count": (r.counts_json or {}).get("drafted", 0),
                "status": r.status,
                "summary": r.summary,
                "started_at": r.started_at,
            }
            for r in recent_runs
        ],
    }
