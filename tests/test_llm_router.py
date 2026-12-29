"""Tests for unified HelperRunner, Practice AI v2, and removal of legacy LLMRouter."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import AICallRecord


def test_helper_runner_triage_and_craft_log_telemetry(isolated_db: Session) -> None:
    runner = HelperRunner(isolated_db, "humble_solutions")

    scored, ai_mode = runner.run(
        "lead_checker_threads",
        {
            "platform": "reddit",
            "title": "Need white-label agency dev partner",
            "body": "Overflow Next.js and Shopify AMC client work in UK.",
        },
    )
    assert scored["score"] >= 7
    assert scored["score"] <= 10
    assert scored["matched_service"] in ("tech_outsourcing", "tech_amc")
    assert ai_mode == "practice"

    drafted, draft_mode = runner.run(
        "reply_writer",
        {
            "platform": "reddit",
            "title": "Need white-label agency dev partner",
            "body": "Overflow Next.js and Shopify AMC client work in UK.",
            "matched_service": scored["matched_service"],
            "case_study_id": "cs_agency_whitelabel",
        },
    )
    assert len(drafted["reply_text"]) > 40
    assert "\u2014" not in drafted["reply_text"]
    assert "--" not in drafted["reply_text"]
    assert draft_mode == "practice"

    calls = isolated_db.scalars(select(AICallRecord)).all()
    assert len(calls) == 2
    assert {c.helper_name for c in calls} == {"lead_checker_threads", "reply_writer"}
    assert all(c.schema_valid for c in calls)


def test_helper_runner_filters_novel_non_buyer_noise_low(isolated_db: Session) -> None:
    runner = HelperRunner(isolated_db, "humble_solutions")
    # Completely unseen StackOverflow / homework / launch strings (not in examples.jsonl)
    for bad_title, bad_body in [
        ("How to parse nested JSON array in Python for loop?", "Getting TypeError when indexing."),
        ("Show HN: My weekend CLI stopwatch built in Go", "Open source repo, MIT licensed, feedback welcome!"),
        ("CS204 homework assignment due midnight", "Professor wants binary tree traversal in C++."),
    ]:
        scored, _ = runner.run(
            "lead_checker_threads",
            {"platform": "reddit", "title": bad_title, "body": bad_body},
        )
        assert scored["score"] <= 3, f"Expected <=3 for {bad_title}, got {scored}"
