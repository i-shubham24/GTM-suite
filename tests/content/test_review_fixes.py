"""Regression tests for the Pillar 2 review fixes: per-client wording, visible fallbacks, live evidence."""

from __future__ import annotations

import json
from typing import Any

import pytest
from ct_helpers import CID, OTHER
from sqlalchemy.orm import Session

from core.ai import runner as runner_mod
from core.connectors.base import ConnectorHealth
from core.db.models import ContentTrend
from pillars.content.studio import competitors as comp
from pillars.content.studio import planner as pln
from pillars.content.studio import scripts as scr
from pillars.content.studio import topics as top


def test_plan_slots_use_only_chosen_platforms_for_seven_days() -> None:
    slots = pln.plan_slots(["linkedin", "x"])
    assert [s["day"] for s in slots] == list(pln.DAYS)
    assert {s["platform"] for s in slots} == {"linkedin", "x"}
    # A repeated platform rotates formats instead of repeating the same one every time.
    assert len({s["format"] for s in slots if s["platform"] == "linkedin"}) == 2
    assert {s["platform"] for s in pln.plan_slots([])} == set(pln.ALL_PLATFORMS)


@pytest.mark.parametrize(("cid", "foreign"), [(CID, ("assignx", "dolancer")), (OTHER, ("humble",))])
def test_weekly_plan_never_uses_another_clients_brands(db: Session, cid: str, foreign: tuple[str, ...]) -> None:
    plan = pln.generate_weekly_plan(db, cid, focus="", platforms=["instagram", "facebook"])
    assert len(plan["items"]) == 7
    assert {it["platform"] for it in plan["items"]} == {"instagram", "facebook"}
    text = json.dumps(plan).lower()
    for word in foreign:
        assert word not in text, f"{cid} plan mentions {word}"


def test_trending_topics_fallback_comes_from_this_clients_profile(db: Session) -> None:
    res = top.discover_trending_topics(db, CID, niche="", limit=4)
    assert res["mode"] == "practice"
    assert res["warnings"] and "not connected" in res["warnings"][0]
    text = json.dumps(res["added"]).lower()
    for word in ("managed sprints", "supervisor-led", "assignx", "dolancer"):
        assert word not in text


def test_suggest_non_youtube_without_search_returns_nothing_not_youtube(db: Session) -> None:
    res = comp.suggest_competitors(db, CID, platform="linkedin", topic="shopify")
    assert res["mode"] == "practice"
    assert res["suggestions"] == []
    assert "LinkedIn" in res["warnings"][0]


def test_runner_warns_when_ai_is_not_live_for_this_client(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    live_settings = runner_mod.get_settings().model_copy(update={"llm_mode": "auto"})
    monkeypatch.setattr(runner_mod, "get_settings", lambda: live_settings)
    monkeypatch.setattr(
        runner_mod,
        "check_connection_health",
        lambda db, client_id, service: ConnectorHealth(service=service, display_name=service, category="ai", mode="practice", healthy=True),
    )
    monkeypatch.setattr(runner_mod.HelperRunner, "_daily_cost_guard", lambda self: (True, ""))
    _out, ai_mode, warnings = runner_mod.HelperRunner(db, CID).run_with_meta(
        "post_writer", {"title": "t", "kind": "linkedin_post"}, prefer_real=True
    )
    assert ai_mode == "practice"
    assert any("not live for this client" in w for w in warnings)


def test_script_writer_receives_live_web_evidence(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    row = ContentTrend(
        entity_id=CID,
        channel="youtube",
        topic="Why checkout speed drops after launch",
        outlier_score=8.0,
        source_url="https://example.org/a",
        metadata_json={
            "status": "picked",
            "week": top.week_label(),
            "evidence": [
                {"kind": "keyword_demand", "text": "Teams report checkout slowdowns after adding apps.", "origin": "live"},
                {"kind": "keyword_demand", "text": "Search demand estimate 6/10", "origin": "sample"},
            ],
        },
    )
    db.add(row)
    db.flush()

    seen: dict[str, Any] = {}
    real_run = runner_mod.HelperRunner.run_with_meta

    def _spy(self: Any, helper_name: str, payload: dict[str, Any], **kw: Any) -> Any:
        if helper_name == "script_writer":
            seen.update(payload)
        return real_run(self, helper_name, payload, **kw)

    monkeypatch.setattr(runner_mod.HelperRunner, "run_with_meta", _spy)
    scr.write_script(db, CID, row.id, channel="youtube", format_type="short_video")
    assert seen["evidence"] == ["Teams report checkout slowdowns after adding apps."]
