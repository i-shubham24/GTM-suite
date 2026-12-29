"""Tests for the Gemini + Claude collaborative LLM router and telemetry."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import LLMRun
from core.llm.router import LLMRouter
from core.llm.types import DraftReplyResult, TriageResult


def test_router_triage_and_craft_log_telemetry(isolated_db: Session) -> None:
    router = LLMRouter(db=isolated_db, force_mode="mock")

    triage_res = router.run(
        tier="triage_fast",
        task_name="qa_intent_scoring",
        pillar="pillar3_qa",
        entity_id="humble_solutions",
        system_prompt="Score intent",
        user_prompt="PLATFORM: reddit\nTITLE: Need white-label agency dev partner\nBODY: Overflow client work",
        schema=TriageResult,
    )
    assert triage_res.parsed.intent_score >= 7
    assert triage_res.parsed.intent_score <= 10
    assert triage_res.parsed.matched_service == "tech_outsourcing"
    assert triage_res.parsed.should_draft is True

    draft_res = router.run(
        tier="craft_nuance",
        task_name="qa_reply_drafting",
        pillar="pillar3_qa",
        entity_id="humble_solutions",
        system_prompt="Draft helpful reply",
        user_prompt="PLATFORM: reddit\nMATCHED_SERVICE: tech_outsourcing\nCASE_STUDY_ID: cs_agency_whitelabel",
        schema=DraftReplyResult,
    )
    assert len(draft_res.parsed.reply_text) > 50
    assert "no_links_included" in draft_res.parsed.safety_flags

    runs = isolated_db.scalars(select(LLMRun)).all()
    assert len(runs) == 2
    assert {r.task_tier for r in runs} == {"triage_fast", "craft_nuance"}
    assert all(r.status == "ok" for r in runs)


def test_router_filters_noise_with_low_score(isolated_db: Session) -> None:
    router = LLMRouter(db=isolated_db, force_mode="mock")
    triage_res = router.run(
        tier="triage_fast",
        task_name="qa_intent_scoring",
        pillar="pillar3_qa",
        entity_id="humble_solutions",
        system_prompt="Score intent",
        user_prompt="TITLE: Self-Promotion Sunday upvote meme!",
        schema=TriageResult,
    )
    assert triage_res.parsed.intent_score <= 3
    assert triage_res.parsed.intent_category == "noise"
    assert triage_res.parsed.should_draft is False
