"""SQLAlchemy engine, WAL-mode SQLite configuration, and bootstrap seeding."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings, load_pillar3_config
from core.db.models import (
    Base,
    ClientHandle,
    ContentCompetitor,
    ContentStyleSample,
    EntityRecord,
    QACommunityDirectory,
    QASetting,
    QASource,
    QAWatchlist,
)
from core.knowledge_base import KnowledgeBase


def _ensure_sqlite_parent(database_url: str) -> None:
    if not database_url.startswith("sqlite:///"):
        return
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path == ":memory:":
        return
    Path(raw_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def build_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine (with WAL mode for SQLite)."""
    url = database_url or get_settings().database_url
    _ensure_sqlite_parent(url)
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    eng = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite") and ":memory:" not in url:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()
    elif url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_fk(dbapi_conn: Any, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    return eng


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_truth_columns(eng: Engine) -> None:
    """Idempotently add truth-label columns to existing SQLite/Postgres databases."""
    insp = inspect(eng)
    is_pg = eng.dialect.name == "postgresql"
    json_default = "JSON DEFAULT '[]'::json" if is_pg else "JSON DEFAULT '[]'"
    migrations: list[tuple[str, str, str]] = [
        ("entities", "regions_json", json_default),
        ("entities", "services_json", json_default),
        ("entities", "icps_json", json_default),
        ("entities", "active_pillars_json", json_default),
        ("entities", "do_not_offer_json", json_default),
        ("entities", "reply_rules_json", "JSON DEFAULT '{}'::json" if is_pg else "JSON DEFAULT '{}'"),
        ("entities", "offer_profile_json", "JSON DEFAULT '{}'::json" if is_pg else "JSON DEFAULT '{}'"),
        ("entities", "brand_voice", "TEXT DEFAULT ''"),
        ("entities", "monthly_ai_budget_usd", "FLOAT DEFAULT 65.0"),
        ("client_handles", "owner", "VARCHAR(64) DEFAULT 'founder'"),
        ("crm_deals", "account_owner", "VARCHAR(64) DEFAULT 'founder'"),
        ("opportunities", "tier", "INTEGER DEFAULT 2"),
        ("opportunities", "tier_signals_json", json_default),
        ("opportunities", "assigned_owner", "VARCHAR(64) DEFAULT 'operator'"),
        ("inbox_items", "source_ref", "VARCHAR(128) DEFAULT ''"),
        ("inbox_items", "platform", "VARCHAR(32) DEFAULT 'reddit'"),
        ("inbox_items", "channel_label", "VARCHAR(160) DEFAULT ''"),
        ("inbox_items", "source_url", "VARCHAR(1024) DEFAULT ''"),
        ("inbox_items", "title", "VARCHAR(512) DEFAULT ''"),
        ("inbox_items", "context_preview", "TEXT DEFAULT ''"),
        ("inbox_items", "draft_text", "TEXT DEFAULT ''"),
        ("inbox_items", "edited_text", "TEXT DEFAULT ''"),
        ("inbox_items", "matched_case_study_id", "VARCHAR(64) DEFAULT ''"),
        ("inbox_items", "intent_score", "INTEGER DEFAULT 7"),
        ("inbox_items", "safety_flags_json", json_default),
        ("inbox_items", "origin", "VARCHAR(24) DEFAULT 'sample'"),
        ("inbox_items", "ai_mode", "VARCHAR(24) DEFAULT 'practice'"),
        ("inbox_items", "send_mode", "VARCHAR(24) DEFAULT 'not_sent'"),
        ("inbox_items", "reviewed_by", "VARCHAR(64) DEFAULT ''"),
        ("inbox_items", "published_at", "TIMESTAMP" if is_pg else "DATETIME"),
        ("inbox_items", "publish_result_json", "JSON DEFAULT '{}'::json" if is_pg else "JSON DEFAULT '{}'"),
        ("inbox_items", "updated_at", "TIMESTAMP" if is_pg else "DATETIME"),
        ("approval_queue", "origin", "VARCHAR(24) DEFAULT 'manual'"),
        ("approval_queue", "ai_mode", "VARCHAR(24) DEFAULT 'practice'"),
        ("approval_queue", "send_mode", "VARCHAR(24) DEFAULT 'not_sent'"),
        ("qa_opportunities", "origin", "VARCHAR(24) DEFAULT 'live'"),
        ("outbound_leads", "origin", "VARCHAR(24) DEFAULT 'manual'"),
        ("crm_deals", "origin", "VARCHAR(24) DEFAULT 'live'"),
    ]
    with eng.begin() as conn:
        for table, col, ddl in migrations:
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            if col not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


def init_db(target_engine: Engine | None = None, seed_defaults: bool = True) -> None:
    """Create database tables and idempotently sync entity/source config defaults."""
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _ensure_truth_columns(eng)
    if not seed_defaults:
        return

    session_factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with session_factory() as db:
        kb = KnowledgeBase()
        for profile in kb.list_entities():
            existing = db.get(EntityRecord, profile.id)
            config_hash = kb.compute_hash(profile.id)
            if existing is None:
                db.add(
                    EntityRecord(
                        id=profile.id,
                        name=profile.name,
                        config_hash=config_hash,
                        active_pillars_json=list(profile.active_pillars),
                        regions_json=list(profile.target_regions),
                        services_json=[s.name for s in profile.service_lines],
                        icps_json=[i.name for i in profile.icps],
                        brand_voice=profile.brand_voice.persona,
                    )
                )
            elif existing.config_hash != config_hash or existing.name != profile.name or not existing.active_pillars_json:
                existing.name = profile.name
                existing.config_hash = config_hash
                existing.active_pillars_json = list(profile.active_pillars)
                existing.regions_json = list(profile.target_regions)
                existing.services_json = [s.name for s in profile.service_lines]
                existing.icps_json = [i.name for i in profile.icps]
                existing.brand_voice = profile.brand_voice.persona
        db.flush()

        # Seed Pillar 3 sources only if table is empty so user edits/deletions persist.
        has_sources = db.execute(select(QASource.id).limit(1)).first() is not None
        if not has_sources:
            p3_cfg = load_pillar3_config()
            for src in p3_cfg.get("default_sources", []):
                db.add(
                    QASource(
                        entity_id=src.get("entity_id", "humble_solutions"),
                        platform=src["platform"],
                        source_key=src["source_key"],
                        display_name=src.get("display_name", src["source_key"]),
                        ingestion_mode=src.get("ingestion_mode", "fixture"),
                        publish_mode=src.get("publish_mode", "copy_only"),
                        enabled=bool(src.get("enabled", True)),
                        config_json=src.get("config", {}),
                    )
                )

        # Seed Pillar 3 / client tool settings for every entity if missing
        settings = get_settings()
        for profile in kb.list_entities():
            if db.get(QASetting, profile.id) is None:
                db.add(
                    QASetting(
                        entity_id=profile.id,
                        min_intent_score=settings.pillar3_min_intent_score,
                        daily_post_cap=settings.pillar3_daily_auto_post_limit,
                        cooldown_minutes=settings.pillar3_cooldown_minutes,
                        worker_enabled=True,
                        require_target_region=False,
                    )
                )

        if db.execute(select(QAWatchlist.id).limit(1)).first() is None:
            starter_watchlists = [
                ("tech_outsourcing", "white label dev", "all", False),
                ("tech_outsourcing", "overflow developer", "all", False),
                ("tech_amc", "site keeps crashing", "all", False),
                ("tech_amc", "core web vitals", "all", False),
                ("marketing_retainer", "need seo agency", "all", False),
                ("web_portfolio", "redesign website", "all", False),
                ("negative_exclude", "hiring intern", "all", True),
                ("negative_exclude", "free volunteer", "all", True),
            ]
            for svc, kw, scope, is_neg in starter_watchlists:
                db.add(
                    QAWatchlist(
                        entity_id="humble_solutions",
                        service_line=svc,
                        keyword=kw,
                        platform_scope=scope,
                        is_negative=is_neg,
                    )
                )

        if db.execute(select(QACommunityDirectory.id).limit(1)).first() is None:
            starter_dirs = [
                ("linkedin", "LinkedIn Founder Website & AMC Posts", "https://www.linkedin.com/search/results/content/?keywords=need%20web%20developer%20OR%20white%20label%20agency", "4h", "Check US/UK/AU/CA agency founders posting overflow needs"),
                ("quora", "Quora Website Redesign & SEO Help", "https://www.quora.com/search?q=website%20maintenance%20retainer", "daily", "Provide diagnostic 90/10 answers ready for copy-post"),
                ("facebook", "FB SaaS & Shopify Founders Groups", "https://www.facebook.com/search/posts/?q=need%20shopify%20developer", "daily", "Paste high-intent help requests into Safe Capture"),
            ]
            for plat, name, url, cadence, notes in starter_dirs:
                db.add(
                    QACommunityDirectory(
                        entity_id="humble_solutions",
                        platform=plat,
                        name=name,
                        url=url,
                        check_cadence=cadence,
                        notes=notes,
                    )
                )

        if db.execute(select(ContentCompetitor.id).limit(1)).first() is None:
            starter_competitors = [
                ("youtube", "@agency_growth_lab", "https://www.youtube.com/@agency_growth_lab", 8000, "B2B agency delivery & white-label teardown videos"),
                ("instagram", "@shopify_cro_insider", "https://www.instagram.com/shopify_cro_insider/", 4500, "Short-form checkout speed & conversion breakdowns"),
                ("linkedin", "SaaS Agency Ops Benchmark", "https://www.linkedin.com/", 3000, "Non-camera carousel & founder case study posts"),
            ]
            for plat, handle, url, med, notes in starter_competitors:
                db.add(
                    ContentCompetitor(
                        entity_id="humble_solutions",
                        platform=plat,
                        profile_handle=handle,
                        profile_url=url,
                        median_views_24h=med,
                        notes=notes,
                    )
                )

        if db.execute(select(ContentStyleSample.id).limit(1)).first() is None:
            db.add(
                ContentStyleSample(
                    entity_id="humble_solutions",
                    channel="linkedin",
                    title="Founder Diagnostic Authority Style",
                    sample_text=(
                        "Most Shopify & SaaS founders keep raising ad budgets when their checkout LCP is 4.5s.\n"
                        "Fix three things before spending another dollar:\n"
                        "1. Remove render-blocking review scripts.\n"
                        "2. Freeze untested plugin updates outside staging.\n"
                        "3. Put automated uptime & Core Web Vitals alerts in place."
                    ),
                )
            )
        if db.execute(select(ClientHandle.id).limit(1)).first() is None:
            starter_handles = [
                ("humble_solutions", "youtube", "Main YouTube Shorts", "@HumbleSolutions", "postiz_queue"),
                ("humble_solutions", "linkedin", "Company Page", "https://linkedin.com/company/humble-solutions", "copy_only"),
                ("humble_solutions", "upwork", "Agency Profile", "https://upwork.com/agencies/humble-solutions", "copy_only"),
                ("humble_solutions", "reddit", "Community Outreach", "r/SaaS · r/shopify · r/agency", "oauth_auto"),
                ("assignxperts", "email", "Primary Outbound Domain", "outbound@assignxperts.com", "postiz_queue"),
                ("assignxperts", "linkedin", "AssignX Product Page", "https://linkedin.com/company/assignx", "copy_only"),
                ("assignxperts", "gem_portal", "Govt. Seller Account", "ASSIGNX-GEM-SELLER", "copy_only"),
            ]
            for ent_id, plat, lbl, val, pub_mode in starter_handles:
                if db.get(EntityRecord, ent_id) is not None:
                    db.add(
                        ClientHandle(
                            entity_id=ent_id,
                            platform=plat,
                            account_label=lbl,
                            handle_or_url=val,
                            publish_mode=pub_mode,
                        )
                    )
        from core.connectors.registry import sync_client_connections
        from core.db.models import UserAccount

        for profile in kb.list_entities():
            sync_client_connections(db, profile.id)
        if db.execute(select(UserAccount.id).limit(1)).first() is None:
            for email, name, role, cid in [
                ("founder@humblesolutions.example", "Founder Admin", "founder", None),
                ("ops@humblesolutions.example", "GTM Operator", "operator", "humble_solutions"),
                ("sales@assignxperts.example", "Outbound Sales Lead", "sales", "assignxperts"),
                ("content@humblesolutions.example", "Content Producer", "content", "humble_solutions"),
            ]:
                db.add(UserAccount(email=email, name=name, role=role, client_id=cid))

        # One-time idempotent migration from legacy approval_queue into unified inbox_items
        from core.db.models import ApprovalItem, DraftRecord, FindRecord, InboxItemRecord, OpportunityRecord
        from core.workflow.pillars import normalize_pillar

        already_migrated_ids = {
            x for x in db.scalars(select(InboxItemRecord.approval_queue_id).where(InboxItemRecord.approval_queue_id.is_not(None))).all()
        }
        legacy_rows = db.scalars(select(ApprovalItem).order_by(ApprovalItem.id)).all()
        for leg in legacy_rows:
            if leg.id in already_migrated_ids:
                continue
            canon_pillar = normalize_pillar(leg.pillar)
            ext_id = leg.source_ref or f"legacy-{leg.id}"
            find = db.scalars(
                select(FindRecord).where(
                    FindRecord.client_id == leg.entity_id,
                    FindRecord.platform == leg.platform.lower(),
                    FindRecord.external_id == ext_id,
                )
            ).first()
            if find is None:
                find = FindRecord(
                    client_id=leg.entity_id,
                    pillar=canon_pillar,
                    platform=leg.platform.lower(),
                    external_id=ext_id,
                    url=leg.source_url,
                    title=leg.title[:510],
                    body=leg.context_preview,
                    origin=leg.origin if leg.origin in ("live", "sample", "manual", "import") else "manual",
                )
                db.add(find)
                db.flush()

            decision_map = {"pending": "pending", "copy_ready": "handed_off", "approved": "approved", "published": "sent", "rejected": "rejected", "failed": "failed"}
            dec = decision_map.get(leg.status, "pending")
            opp = OpportunityRecord(
                client_id=leg.entity_id,
                find_id=find.id,
                pillar=canon_pillar,
                score=max(1, min(10, int(leg.intent_score or 7))),
                reasons_json=["Migrated from legacy queue"],
                matched_service=canon_pillar,
                status="in_inbox" if dec == "pending" else dec,
            )
            db.add(opp)
            db.flush()

            draft = DraftRecord(
                client_id=leg.entity_id,
                opportunity_id=opp.id,
                pillar=canon_pillar,
                kind="reply",
                text=(leg.edited_text or "").strip() or leg.draft_text,
                versions_json=[leg.draft_text] + ([leg.edited_text] if leg.edited_text else []),
                ai_mode=leg.ai_mode if leg.ai_mode in ("real", "practice", "none") else "practice",
            )
            db.add(draft)
            db.flush()

            db.add(
                InboxItemRecord(
                    client_id=leg.entity_id,
                    draft_id=draft.id,
                    opportunity_id=opp.id,
                    approval_queue_id=leg.id,
                    pillar=canon_pillar,
                    source_ref=leg.source_ref,
                    platform=leg.platform.lower(),
                    channel_label=leg.channel_label,
                    source_url=leg.source_url,
                    title=leg.title[:510],
                    context_preview=leg.context_preview,
                    draft_text=leg.draft_text,
                    edited_text=leg.edited_text,
                    matched_case_study_id=leg.matched_case_study_id,
                    intent_score=leg.intent_score,
                    safety_flags_json=leg.safety_flags_json or [],
                    origin=leg.origin,
                    ai_mode=leg.ai_mode,
                    send_mode=leg.send_mode,
                    decision=dec,
                    reason=leg.reviewer_notes,
                    reviewed_by=leg.reviewed_by,
                    published_at=leg.published_at,
                    publish_result_json=leg.publish_result_json or {},
                    decided_at=leg.reviewed_at,
                    created_at=leg.created_at,
                )
            )
        db.commit()
