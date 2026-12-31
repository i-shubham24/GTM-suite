"""Phase 0 Done-Check tests: truth labels, zero fake seeds, honest source tags & cap isolation."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from core.db.models import QASetting, SendRecord
from core.workflow.inbox_service import get_platform_safety_snapshot
from dashboard.api.main import create_app
from pillars.content.competitor_decoder import CompetitorDecoder
from pillars.communities.live_finder import InAppLiveFinder


def test_phase0_truth_chips_no_fakes_and_safety_cap_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase0_truth.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    monkeypatch.setattr(db_conn, "engine", eng)
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    try:
        with TestClient(app) as client:
            # 1. Manual draft gets origin=manual, ai_mode=none, send_mode=not_sent
            manual = client.post(
                "/api/approvals",
                json={
                    "pillar": "pillar2_content",
                    "entity_id": "humble_solutions",
                    "platform": "linkedin",
                    "channel_label": "LinkedIn Founder",
                    "title": "Manual Founder Post",
                    "draft_text": "Manual draft without AI.",
                },
            )
            assert manual.status_code == 201
            m_data = manual.json()
            assert m_data["origin"] == "manual"
            assert m_data["ai_mode"] == "none"
            assert m_data["send_mode"] == "not_sent"

            # 2. Sample fixture scan gets origin=sample, ai_mode=practice, send_mode=not_sent
            scan = client.post("/api/pillar3/scan", json={"entity_id": "humble_solutions", "fixtures_only": True})
            assert scan.status_code == 200
            queued = client.get("/api/approvals", params={"entity_id": "humble_solutions", "status": "pending"}).json()["items"]
            sample_items = [it for it in queued if it["origin"] == "sample"]
            assert len(sample_items) >= 1
            # Practice drafts are ai_mode=practice; Gate 3 human-only items carry no AI text (ai_mode=none)
            assert all(it["ai_mode"] == "practice" or ("human_only_gate" in it["safety_flags_json"] and it["ai_mode"] == "none") for it in sample_items)
            assert any(it["ai_mode"] == "practice" for it in sample_items)
            assert all(it["send_mode"] == "not_sent" for it in sample_items)

            # 3. Competitor decoder returns [] instead of fabricating 32k views when no samples given
            with db_conn.SessionLocal() as s:
                assert CompetitorDecoder(s, force_llm_mode="mock").scan_outliers(["@fake"]) == []

                # 4. Safety cap isolation between humble_solutions & assignxperts
                cfg_hs = s.get(QASetting, "humble_solutions")
                cfg_ax = s.get(QASetting, "assignxperts")
                assert cfg_hs is not None and cfg_ax is not None
                cfg_hs.daily_post_cap = 1
                cfg_ax.daily_post_cap = 9
                s.add(
                    SendRecord(
                        client_id="humble_solutions",
                        channel="discord",
                        pillar="communities",
                        send_mode="api",
                        sent_at=datetime.now(timezone.utc),
                    )
                )
                s.commit()
                snap_hs = get_platform_safety_snapshot(s, "discord", entity_id="humble_solutions")
                snap_ax = get_platform_safety_snapshot(s, "discord", entity_id="assignxperts")
                assert snap_hs["posted_today"] == 1
                assert snap_hs["daily_limit"] == 1
                assert snap_ax["posted_today"] == 0
                assert snap_ax["daily_limit"] == 9

                # 5. Live finder does not call dead Reddit RSS
                rd_res = InAppLiveFinder().search_and_triage(s, query="shopify", scope="reddit")
                assert any("disabled" in w.lower() for w in rd_res["warnings"])
    finally:
        eng.dispose()
        get_settings.cache_clear()
