"""LLM routing telemetry, pipeline funnel, and connector readiness analytics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings, load_routing_config
from core.db.connection import get_db
from core.db.models import ApprovalItem, CRMDeal, LLMRun, PartnerCommission, PipelineRun, QAOpportunity
from core.llm.router import LLMRouter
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
    gemini_rates = tiers_cfg.get("triage_fast", {})
    claude_rates = tiers_cfg.get("craft_nuance", {})
    g_in_rate = float(gemini_rates.get("input_cost_per_1m_usd", 0.15))
    g_out_rate = float(gemini_rates.get("output_cost_per_1m_usd", 0.60))
    c_in_rate = float(claude_rates.get("input_cost_per_1m_usd", 3.00))
    c_out_rate = float(claude_rates.get("output_cost_per_1m_usd", 15.00))

    llm_router = LLMRouter()

    opp_stmt = select(QAOpportunity.status, func.count(QAOpportunity.id)).group_by(QAOpportunity.status)
    if entity_id:
        opp_stmt = opp_stmt.where(QAOpportunity.entity_id == entity_id)
    opp_rows = db.execute(opp_stmt).all()
    opp_by_status = {str(s): int(c) for s, c in opp_rows}

    app_stmt = select(ApprovalItem.status, func.count(ApprovalItem.id)).group_by(ApprovalItem.status)
    if entity_id:
        app_stmt = app_stmt.where(ApprovalItem.entity_id == entity_id)
    app_rows = db.execute(app_stmt).all()
    approvals_by_status = {str(s): int(c) for s, c in app_rows}

    llm_stmt = select(
        LLMRun.provider,
        LLMRun.task_tier,
        func.count(LLMRun.id),
        func.coalesce(func.sum(LLMRun.input_tokens), 0),
        func.coalesce(func.sum(LLMRun.output_tokens), 0),
        func.coalesce(func.sum(LLMRun.estimated_cost_usd), 0.0),
    ).group_by(LLMRun.provider, LLMRun.task_tier)
    if entity_id:
        llm_stmt = llm_stmt.where(LLMRun.entity_id == entity_id)
    llm_rows = db.execute(llm_stmt).all()

    llm_breakdown = [
        {
            "provider": provider,
            "task_tier": tier,
            "calls": int(calls),
            "input_tokens": int(in_tok),
            "output_tokens": int(out_tok),
            "cost_usd": round(float(cost), 6),
        }
        for provider, tier, calls, in_tok, out_tok, cost in llm_rows
    ]

    pillar_stmt = select(
        LLMRun.pillar,
        LLMRun.task_tier,
        func.count(LLMRun.id),
        func.coalesce(func.sum(LLMRun.input_tokens), 0),
        func.coalesce(func.sum(LLMRun.output_tokens), 0),
        func.coalesce(func.sum(LLMRun.estimated_cost_usd), 0.0),
    ).group_by(LLMRun.pillar, LLMRun.task_tier)
    if entity_id:
        pillar_stmt = pillar_stmt.where(LLMRun.entity_id == entity_id)
    pillar_rows = db.execute(pillar_stmt).all()

    llm_by_pillar = []
    actual_cost_total = 0.0
    projected_hybrid_total = 0.0
    projected_all_claude_total = 0.0

    for pillar, tier, calls, in_tok, out_tok, cost in pillar_rows:
        in_t = int(in_tok)
        out_t = int(out_tok)
        actual = float(cost)
        actual_cost_total += actual
        if tier == "triage_fast":
            proj_cost = (in_t / 1_000_000) * g_in_rate + (out_t / 1_000_000) * g_out_rate
        else:
            proj_cost = (in_t / 1_000_000) * c_in_rate + (out_t / 1_000_000) * c_out_rate
        all_claude = (in_t / 1_000_000) * c_in_rate + (out_t / 1_000_000) * c_out_rate
        projected_hybrid_total += proj_cost
        projected_all_claude_total += all_claude
        llm_by_pillar.append(
            {
                "pillar": str(pillar),
                "task_tier": str(tier),
                "calls": int(calls),
                "input_tokens": in_t,
                "output_tokens": out_t,
                "actual_cost_usd": round(actual, 6),
                "projected_cost_usd": round(proj_cost, 6),
            }
        )

    savings_usd = max(0.0, projected_all_claude_total - projected_hybrid_total)
    savings_pct = round((savings_usd / projected_all_claude_total) * 100, 1) if projected_all_claude_total > 0 else 0.0

    recent_llm_stmt = select(LLMRun).order_by(LLMRun.created_at.desc(), LLMRun.id.desc()).limit(15)
    if entity_id:
        recent_llm_stmt = recent_llm_stmt.where(LLMRun.entity_id == entity_id)
    recent_llm = db.scalars(recent_llm_stmt).all()

    recent_runs_stmt = select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(10)
    if entity_id:
        recent_runs_stmt = recent_runs_stmt.where(PipelineRun.entity_id == entity_id)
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

    return {
        "funnel": {
            "total_opportunities": sum(opp_by_status.values()),
            "filtered_out": opp_by_status.get("filtered_out", 0),
            "qualified_or_drafted": sum(
                opp_by_status.get(k, 0) for k in ("drafted", "approved", "posted", "qualified_queued")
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
                "pillar": r.pillar,
                "entity_id": r.entity_id,
                "task_tier": r.task_tier,
                "task_name": r.task_name,
                "provider": r.provider,
                "model": r.model,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "estimated_cost_usd": r.estimated_cost_usd,
                "latency_ms": r.latency_ms,
                "status": r.status,
                "created_at": r.created_at,
            }
            for r in recent_llm
        ],
        "provider_status": {
            **llm_router.provider_status(),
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
                "pillar": r.pillar,
                "entity_id": r.entity_id,
                "trigger": r.trigger,
                "ingested_count": r.ingested_count,
                "triaged_count": r.triaged_count,
                "qualified_count": r.qualified_count,
                "drafted_count": r.drafted_count,
                "status": r.status,
                "summary": r.summary,
                "started_at": r.started_at,
            }
            for r in recent_runs
        ],
    }
