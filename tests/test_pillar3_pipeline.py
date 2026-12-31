"""End-to-end tests for Pillar 3 Q/A discovery, triage, drafting, approval, and digest."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord
from core.workflow.inbox_service import to_ui_item_dict
from pillars.communities.digest import generate_weekly_digest
from pillars.communities.pipeline import Pillar3Pipeline


def test_pillar3_end_to_end_pipeline_and_deduplication(isolated_db: Session) -> None:
    pipeline = Pillar3Pipeline(force_llm_mode="mock")

    # Run strictly on deterministic fixture source
    run1 = pipeline.run_scan(isolated_db, fixtures_only=True)
    assert run1.ingested_count == 6
    assert run1.triaged_count == 6
    assert run1.qualified_count == 5
    assert run1.drafted_count == 5

    noise_find = isolated_db.scalar(select(FindRecord).where(FindRecord.external_id == "demo_reddit_noise_6"))
    assert noise_find is not None
    noise = isolated_db.scalar(select(OpportunityRecord).where(OpportunityRecord.find_id == noise_find.id))
    assert noise is not None
    assert noise.status == "skipped"

    pending = isolated_db.scalars(
        select(InboxItemRecord).where(InboxItemRecord.decision == "pending")
    ).all()
    assert len(pending) == 5

    # Re-running scan must deduplicate existing external IDs cleanly
    run2 = pipeline.run_scan(isolated_db, fixtures_only=True)
    assert run2.triaged_count == 0
    assert run2.drafted_count == 0


def test_manual_capture_approve_and_weekly_digest(isolated_db: Session) -> None:
    pipeline = Pillar3Pipeline(force_llm_mode="mock")
    captured = pipeline.capture_manual_thread(
        isolated_db,
        platform="linkedin",
        title="Need monthly website maintenance and Core Web Vitals rescue in UK",
        body="Our London B2B SaaS site keeps slowing down after contractor left.",
        url="https://linkedin.com/posts/test-123",
    )
    assert captured["qualified"] is True
    assert captured["drafted"] is True
    approval = captured["approval"]
    assert approval is not None
    assert "copy_only_platform" in approval.safety_flags_json

    # Approve with inline edit
    approved = pipeline.approve_and_dispatch(
        isolated_db,
        approval_id=approval.id,
        edited_text="Edited helpful answer without promotional links.",
        publish_now=True,  # LinkedIn is copy-only -> safely resolves to handed_off (UI copy_ready)
    )
    assert to_ui_item_dict(approved)["status"] == "copy_ready"
    assert approved.edited_text == "Edited helpful answer without promotional links."

    # Compile weekly Substack digest from approved thread
    digest = generate_weekly_digest(isolated_db, week_label="2026-W52", force_llm_mode="mock")
    assert "2026-W52" in digest.title
    assert approval.id in digest.source_approval_ids_json
    assert len(digest.markdown_draft) > 100


def test_in_app_live_finder_and_strategy_plan(isolated_db: Session, monkeypatch) -> None:
    from core.config import get_settings
    from pillars.communities.adapters.base import IngestedPost
    from pillars.communities.live_finder import InAppLiveFinder, build_newbie_strategy_plan

    finder = InAppLiveFinder()
    monkeypatch.setattr(
        finder,
        "_search_hn",
        lambda q, limit=4: [
            IngestedPost(
                external_id="hn_demo_1",
                platform="linkedin",
                url="https://news.ycombinator.com/item?id=999",
                author="founder_uk",
                title="Need white-label Next.js & Shopify AMC tech partner in UK",
                body="Our agency wants a reliable engineering pod for monthly client maintenance retainers.",
                channel_label="HN Founders",
            )
        ],
    )
    monkeypatch.setattr(finder, "_search_stackexchange", lambda q, limit=4: [])
    monkeypatch.setattr(finder, "_search_google_rss", lambda q, limit=4: [])
    monkeypatch.setattr(finder, "_search_reddit", lambda s, q, limit=4: [])
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()

    try:
        res = finder.search_and_triage(isolated_db, query="white label nextjs amc", scope="all", auto_draft=True)
        assert res["searched_count"] == 1
        assert res["qualified_count"] == 1
        assert res["drafted_count"] == 1
        assert len(res["items"]) == 1

        plan = build_newbie_strategy_plan(isolated_db, entity_id="humble_solutions")
        assert len(plan.daily_steps) == 3
        assert len(plan.recommended_keywords) >= 3
        assert len(plan.content_ideas_from_qa) >= 1
    finally:
        get_settings.cache_clear()
