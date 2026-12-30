"""Phase 1.5 Consolidation Done-Check tests."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.autonomy.service import compute_money_overview, toggle_auto_approve_rule
from core.connectors.registry import check_connection_health
from core.db.models import (
    AutoApproveRule,
    CRMDeal,
    InboxItemRecord,
    OpportunityRecord,
    SendRecord,
)
from core.jobs.runner import UnifiedJobRunner
from core.workflow.gates import evaluate_lead_gates
from core.workflow.inbox_service import approve_inbox_item
from core.workflow.offer_check import evaluate_offer_check
from core.workflow.pillars import get_client_active_pillars


def test_zero_legacy_router_and_approval_queue_usage_in_runtime_code() -> None:
    """Confirm no runtime Python module outside connection.py migration / models imports ApprovalItem or LLMRouter."""
    root = Path(__file__).resolve().parents[2]
    assert not (root / "core" / "llm" / "router.py").exists()

    violations: list[str] = []
    for py_file in root.rglob("*.py"):
        rel = py_file.relative_to(root).as_posix()
        if any(seg in rel for seg in (".venv/", "tests/", "__pycache__/", "core/db/models.py", "core/db/connection.py", "core/db/legacy_migration.py")):
            continue
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        for token in ("LLMRouter", "core.llm.router", "ApprovalItem", "approval_queue", "PipelineRun"):
            if token in txt:
                violations.append(f"{rel}: contains {token}")
    assert violations == [], f"Legacy references remain: {violations}"


def test_active_pillars_gates_honest_counts_and_approve_to_send(isolated_db: Session) -> None:
    # 1. Humble Solutions vs AssignXperts active_pillars & fixture isolation
    hs_pillars = get_client_active_pillars(isolated_db, "humble_solutions")
    ax_pillars = get_client_active_pillars(isolated_db, "assignxperts")
    assert "communities" in hs_pillars and "outbound" not in hs_pillars
    assert "outbound" in ax_pillars and "communities" not in ax_pillars

    runner_hs = UnifiedJobRunner(isolated_db, "humble_solutions")
    skipped_outbound = runner_hs.run_workflow("outbound_lead_find")
    assert skipped_outbound.status == "skipped"

    # 2. Content results_reader returns honest 0 when nothing has been posted via API
    rr = runner_hs.run_workflow("content_results_reader")
    assert rr.counts_json["found"] == 0

    # 3. Communities scan populates ONLY Humble items & Inbox Approve dispatches through Connector -> SendRecord
    comm_run = runner_hs.run_workflow("communities_find_check", limit=10)
    assert comm_run.status in ("completed", "completed_with_warnings")
    hs_inbox = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.client_id == "humble_solutions")).all()
    assert len(hs_inbox) >= 1
    assert all("assignx" not in it.title.lower() for it in hs_inbox)
    assert all(it.pillar in ("jobs", "content", "communities", "outbound", "tenders", "offline", "inbound") for it in hs_inbox)

    first = hs_inbox[0]
    approve_inbox_item(isolated_db, first.id, publish_now=True, reviewed_by="test_op")
    sends = isolated_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == first.id)).all()
    assert len(sends) == 1

    # 4. Money overview excludes origin="sample" deals
    isolated_db.add(
        CRMDeal(
            entity_id="humble_solutions",
            company_name="Sample Fake Deal",
            deal_value=99999.0,
            mrr=9999.0,
            stage="Won",
            origin="sample",
        )
    )
    isolated_db.commit()
    money = compute_money_overview(isolated_db, "humble_solutions")
    assert money["one_time_won_usd"] < 99999.0

    # 5. Upwork is never healthy without an alert source (Gmail label + Gmail access); client ID alone = not_configured
    from core.connectors.registry import toggle_connection_mode

    toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="upwork",
        mode="real",
        config_updates={"UPWORK_CLIENT_ID": "only_client_id"},
    )
    upwork_health = check_connection_health(isolated_db, client_id="humble_solutions", service="upwork")
    assert upwork_health.healthy is False
    assert upwork_health.status == "not_configured"

    # 6. Offer Check verifies complete Business Profile vs placeholder state
    hs_offer = evaluate_offer_check(isolated_db, "humble_solutions")
    ax_offer = evaluate_offer_check(isolated_db, "assignxperts")
    assert isinstance(hs_offer["ready_for_live"], bool)
    assert "checks" in ax_offer

    # 7. Gate 1 cross-pillar dedup & Gate 3 human-only block
    isolated_db.add(
        CRMDeal(
            entity_id="assignxperts",
            company_entity="AssignXperts",
            company_name="LockedCorp",
            domain="lockedcorp.io",
            notes="Active deal domain lockedcorp.io",
            stage="Proposal",
            account_owner="lead_rep",
            origin="live",
        )
    )
    isolated_db.commit()
    g1 = evaluate_lead_gates(
        isolated_db,
        client_id="assignxperts",
        email="ops@lockedcorp.io",
        body="Asking about contract terms and custom price quote for 12 clinics.",
        score=9,
    )
    assert g1.dedup_matched is True
    assert g1.kept_owner == "lead_rep"
    # Gate 2: a high score alone is NOT Tier 1 (no budget line, target account, partner or AMC+build signal)
    assert g1.tier == 2
    assert g1.may_ai_speak is False


def test_auto_approve_earned_rule_dispatches_automatically(isolated_db: Session) -> None:
    for idx in range(20):
        isolated_db.add(
            InboxItemRecord(
                pillar="jobs",
                client_id="humble_solutions",
                platform="upwork",
                title=f"Approved bid {idx}",
                draft_text="Proposal text",
                decision="approved",
            )
        )
    isolated_db.commit()
    toggle_auto_approve_rule(isolated_db, client_id="humble_solutions", workflow="jobs_find_check", enabled=True)
    rule = isolated_db.scalars(
        select(AutoApproveRule).where(
            AutoApproveRule.client_id == "humble_solutions",
            AutoApproveRule.workflow == "jobs_find_check",
        )
    ).first()
    assert rule is not None and rule.enabled is True

    run = UnifiedJobRunner(isolated_db, "humble_solutions").run_workflow("jobs_find_check", limit=5)
    assert run.counts_json["drafted"] >= 1
    job_inbox = isolated_db.scalars(
        select(InboxItemRecord).where(
            InboxItemRecord.client_id == "humble_solutions",
            InboxItemRecord.pillar == "jobs",
            InboxItemRecord.decision.in_(("handed_off", "sent")),
        )
    ).all()
    assert len(job_inbox) >= 1
    assert any(it.reviewed_by == "auto_approve:jobs_find_check" for it in job_inbox)
