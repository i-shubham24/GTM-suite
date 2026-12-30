"""Tests for ClaudeAgentOrchestrator and /api/agent routes."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from core.agent.orchestrator import ClaudeAgentOrchestrator
from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import init_db
from core.db.models import (
    ContentQuestion,
    ContentRenderJob,
    ContentScheduleItem,
    ContentTrend,
    InboxItemRecord,
    LLMRun,
    FindRecord,
    OutboundLead,
)
from dashboard.api.routes.agent import router as agent_router


def test_agent_run_command_qa_and_youtube_video_manifest(isolated_db: Session) -> None:
    orchestrator = ClaudeAgentOrchestrator(isolated_db, force_mode="mock")
    result = orchestrator.run_command(
        "Scan Reddit for high-intent threads, import questions, generate a YouTube Shorts script, build Whisper video render plan, and schedule it",
        current_domain="content",
        current_sub_option="camera",
        voice_input=True,
    )

    assert result.mode == "mock_agent"
    assert "\u2014" not in result.reply
    assert "--" not in result.reply
    tool_names = [step.tool for step in result.steps_executed]
    assert "run_qa_scan" in tool_names
    assert "import_qa_questions_to_content" in tool_names
    assert "run_content_researcher" in tool_names
    assert "generate_content_script_and_hooks" in tool_names
    assert "build_video_render_plan" in tool_names
    assert "schedule_content_slot" in tool_names
    assert all(step.status == "ok" for step in result.steps_executed)
    assert 4 <= len(result.swarm_events) <= 8
    assert result.navigation_hint is not None
    assert result.navigation_hint.domain == "content"

    assert len(isolated_db.scalars(select(FindRecord).where(FindRecord.pillar == "communities")).all()) >= 1
    assert len(isolated_db.scalars(select(ContentQuestion)).all()) >= 1
    assert len(isolated_db.scalars(select(ContentTrend)).all()) >= 1
    render_jobs = isolated_db.scalars(select(ContentRenderJob)).all()
    assert len(render_jobs) >= 1
    assert Path(render_jobs[0].manifest_path).exists()
    assert len(isolated_db.scalars(select(ContentScheduleItem)).all()) >= 1


def test_agent_autopilot_sprint_multi_pillar(isolated_db: Session) -> None:
    orchestrator = ClaudeAgentOrchestrator(isolated_db, force_mode="mock")
    result = orchestrator.run_autopilot_sprint()

    assert result.mode == "mock_agent"
    assert len(result.steps_executed) == 8
    assert all(step.status in ("ok", "skipped") for step in result.steps_executed)
    assert 4 <= len(result.swarm_events) <= 8
    assert result.navigation_hint is not None
    assert "\u2014" not in result.reply
    assert "--" not in result.reply

    # Autopilot must NOT invent hardcoded fake companies or fake GeM tenders
    assert len(isolated_db.scalars(select(OutboundLead)).all()) == 0
    assert len(isolated_db.scalars(select(InboxItemRecord)).all()) >= 3

    # Also test safe approval, daily strategy planner, and platform bid scoring commands
    approve_res = orchestrator.run_command("Approve top 2 pending items", voice_input=False)
    assert any(s.tool == "approve_top_pending_items" and s.status == "ok" for s in approve_res.steps_executed)
    copy_ready = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.decision.in_(("handed_off", "sent")))).all()
    assert len(copy_ready) >= 2

    strat_res = orchestrator.run_command("Give me the daily strategy plan", voice_input=False)
    assert any(s.tool == "generate_daily_strategy_and_digest" and s.status == "ok" for s in strat_res.steps_executed)

    bid_res = orchestrator.run_command("Score Upwork listing and draft bid", voice_input=False)
    assert any(s.tool == "score_freelance_job" and s.status == "ok" for s in bid_res.steps_executed)


def test_agent_live_claude_tool_loop_with_mocked_sdk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "live_agent.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()

    eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    init_db(target_engine=eng, seed_defaults=True)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    call_count = 0

    class FakeMessages:
        def create(self, **kwargs):
            nonlocal call_count
            tool_choice = kwargs.get("tool_choice") or {}
            if tool_choice.get("name") == "emit_outlierdecoderesult":
                return SimpleNamespace(
                    content=[
                        SimpleNamespace(
                            type="tool_use",
                            id="toolu_structured",
                            name="emit_outlierdecoderesult",
                            input={
                                "hook_pattern": "Contrarian metric hook in first 2 seconds",
                                "pacing_structure": "0-3s hook, 3-20s proof, 20-35s CTA",
                                "cta_formula": "Comment AUDIT for the checklist",
                                "adapted_angle_for_entity": "Show Humble Solutions 40% lead capture lift",
                            },
                        )
                    ],
                    usage=SimpleNamespace(input_tokens=180, output_tokens=60),
                )

            call_count += 1
            if call_count == 1:
                return SimpleNamespace(
                    content=[
                        SimpleNamespace(
                            type="tool_use",
                            id="toolu_01",
                            name="decode_competitor_outliers",
                            input={
                                "entity_id": "humble_solutions",
                                "handles": ["@agency_growth_lab"],
                                "samples": [
                                    {
                                        "profile_handle": "@agency_growth_lab",
                                        "platform": "youtube",
                                        "title": "Agency Growth Bottleneck",
                                        "video_url": "https://youtube.com/watch?v=real",
                                        "views_24h": 24000,
                                        "channel_median_24h": 6000,
                                    }
                                ],
                            },
                        )
                    ],
                    usage=SimpleNamespace(input_tokens=420, output_tokens=85),
                )
            return SimpleNamespace(
                content=[
                    SimpleNamespace(
                        type="text",
                        text="Decoded competitor viral outliers and logged hook structures.",
                    )
                ],
                usage=SimpleNamespace(input_tokens=510, output_tokens=45),
            )

    class FakeAnthropic:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.messages = FakeMessages()

    fake_anthropic_mod = SimpleNamespace(Anthropic=FakeAnthropic)
    monkeypatch.setitem(sys.modules, "anthropic", fake_anthropic_mod)

    try:
        with factory() as session:
            orch = ClaudeAgentOrchestrator(session)
            res = orch.run_command("Spy on competitor @agency_growth_lab outliers")
            assert res.mode == "claude_live"
            assert any(s.tool == "decode_competitor_outliers" and s.status == "ok" for s in res.steps_executed)
            assert 1 <= len(res.swarm_events) <= 8
            assert res.swarm_events[0].domain == "content"

            llm_runs = session.scalars(select(LLMRun).where(LLMRun.pillar == "command_copilot")).all()
            assert len(llm_runs) == 2
            assert all(r.provider == "claude" and r.status == "ok" for r in llm_runs)
    finally:
        eng.dispose()
        get_settings.cache_clear()


def test_agent_http_routes_command_autopilot_transcribe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "api_agent.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    init_db(target_engine=eng, seed_defaults=True)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_get_db():
        with factory() as session:
            yield session

    test_app = FastAPI()
    test_app.include_router(agent_router)
    test_app.dependency_overrides[db_conn.get_db] = override_get_db

    # Simulate faster_whisper not installed cleanly returning HTTP 200
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    try:
        client = TestClient(test_app)

        cmd_resp = client.post(
            "/api/agent/command",
            json={
                "message": "Enrich AssignXperts outbound prospects and check GeM tenders",
                "current_domain": "outbound",
                "current_sub_option": "scraping",
                "voice_input": False,
            },
        )
        assert cmd_resp.status_code == 200, cmd_resp.text
        cmd_data = cmd_resp.json()
        assert cmd_data["mode"] == "mock_agent"
        assert any(s["tool"] == "enrich_outbound_and_gem" and s["status"] == "skipped" for s in cmd_data["steps_executed"])
        assert len(cmd_data["swarm_events"]) >= 4
        assert cmd_data["navigation_hint"]["domain"] in ("outbound", "gem_portal")

        auto_resp = client.post("/api/agent/autopilot")
        assert auto_resp.status_code == 200, auto_resp.text
        auto_data = auto_resp.json()
        assert len(auto_data["steps_executed"]) == 8
        assert len(auto_data["swarm_events"]) >= 4

        transcribe_resp = client.post(
            "/api/agent/transcribe",
            files={"file": ("voice.webm", io.BytesIO(b"RIFF0000WAVE"), "audio/webm")},
        )
        assert transcribe_resp.status_code == 200, transcribe_resp.text
        t_data = transcribe_resp.json()
        assert t_data["available"] is False
        assert t_data["engine"] == "browser_speech_recommended"
        assert t_data["text"] == ""
    finally:
        eng.dispose()
        get_settings.cache_clear()
