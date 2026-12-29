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
        ("entities", "brand_voice", "TEXT DEFAULT ''"),
        ("entities", "monthly_ai_budget_usd", "FLOAT DEFAULT 65.0"),
        ("client_handles", "owner", "VARCHAR(64) DEFAULT 'founder'"),
        ("approval_queue", "origin", "VARCHAR(24) DEFAULT 'manual'"),
        ("approval_queue", "ai_mode", "VARCHAR(24) DEFAULT 'practice'"),
        ("approval_queue", "send_mode", "VARCHAR(24) DEFAULT 'not_sent'"),
        ("qa_opportunities", "origin", "VARCHAR(24) DEFAULT 'live'"),
        ("outbound_leads", "origin", "VARCHAR(24) DEFAULT 'manual'"),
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
                db.add(EntityRecord(id=profile.id, name=profile.name, config_hash=config_hash))
            elif existing.config_hash != config_hash or existing.name != profile.name:
                existing.name = profile.name
                existing.config_hash = config_hash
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
        db.commit()
