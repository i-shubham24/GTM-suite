"""End-to-end tests for Pillar 2 Content Engine, Pillar 4 AssignXperts Outbound/GeM, and Pillar 1."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from core.db.models import ContentQuestion, ContentTrend, InboxItemRecord, OutboundLead
from dashboard.api.main import create_app
from pillars.jobs import JobListing, ListingScorer
from pillars.content import (
    CompetitorDecoder,
    CompetitorVideoSample,
    ContentResearcher,
    ScriptStudio,
    VideoProducer,
    VideoRenderConfig,
)
from pillars.communities.pipeline import Pillar3Pipeline
from pillars.outbound import GeMMonitor, OutboundEnricher, OutboundSequenceStudio


def test_pillar2_content_pipeline_with_pillar3_questions(isolated_db: Session) -> None:
    # Seed Pillar 3 qualified questions first
    Pillar3Pipeline(force_llm_mode="mock").run_scan(isolated_db, fixtures_only=True)

    researcher = ContentResearcher(isolated_db, force_llm_mode="mock")
    topics = researcher.discover_trends(entity_id="humble_solutions", target_channel="youtube")
    assert len(topics) >= 2
    assert len(isolated_db.scalars(select(ContentQuestion)).all()) >= 5
    assert len(isolated_db.scalars(select(ContentTrend)).all()) >= 2

    decoder = CompetitorDecoder(isolated_db, force_llm_mode="mock")
    outliers = decoder.scan_outliers(
        handles=["@saas_builder"],
        samples=[
            CompetitorVideoSample(
                profile_handle="@saas_builder",
                title="Why Slow Stores Lose Paid ROAS",
                video_url="https://youtube.com/watch?v=123",
                views_24h=30000,
                channel_median_24h=7000,
            ),
            CompetitorVideoSample(
                profile_handle="@saas_builder",
                title="Normal vlog",
                video_url="https://youtube.com/watch?v=456",
                views_24h=8000,
                channel_median_24h=7000,
            ),
        ],
    )
    assert len(outliers) == 1
    assert outliers[0].outlier_multiplier >= 2.5

    studio = ScriptStudio(isolated_db, force_llm_mode="mock")
    spec = studio.generate_script("humble_solutions", topics[0], queue_for_approval=True)
    assert len(spec.hooks) >= 3

    p2_queued = isolated_db.scalars(
        select(InboxItemRecord).where(InboxItemRecord.pillar == "content")
    ).all()
    assert len(p2_queued) == 1

    manifest_path = VideoProducer().render(spec, VideoRenderConfig(mode="local_ffmpeg"))
    assert Path(manifest_path).exists()


def test_pillar4_assignxperts_gem_and_pillar1_listings(isolated_db: Session) -> None:
    enricher = OutboundEnricher(isolated_db, force_llm_mode="mock")
    qualified = enricher.enrich_and_score(
        [
            {
                "company_name": "NorthOps Logistics",
                "website": "https://northops.example",
                "contact_name": "Priya",
                "contact_role": "VP Operations",
                "contact_email": "priya@northops.example",
                "region": "UK",
                "notes": "Hiring 4 operations coordinators",
            },
            {
                "company_name": "Student Club",
                "notes": "unrelated student project",
            },
        ],
        entity_id="assignxperts",
    )
    assert len(qualified) == 1
    assert len(isolated_db.scalars(select(OutboundLead)).all()) == 2

    studio = OutboundSequenceStudio(isolated_db, force_llm_mode="mock")
    seq = studio.build_sequence(qualified[0], queue_for_approval=True)
    brief = studio.build_call_brief(qualified[0])
    assert len(seq.steps) >= 2
    assert "AssignXperts" in brief.opener

    alerts = GeMMonitor(isolated_db, force_llm_mode="mock").evaluate_tenders(
        [{"tender_id": "GEM/2026/B/777", "title": "Annual Portal AMC", "department": "NIC", "deadline": "2027-02-01"}]
    )
    assert len(alerts) == 1

    proposal = ListingScorer(isolated_db, force_llm_mode="mock").score_and_draft(
        JobListing(
            platform="upwork",
            external_id="uw_901",
            title="Need Next.js + Shopify speed & conversion rebuild",
            description="Looking for a reliable agency partner for website rebuild and monthly AMC.",
            budget_label="$4,500",
            client_region="US",
        )
    )
    assert proposal.fit_score >= 7

    p4_items = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.pillar == "outbound")).all()
    tenders_items = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.pillar == "tenders")).all()
    p1_items = isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.pillar == "jobs")).all()
    assert len(p4_items) == 1  # Outbound sequence
    assert len(tenders_items) == 1  # GeM bid checklist
    assert len(p1_items) == 1


def test_pillar2_pillar4_pillar1_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "all_pillars_api.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    with TestClient(app) as client:
        r2 = client.post("/api/pillar2/research/run", json={"target_channel": "linkedin"})
        assert r2.status_code == 200
        assert r2.json()["discovered"] >= 1

        topic = r2.json()["topics"][0]
        s2 = client.post("/api/pillar2/scripts/generate", json={"topic": topic})
        assert s2.status_code == 200

        e4 = client.post(
            "/api/pillar4/enrich",
            json={"prospects": [{"company_name": "Acme Scale", "region": "US", "notes": "Ops scaling"}]},
        )
        assert e4.status_code == 200
        assert e4.json()["qualified_count"] == 1

        p1 = client.post(
            "/api/pillar1/score-and-draft",
            json={
                "platform": "upwork",
                "external_id": "uw_api_1",
                "title": "WordPress AMC Retainer",
                "description": "Need ongoing site maintenance and Core Web Vitals optimization.",
            },
        )
        assert p1.status_code == 200
        assert p1.json()["fit_score"] >= 7
        assert len(client.get("/api/pillar1/proposals").json()) >= 1

        # CSV batch enrich -> disposition -> CRM deal promotion + GeM tenders list
        csv_res = client.post(
            "/api/pillar4/enrich-csv",
            json={
                "csv_text": "company_name,website,contact_email,region,notes\nCloudDock,https://clouddock.example,ops@clouddock.example,US,Hiring ops staff",
            },
        )
        assert csv_res.status_code == 200
        assert csv_res.json()["imported_rows"] == 1

        leads = client.get("/api/pillar4/leads").json()
        assert len(leads) >= 1
        patched_lead = client.patch(
            f"/api/pillar4/leads/{leads[0]['id']}",
            json={"status": "booked", "promote_to_crm": True},
        )
        assert patched_lead.status_code == 200
        assert patched_lead.json()["crm_deal_id"] is not None

        gem = client.post(
            "/api/pillar4/gem/evaluate",
            json={
                "tenders": [
                    {
                        "tender_id": "GEM/2027/B/1001",
                        "title": "IT Portal Development & 3 Year AMC",
                        "department": "State IT Mission",
                        "deadline": "2027-03-01",
                    }
                ]
            },
        )
        assert gem.status_code == 200
        assert len(client.get("/api/pillar4/gem/tenders").json()) >= 1

    eng.dispose()
    get_settings.cache_clear()


def test_pillar2_workbench_persistence_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "p2_workbench.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    with TestClient(app) as client:
        # 1. Seed Pillar 3 scan -> import questions -> verify questions
        assert client.post("/api/pillar3/scan", json={"fixtures_only": True}).status_code == 200
        imp = client.post("/api/pillar2/questions/import")
        assert imp.status_code == 200
        assert len(client.get("/api/pillar2/questions").json()) >= 1

        # 2. Competitor CRUD + Outlier decode persistence
        comp = client.post(
            "/api/pillar2/competitors",
            json={
                "platform": "tiktok",
                "profile_handle": "@cro_teardown",
                "profile_url": "https://example.com/@cro_teardown",
                "median_views_24h": 2000,
                "notes": "Short CRO audits",
            },
        )
        assert comp.status_code == 201
        comp_id = comp.json()["id"]
        assert any(c["id"] == comp_id for c in client.get("/api/pillar2/competitors").json())

        dec = client.post(
            "/api/pillar2/competitors/decode",
            json={
                "handles": ["@cro_teardown"],
                "samples": [
                    {
                        "profile_handle": "@cro_teardown",
                        "platform": "tiktok",
                        "title": "Why Slow Stores Lose Paid ROAS",
                        "video_url": "https://example.com/@cro_teardown/v1",
                        "views_24h": 18000,
                        "channel_median_24h": 2000,
                    }
                ],
            },
        )
        assert dec.status_code == 200
        assert len(dec.json()) >= 1
        assert len(client.get("/api/pillar2/outliers").json()) >= 1

        # 3. Style sample + Non-Camera script generation + Camera render plan persistence
        samp = client.post(
            "/api/pillar2/style-samples",
            json={
                "channel": "linkedin",
                "title": "Short founder audit style",
                "sample_text": "Most teams treat site speed as vanity metrics. Fix LCP first.",
            },
        )
        assert samp.status_code == 201
        samp_id = samp.json()["id"]
        assert any(s["id"] == samp_id for s in client.get("/api/pillar2/style-samples").json())

        gen = client.post(
            "/api/pillar2/scripts/generate",
            json={
                "entity_id": "humble_solutions",
                "topic": {
                    "channel": "linkedin",
                    "topic": "Why agencies lose margin on post-launch bugfixes",
                    "keyword_cluster": ["amc", "nextjs"],
                    "demand_score": 9,
                },
                "format_override": "carousel",
                "style_notes": "Punchy founder breakdown",
                "queue_for_approval": True,
            },
        )
        assert gen.status_code == 200
        draft = gen.json()
        assert draft["format_type"] == "carousel"
        assert len(draft["hooks"]) >= 3

        plan_res = client.post(
            "/api/pillar2/video/plan",
            json={
                "draft": draft,
                "config": {
                    "mode": "local_ffmpeg",
                    "tts_provider": "edge_tts",
                    "captions_enabled": True,
                    "avatar_provider": "none",
                },
                "title": "Margin Fix Carousel Video Cut",
            },
        )
        assert plan_res.status_code == 200
        assert plan_res.json()["job_id"] >= 1
        assert len(client.get("/api/pillar2/video/jobs").json()) >= 1

        # 4. Schedule CRUD + 48h/7d metrics update + delete
        sched = client.post(
            "/api/pillar2/schedule",
            json={
                "channel": "linkedin",
                "format_type": "carousel",
                "title": "Agency Margin Audit",
                "scheduled_for": "2027-01-10 15:00 UTC",
                "hook": draft["hooks"][0],
                "script_body": draft["script_body"],
            },
        )
        assert sched.status_code == 201
        sched_id = sched.json()["id"]

        patched = client.patch(
            f"/api/pillar2/schedule/{sched_id}",
            json={"status": "published", "views_48h": 4200, "clicks_48h": 118, "leads_7d": 4},
        )
        assert patched.status_code == 200
        assert patched.json()["status"] == "published"
        assert patched.json()["leads_7d"] == 4

        assert client.delete(f"/api/pillar2/schedule/{sched_id}").status_code == 200
        assert client.delete(f"/api/pillar2/style-samples/{samp_id}").status_code == 200
        assert client.delete(f"/api/pillar2/competitors/{comp_id}").status_code == 200

    eng.dispose()
    get_settings.cache_clear()
