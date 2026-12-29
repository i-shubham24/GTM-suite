"""Tests for future pillar typed interfaces and CLI smoke execution."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from pillar1_listings import JobListing, ProposalDraft
from pillar2_content import ContentDraftSpec, TrendTopic, VideoRenderConfig
from pillar4_outbound import ColdCallBrief, EmailSequence, GeMTenderAlert, ProspectProfile


def test_future_pillar_contracts_validate() -> None:
    trend = TrendTopic(channel="youtube", topic="Why slow Shopify stores lose Meta ROAS", demand_score=9)
    draft = ContentDraftSpec(
        channel="linkedin",
        format_type="text_post",
        hooks=["Your Meta ads aren't broken—your mobile LCP is."],
        script_body="Three speed fixes we run before increasing ad budget.",
    )
    render_cfg = VideoRenderConfig(mode="local_ffmpeg", tts_provider="edge_tts")
    assert trend.demand_score == 9
    assert draft.entity_id == "humble_solutions"
    assert render_cfg.captions_enabled is True

    prospect = ProspectProfile(
        company_name="Acme Ops Ltd",
        region="UK",
        trigger_signals=["Hiring 3 operations coordinators"],
        icp_score=8,
    )
    seq = EmailSequence(prospect=prospect, subject_lines=["Quick question on ops handoffs"], steps=["Body 1"])
    brief = ColdCallBrief(prospect=prospect, opener="Hi team", diagnostic_questions=["How do you track SLAs?"])
    tender = GeMTenderAlert(
        tender_id="GEM/2026/B/1001",
        title="Annual Web Portal Maintenance AMC",
        department="Ministry of Electronics",
        deadline="2027-01-15",
        eligibility_summary="3 years IT AMC experience",
        fit_score=9,
    )
    assert seq.prospect.entity_id == "assignxperts"
    assert brief.opener == "Hi team"
    assert tender.fit_score == 9

    listing = JobListing(
        platform="upwork",
        external_id="uw_1",
        title="Need Next.js developer for SaaS site",
        description="Need a Next.js developer for ongoing SaaS conversion builds and monthly maintenance.",
    )
    proposal = ProposalDraft(job_external_id="uw_1", fit_score=9, matched_service="web_portfolio", cover_letter="Hi")
    assert listing.platform == "upwork"
    assert proposal.fit_score == 9


def test_cli_scan_and_digest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    db_file = tmp_path / "cli_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    import cli

    monkeypatch.setattr("sys.argv", ["cli.py", "scan-pillar3", "--fixtures-only"])
    assert cli.main() == 0
    out_scan = capsys.readouterr().out
    assert "5 drafts queued" in out_scan

    monkeypatch.setattr("sys.argv", ["cli.py", "digest", "--week", "2026-W52"])
    assert cli.main() == 0
    out_dig = capsys.readouterr().out
    assert "Generated digest #1" in out_dig

    eng.dispose()
    get_settings.cache_clear()
