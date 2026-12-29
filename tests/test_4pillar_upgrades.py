"""Tests for 4-pillar automation upgrades (RSS watcher, SRT renders, multi-client worker, domain/SMTP)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from core.db.models import ApprovalItem, QASetting
from dashboard.api.main import create_app
from pillar1_listings.feed_watcher import PlatformFeedWatcher
from workers.scheduler import GTMWorker


def test_four_pillar_upgrades_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "test_4p_upgrades.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    monkeypatch.setattr(db_conn, "engine", eng)
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    # 1. Pillar 1 feed watcher custom RSS + outcome tracking -> CRM Deal
    sample_rss = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Need Shopify Plus Speed Audit &amp; Monthly Tech AMC</title>
        <link>https://upwork.com/jobs/demo123</link>
        <description>Store in London needs Core Web Vitals rescue and monthly retainer.</description>
      </item>
    </channel></rss>"""

    monkeypatch.setattr(
        "pillar1_listings.feed_watcher.httpx.get",
        lambda *a, **kw: SimpleNamespace(
            text=sample_rss,
            json=lambda: {"jobs": [], "hits": []},
            raise_for_status=lambda: None,
        ),
    )

    app = create_app()
    try:
        with TestClient(app) as client:
            watch_res = client.post(
                "/api/pillar1/auto-watch",
                json={
                    "entity_id": "humble_solutions",
                    "query": "shopify amc",
                    "feed_url": "https://upwork.com/ab/feed/jobs/rss?q=shopify",
                    "limit": 1,
                },
            )
            assert watch_res.status_code == 200
            assert watch_res.json()["scored_count"] == 1, watch_res.json()

            # Second run must deduplicate cleanly
            watch_dup = client.post(
                "/api/pillar1/auto-watch",
                json={
                    "entity_id": "humble_solutions",
                    "query": "shopify amc",
                    "feed_url": "https://upwork.com/ab/feed/jobs/rss?q=shopify",
                    "limit": 2,
                },
            )
            assert watch_dup.status_code == 200
            assert watch_dup.json()["skipped_duplicates"] >= 1

            proposals = client.get("/api/pillar1/proposals", params={"entity_id": "humble_solutions"}).json()
            if proposals:
                p_id = proposals[0]["id"]
                won_res = client.patch(
                    f"/api/pillar1/proposals/{p_id}/outcome",
                    json={"outcome": "won", "deal_value": 4200, "mrr": 950, "notes": "Signed AMC"},
                )
                assert won_res.status_code == 200
                assert won_res.json()["crm_deal_id"] >= 1

            # 2. Pillar 2 real SRT caption generation & artifact download + Postiz publish endpoint
            render_res = client.post(
                "/api/pillar2/video/render-real",
                json={
                    "draft": {
                        "entity_id": "humble_solutions",
                        "channel": "youtube",
                        "format_type": "short_video",
                        "hooks": ["Stop burning ad spend on 5-second mobile checkouts."],
                        "script_body": "Audit mobile LCP first. Strip blocking scripts. Re-test checkout conversion.",
                        "fact_check_passed": True,
                    },
                    "config": {
                        "mode": "local_ffmpeg",
                        "tts_provider": "edge_tts",
                        "captions_enabled": True,
                        "avatar_provider": "none",
                    },
                    "title": "Checkout Speed Fix",
                },
            )
            assert render_res.status_code == 200
            srt_url = render_res.json()["srt_download_url"]
            dl = client.get(srt_url)
            assert dl.status_code == 200
            assert "00:00:00,000 -->" in dl.text

            sched = client.post(
                "/api/pillar2/schedule",
                json={
                    "entity_id": "humble_solutions",
                    "channel": "linkedin",
                    "format_type": "text_post",
                    "title": "Speed Checklist",
                    "scheduled_for": "2027-01-12T10:00",
                    "hook": "3 checks before ads",
                    "script_body": "Run mobile LCP audit first.",
                },
            )
            assert sched.status_code == 201
            pub = client.post(f"/api/pillar2/schedule/{sched.json()['id']}/publish")
            assert pub.status_code == 200
            assert pub.json()["status"] == "handed_off"
            assert pub.json()["dispatched_remote"] is False

            # 3. Pillar 4 domain discovery (email + stack extraction) & safe mailto handoff
            monkeypatch.setattr(
                "dashboard.api.routes.pillar4.InternalBrowserCrawler.fetch_public_page",
                lambda self, url, prefer_chromium=True: SimpleNamespace(
                    url="https://acme-retail.example",
                    title="Acme Retail | Shopify Store",
                    text="Welcome to Acme Retail. Reach our team at growth@acme-retail.example for wholesale ops.",
                    engine="httpx",
                    load_ms=42,
                    detected_stack=["Shopify"],
                    gated=False,
                    gate_reason="",
                ),
            )
            disc = client.post(
                "/api/pillar4/discover-domain",
                json={"url": "acme-retail.example", "entity_id": "assignxperts", "region": "UK"},
            )
            assert disc.status_code == 200
            assert "growth@acme-retail.example" in disc.json()["discovered_emails"]
            assert "Shopify" in disc.json()["detected_stack"]

            send_res = client.post(
                "/api/pillar4/sequences/send",
                json={
                    "recipient_email": "growth@acme-retail.example",
                    "subject": "Quick ops question for Acme Retail",
                    "body_text": "Noticed manual order handoffs on your store.",
                },
            )
            assert send_res.status_code == 200
            assert send_res.json()["channel"] == "mailto_handoff"
            assert "mailto:" in send_res.json()["mailto_url"]

            # 4. Pillar 3 multi-client worker loop
            db_conn.SessionLocal.configure(bind=eng)
            summary = GTMWorker(include_fixtures=True).run_once()
            assert "humble_solutions" in summary
            assert "assignxperts" in summary
    finally:
        eng.dispose()
        get_settings.cache_clear()
