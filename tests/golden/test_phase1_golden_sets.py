"""Golden-set and Practice AI honesty tests across Jobs, Threads, Companies, Tenders, and Replies."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from core.ai.practice import load_examples, score_text_honestly
from core.ai.runner import HELPERS_DIR, HelperRunner


def test_golden_sets_meet_85_percent_accuracy_and_catch_traps(isolated_db: Session) -> None:
    runner = HelperRunner(isolated_db, "humble_solutions")
    for helper_name in ("lead_checker_jobs", "lead_checker_threads", "lead_checker_companies", "tender_reader"):
        examples = load_examples(HELPERS_DIR / helper_name / "examples.jsonl")
        assert len(examples) >= 20
        hits = 0
        for row in examples:
            out, _ = runner.run(helper_name, row["input"])
            expected_score = int(row["expected_output"]["score"])
            if abs(int(out["score"]) - expected_score) <= 1:
                hits += 1
        accuracy = hits / len(examples)
        assert accuracy >= 0.85, f"{helper_name} golden accuracy {accuracy:.2%} < 85%"


def test_unseen_inputs_produce_score_spread_and_trap_rejection(isolated_db: Session) -> None:
    # Traps must score <= 3 even when never seen verbatim
    trap1 = score_text_honestly("Payments Operations Specialist (W2 Payroll Role)", "Reconcile ACH batches")
    trap2 = score_text_honestly("Show HN: My weekend Zig parser side project", "Open source fun repo")
    trap3 = score_text_honestly("CS101 Homework lab assignment React loop help", "Due tonight for class")
    assert trap1["score"] <= 3
    assert trap2["score"] <= 3
    assert trap3["score"] <= 3

    # Strong buyer pains must score >= 8
    fit1 = score_text_honestly(
        "Need Shopify developer to fix mobile checkout speed in US",
        "LCP is 4.8s and we want monthly AMC support",
    )
    fit2 = score_text_honestly(
        "Looking for white-label Next.js dev agency partner in UK",
        "Client overflow builds need dedicated partner",
    )
    assert fit1["score"] >= 8
    assert fit2["score"] >= 8

    # WordPress hacked question gets WordPress-security answer, zero em dashes, zero links
    runner = HelperRunner(isolated_db, "humble_solutions")
    reply_out, _ = runner.run(
        "reply_writer",
        {
            "title": "Urgent: WordPress malware redirect after plugin update",
            "body": "Two client sites got hacked in London this morning.",
        },
    )
    text_lower = reply_out["reply_text"].lower()
    assert "wordpress" in text_lower or "wp" in text_lower
    assert "malware" in text_lower or "checksum" in text_lower
    assert reply_out["includes_link"] is False
    assert "\u2014" not in reply_out["reply_text"]
    assert "--" not in reply_out["reply_text"]
