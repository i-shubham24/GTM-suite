"""Trap pre-filter (plain code, before AI) and practice scoring done checks."""

from __future__ import annotations

import pytest
from cq_helpers import CID
from sqlalchemy.orm import Session

from pillars.communities.communities.scoring import prefilter, score_thread


@pytest.mark.parametrize(
    ("title", "body", "category"),
    [
        ("Show HN: I built a tiny Rust CLI over the weekend", "MIT licensed, feedback welcome", "self_promo"),
        ("useEffect infinite loop when fetching data", "My component re-renders forever, what am I doing wrong?", "coding_help"),
        ("Can someone do my homework on building a website?", "Professor wants it by Monday. Will pay.", "homework"),
        ("[For Hire] Full stack developer available", "Hire me, portfolio in profile", "job_seeker"),
        ("Shopify announces new checkout features", "The company announced today", "news"),
        ("When the client asks for a redesign by tomorrow (meme)", "lmao", "meme"),
        ("We offer white label development at affordable rates", "DM for pricing", "vendor_pitch"),
    ],
)
def test_prefilter_catches_traps(title: str, body: str, category: str) -> None:
    res = prefilter(title, body)
    assert res.is_trap and res.category == category


def test_news_domain_is_a_trap() -> None:
    assert prefilter("Shopify checkout update", "details", platform="news").is_trap


def test_hiring_cue_rescues_soft_traps_but_not_job_seekers() -> None:
    assert not prefilter("Our site throws an error at checkout, need a developer to fix it", "budget ready").is_trap
    assert prefilter("Looking for work, hire me", "need a developer job").is_trap
    # An agency describing itself while asking to buy is a buyer (white-label partner search).
    assert not prefilter("Looking for a white label dev partner", "We are a 12 person marketing agency in Austin.").is_trap


@pytest.mark.parametrize(
    ("title", "body"),
    [
        ("Show HN: I built a tiny Rust CLI for parsing TOML files", "Open source side project, MIT licensed."),
        ("useEffect infinite loop", "Why does my component keep re-rendering?"),
        ("Help with my homework: build a landing page", "Due Friday for my web design class."),
    ],
)
def test_traps_score_at_most_3_without_ai(db: Session, title: str, body: str) -> None:
    res = score_thread(db, CID, title=title, body=body, platform="reddit", prefer_real=False)
    assert res.score <= 3
    assert res.ai_mode == "none"  # never reached the AI helper
    assert res.trap
    assert res.reasons and res.reasons[0].startswith("Rule check:")


def test_real_buyer_scores_8_plus_in_practice(db: Session) -> None:
    res = score_thread(db, CID, title="Need a dev to fix my Shopify checkout before Friday", body="", platform="reddit", prefer_real=False)
    assert res.score >= 8
    assert res.matched_service == "tech_amc"
    assert res.ai_mode == "practice"
    assert 0.0 <= res.confidence <= 1.0
    assert res.reasons


def test_labelled_fixture_threads_trap_rejection(db: Session) -> None:
    """All recorded practice threads land on the right side of the qualify line (score 7)."""
    import json

    from pillars.communities.communities.search import SEARCH_FIXTURE
    from pillars.communities.communities.urls import canonicalize

    rows = [json.loads(x) for x in SEARCH_FIXTURE.read_text(encoding="utf-8").splitlines() if x.strip()]
    wrong = []
    traps = [r for r in rows if r["expected_intent"] <= 3]
    for r in rows:
        c = canonicalize(r["url"])
        s = score_thread(db, CID, title=r["title"], body=r["snippet"], platform=c.platform, prefer_real=False)
        if (s.score >= 7) != (r["expected_intent"] >= 7):
            wrong.append((r["id"], s.score))
    assert not wrong, wrong
    assert len(traps) >= 8
