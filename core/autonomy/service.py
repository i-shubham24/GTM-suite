"""Phase 3 & Phase 4 services: Money metrics, Case Study Writer, Auto-Approve gates, and Weekly Learning."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.ai.runner import HELPERS_DIR, HelperRunner
from core.db.models import (
    AICallRecord,
    ApprovalItem,
    AutoApproveRule,
    CRMDeal,
    LearningSuggestion,
    LLMRun,
    OpportunityRecord,
    PartnerCommission,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record

DEFAULT_WORKFLOWS = (
    "jobs_find_check",
    "communities_find_check",
    "content_competitor_watch",
    "outbound_reply_sorter",
    "tenders_find_read",
)


def measure_approval_rates(db: Session, client_id: str) -> list[dict[str, Any]]:
    """Measure first-try approval rate per workflow strictly within client_id and sync AutoApproveRule."""
    cid = require_client_id(client_id)
    decided = db.scalars(
        scoped_select(ApprovalItem, cid, ApprovalItem.status.in_(("approved", "copy_ready", "published", "rejected")))
    ).all()

    stats_by_wf: dict[str, list[ApprovalItem]] = {wf: [] for wf in DEFAULT_WORKFLOWS}
    pillar_to_wf = {
        "pillar1_listings": "jobs_find_check",
        "jobs": "jobs_find_check",
        "pillar3_qa": "communities_find_check",
        "communities": "communities_find_check",
        "pillar2_content": "content_competitor_watch",
        "content": "content_competitor_watch",
        "pillar4_outbound": "outbound_reply_sorter",
        "outbound": "outbound_reply_sorter",
        "gem_portal": "tenders_find_read",
        "tenders": "tenders_find_read",
    }
    for item in decided:
        wf = pillar_to_wf.get(item.pillar, "communities_find_check")
        stats_by_wf.setdefault(wf, []).append(item)

    existing = {r.workflow: r for r in db.scalars(scoped_select(AutoApproveRule, cid)).all()}
    output: list[dict[str, Any]] = []
    for wf in DEFAULT_WORKFLOWS:
        rows = stats_by_wf.get(wf, [])
        sample_size = len(rows)
        first_try_ok = sum(
            1
            for r in rows
            if r.status != "rejected" and (not r.edited_text or r.edited_text.strip() == r.draft_text.strip())
        )
        rate = round(first_try_ok / sample_size, 3) if sample_size > 0 else 0.0
        rule = existing.get(wf)
        if rule is None:
            rule = AutoApproveRule(
                client_id=cid,
                workflow=wf,
                enabled=False,
                min_approval_rate=0.90,
                min_sample_size=20,
                measured_approval_rate=rate,
                sample_size=sample_size,
            )
            db.add(rule)
            db.flush()
        else:
            rule.measured_approval_rate = rate
            rule.sample_size = sample_size
            # Safety guard: disable auto-approve automatically if measured quality drops below threshold
            if rule.enabled and (sample_size < rule.min_sample_size or rate < rule.min_approval_rate):
                rule.enabled = False
                rule.notes = "Auto-paused: approval rate fell below 90% threshold."
        output.append({
            "id": rule.id,
            "client_id": cid,
            "workflow": rule.workflow,
            "enabled": rule.enabled,
            "eligible": sample_size >= rule.min_sample_size and rate >= rule.min_approval_rate,
            "min_approval_rate": rule.min_approval_rate,
            "min_sample_size": rule.min_sample_size,
            "measured_approval_rate": rule.measured_approval_rate,
            "sample_size": rule.sample_size,
            "notes": rule.notes,
        })
    db.commit()
    return output


def toggle_auto_approve_rule(
    db: Session,
    *,
    client_id: str,
    workflow: str,
    enabled: bool,
    force_for_test: bool = False,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    rules = measure_approval_rates(db, cid)
    rule = db.scalars(scoped_select(AutoApproveRule, cid, AutoApproveRule.workflow == workflow)).first()
    if rule is None:
        raise ValueError(f"Unknown workflow '{workflow}'")
    if enabled and not force_for_test:
        if rule.sample_size < rule.min_sample_size or rule.measured_approval_rate < rule.min_approval_rate:
            raise ValueError(
                f"Cannot enable auto-approve yet: requires >= {int(rule.min_approval_rate * 100)}% first-try approval "
                f"over >= {rule.min_sample_size} items (currently {int(rule.measured_approval_rate * 100)}% over {rule.sample_size})."
            )
    rule.enabled = enabled
    db.commit()
    db.refresh(rule)
    return next((r for r in rules if r["workflow"] == workflow), {}) | {"enabled": rule.enabled}


def run_weekly_learning(db: Session, client_id: str) -> list[dict[str, Any]]:
    """Stage LearningSuggestion rows from recent rejections & won deals for human approval."""
    cid = require_client_id(client_id)
    rejected = db.scalars(
        scoped_select(ApprovalItem, cid, ApprovalItem.status == "rejected").limit(10)
    ).all()
    won_deals = db.scalars(
        scoped_select(CRMDeal, cid, CRMDeal.stage == "Won").limit(5)
    ).all()

    created: list[LearningSuggestion] = []
    for item in rejected:
        rationale = item.reviewer_notes.strip() or "Operator rejected draft; treat as negative training signal."
        sug = LearningSuggestion(
            client_id=cid,
            helper_name="reply_writer" if "pillar3" in item.pillar else "lead_checker_threads",
            source_kind="rejection",
            input_json={"title": item.title, "platform": item.platform},
            suggested_output_json={"score": 2, "category": "trap_or_no_fit", "reasons": [rationale]},
            rationale=f"Rejected Approval #{item.id}: {rationale}",
            status="pending",
        )
        db.add(sug)
        created.append(sug)

    for deal in won_deals:
        sug = LearningSuggestion(
            client_id=cid,
            helper_name="lead_checker_companies" if deal.company_entity.lower().startswith("assign") else "lead_checker_jobs",
            source_kind="won_deal",
            input_json={"company_name": deal.company_name, "source_pillar": deal.source_pillar, "notes": deal.notes},
            suggested_output_json={"score": 9, "category": "high_intent", "revenue_model": deal.revenue_model},
            rationale=f"Won Deal #{deal.id} (${deal.deal_value:.0f} one-time, ${deal.mrr:.0f}/mo MRR).",
            status="pending",
        )
        db.add(sug)
        created.append(sug)

    db.commit()
    return [
        {
            "id": s.id,
            "helper_name": s.helper_name,
            "source_kind": s.source_kind,
            "rationale": s.rationale,
            "status": s.status,
            "input": s.input_json,
            "suggested_output": s.suggested_output_json,
        }
        for s in created
    ]


def decide_learning_suggestion(db: Session, *, client_id: str, suggestion_id: int, approve: bool) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = verify_client_record(db, LearningSuggestion, suggestion_id, cid)
    if row is None:
        raise ValueError("Learning suggestion not found for this client")
    row.status = "approved" if approve else "dismissed"
    if approve:
        ex_path = HELPERS_DIR / row.helper_name / "examples.jsonl"
        if ex_path.parent.exists():
            line = json.dumps({"input": row.input_json, "expected_output": row.suggested_output_json}, ensure_ascii=False)
            with ex_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    db.commit()
    return {"id": row.id, "status": row.status, "helper_name": row.helper_name}


def generate_won_case_study(db: Session, *, client_id: str, deal_id: int) -> ApprovalItem:
    """Turn a Won CRMDeal into a Website & Portfolio case study draft queued for human approval."""
    cid = require_client_id(client_id)
    deal = verify_client_record(db, CRMDeal, deal_id, cid)
    if deal is None:
        raise ValueError("Deal not found for this client")

    runner = HelperRunner(db, cid)
    out, ai_mode = runner.run(
        "case_study_writer",
        {
            "title": f"{deal.company_name} ({deal.source_pillar})",
            "company_name": deal.company_name,
            "body": f"Model: {deal.revenue_model}. Deal value: ${deal.deal_value:.0f}, MRR: ${deal.mrr:.0f}/mo. Notes: {deal.notes}",
        },
        prefer_real=True,
    )
    draft_body = (
        f"# Case Study: {deal.company_name}\n\n"
        f"**Problem**: {deal.notes or 'Needed structured technical & growth delivery.'}\n"
        f"**Solution**: Executed under {deal.source_pillar} ({deal.revenue_model}).\n"
        f"**Verified Result**: Deal Value ${deal.deal_value:,.0f} · Monthly Recurring Revenue ${deal.mrr:,.0f}/mo.\n\n"
        f"{out.get('summary', '')}"
    )
    item = ApprovalItem(
        pillar="foundation",
        entity_id=cid,
        source_ref=f"deal:{deal.id}",
        platform="website",
        channel_label="Website & Portfolio Case Study",
        source_url="",
        title=f"Case Study: {deal.company_name} ({deal.revenue_model})",
        context_preview=f"Generated from Deal #{deal.id} using verified DB revenue figures only.",
        draft_text=draft_body,
        intent_score=9,
        safety_flags_json=["real_numbers_only"],
        status="pending",
        origin="manual",
        ai_mode=ai_mode,
        send_mode="not_sent",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def compute_money_overview(db: Session, client_id: str) -> dict[str, Any]:
    """Compile cash flow, MRR, partner payouts, AI cost, and cost-per-lead per pillar."""
    cid = require_client_id(client_id)
    deals = db.scalars(scoped_select(CRMDeal, cid)).all()
    won_deals = [d for d in deals if d.stage == "Won"]

    one_time_won = round(sum(float(d.deal_value or 0.0) for d in won_deals), 2)
    active_mrr = round(sum(float(d.mrr or 0.0) for d in won_deals), 2)
    pipeline_value = round(sum(float(d.deal_value or 0.0) + float(d.mrr or 0.0) * 6 for d in deals if d.stage != "Lost"), 2)

    rev_by_pillar: dict[str, float] = {}
    for d in won_deals:
        rev_by_pillar[d.source_pillar] = round(
            rev_by_pillar.get(d.source_pillar, 0.0) + float(d.deal_value or 0.0) + float(d.mrr or 0.0),
            2,
        )

    deal_ids = [d.id for d in deals]
    commissions = (
        db.scalars(select(PartnerCommission).where(PartnerCommission.deal_id.in_(deal_ids))).all()
        if deal_ids
        else []
    )
    payouts_due = round(sum(float(c.commission_amount or 0.0) for c in commissions if c.status != "Paid"), 2)
    payouts_paid = round(sum(float(c.commission_amount or 0.0) for c in commissions if c.status == "Paid"), 2)

    ai_cost_calls = float(
        db.scalar(select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(AICallRecord.client_id == cid)) or 0.0
    )
    ai_cost_legacy = float(
        db.scalar(select(func.coalesce(func.sum(LLMRun.estimated_cost_usd), 0.0)).where(LLMRun.entity_id == cid)) or 0.0
    )
    total_ai_spend = round(ai_cost_calls + ai_cost_legacy, 4)

    qual_leads = int(
        db.scalar(
            select(func.count(OpportunityRecord.id)).where(
                OpportunityRecord.client_id == cid,
                OpportunityRecord.score >= 7,
            )
        )
        or 0
    )
    cost_per_qualified_lead = round(total_ai_spend / qual_leads, 4) if qual_leads > 0 else 0.0

    return {
        "client_id": cid,
        "one_time_won_usd": one_time_won,
        "active_mrr_usd": active_mrr,
        "projected_annual_mrr_usd": round(active_mrr * 12, 2),
        "pipeline_value_usd": pipeline_value,
        "partner_payouts_due_usd": payouts_due,
        "partner_payouts_paid_usd": payouts_paid,
        "ai_spend_usd": total_ai_spend,
        "qualified_leads_count": qual_leads,
        "cost_per_qualified_lead_usd": cost_per_qualified_lead,
        "revenue_by_pillar": rev_by_pillar,
    }
