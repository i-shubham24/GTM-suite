"""Centralized SQLAlchemy ORM schema across Core, Pillar 3, and Pillar 2/4 interfaces."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base ORM class."""


class EntityRecord(Base):
    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(32), nullable=False)
    regions_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    services_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    icps_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    active_pillars_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    do_not_offer_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    reply_rules_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    offer_profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    brand_voice: Mapped[str] = mapped_column(Text, default="")
    monthly_ai_budget_usd: Mapped[float] = mapped_column(Float, default=65.0)
    daily_ai_budget_usd: Mapped[float] = mapped_column(Float, default=5.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class QASource(Base):
    __tablename__ = "qa_sources"
    __table_args__ = (UniqueConstraint("platform", "source_key", name="uq_qa_source_platform_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions")
    platform: Mapped[str] = mapped_column(String(32), index=True)
    source_key: Mapped[str] = mapped_column(String(256))
    display_name: Mapped[str] = mapped_column(String(160))
    ingestion_mode: Mapped[str] = mapped_column(String(32), default="reddit_json")
    publish_mode: Mapped[str] = mapped_column(String(32), default="copy_only")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SubstackDigest(Base):
    __tablename__ = "substack_digests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions")
    week_label: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(256))
    source_approval_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list)
    markdown_draft: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LLMRun(Base):
    __tablename__ = "llm_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), index=True)
    task_tier: Mapped[str] = mapped_column(String(32), index=True)
    task_name: Mapped[str] = mapped_column(String(64), default="")
    provider: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="ok")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Reserved Schema Interfaces for Pillar 2 (Content Engine) & Pillar 4 (Outbound) ---

class ContentTrend(Base):
    """Pillar 2 parity table for `trends.db`."""

    __tablename__ = "content_trends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions")
    channel: Mapped[str] = mapped_column(String(32))
    topic: Mapped[str] = mapped_column(String(256))
    outlier_score: Mapped[float] = mapped_column(Float, default=0.0)
    source_url: Mapped[str] = mapped_column(String(1024), default="")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentQuestion(Base):
    """Pillar 2 parity table for `questions.db` (can ingest winning Pillar 3 buyer questions)."""

    __tablename__ = "content_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions")
    source_platform: Mapped[str] = mapped_column(String(32))
    question_text: Mapped[str] = mapped_column(Text)
    demand_score: Mapped[int] = mapped_column(Integer, default=0)
    linked_opportunity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OutboundLead(Base):
    """Pillar 4 schema for AssignXperts / AssignX outbound & GeM / agency partner tracks."""

    __tablename__ = "outbound_leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="assignxperts")
    track: Mapped[str] = mapped_column(String(32), default="cold_email")  # cold_email | cold_call | gem_portal | offline_agency
    company_name: Mapped[str] = mapped_column(String(256))
    contact_name: Mapped[str] = mapped_column(String(128), default="")
    contact_email: Mapped[str] = mapped_column(String(256), default="")
    region: Mapped[str] = mapped_column(String(64), default="")
    icp_score: Mapped[int] = mapped_column(Integer, default=0)
    audit_summary: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(24), default="manual")
    status: Mapped[str] = mapped_column(String(32), default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Shared Backbone: Central CRM & Agency Partner Portal (20% Referral Model) ---

class PartnerAccount(Base):
    """Scoped agency partner account for the 20% offline/referral revenue-share model."""

    __tablename__ = "partners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partner_code: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    agency_name: Mapped[str] = mapped_column(String(160))
    contact_name: Mapped[str] = mapped_column(String(128), default="")
    contact_email: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    commission_rate: Mapped[float] = mapped_column(Float, default=0.20)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CRMDeal(Base):
    """Unified CRM deal schema across Humble Solutions, AssignXperts, all 4 pillars & Offline."""

    __tablename__ = "crm_deals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    company_entity: Mapped[str] = mapped_column(String(64), default="Humble Solutions")
    source_pillar: Mapped[str] = mapped_column(String(32), default="Pillar 3", index=True)
    source_detail: Mapped[str] = mapped_column(String(160), default="")
    region: Mapped[str] = mapped_column(String(16), default="US")
    revenue_model: Mapped[str] = mapped_column(String(32), default="MRR / AMC")
    deal_value: Mapped[float] = mapped_column(Float, default=0.0)
    mrr: Mapped[float] = mapped_column(Float, default=0.0)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id", ondelete="SET NULL"), nullable=True, index=True)
    commission_rate: Mapped[float] = mapped_column(Float, default=0.0)
    stage: Mapped[str] = mapped_column(String(32), default="Lead", index=True)
    account_owner: Mapped[str] = mapped_column(String(64), default="founder")

    company_name: Mapped[str] = mapped_column(String(256), default="")
    contact_name: Mapped[str] = mapped_column(String(128), default="")
    contact_email: Mapped[str] = mapped_column(String(256), default="", index=True)
    domain: Mapped[str] = mapped_column(String(256), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    pre_call_brief: Mapped[str] = mapped_column(Text, default="")
    cal_booking_uid: Mapped[str] = mapped_column(String(128), default="")
    external_crm_id: Mapped[str] = mapped_column(String(128), default="")
    origin: Mapped[str] = mapped_column(String(24), default="live")
    # Sprint 9 (money): when the stage last changed, when the deal was won, and the AMC renewal date.
    stage_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    won_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    amc_renewal_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PartnerCommission(Base):
    """20% commission ledger tracking One-Time vs. Monthly AMC cleared invoices."""

    __tablename__ = "partner_commissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id", ondelete="CASCADE"), index=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("crm_deals.id", ondelete="SET NULL"), nullable=True)
    invoice_type: Mapped[str] = mapped_column(String(32), default="Monthly AMC")  # One-Time | Monthly AMC
    invoice_amount: Mapped[float] = mapped_column(Float, default=0.0)
    commission_rate: Mapped[float] = mapped_column(Float, default=0.20)
    commission_amount: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="Pending", index=True)  # Pending | Ready for Payout | Paid
    # Sprint 9: "one-time" or the month "YYYY-MM" of a monthly component; "" for rows entered by hand.
    period: Mapped[str] = mapped_column(String(16), default="", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Pillar 3 (3. Q/A websites) Operational Workbench Models ---


class QASetting(Base):
    """Per-entity operator tuning & safety guardrails for Pillar 3 Q/A websites."""

    __tablename__ = "qa_settings"

    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    min_intent_score: Mapped[int] = mapped_column(Integer, default=7)
    daily_post_cap: Mapped[int] = mapped_column(Integer, default=5)
    cooldown_minutes: Mapped[int] = mapped_column(Integer, default=30)
    worker_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    require_target_region: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class QAWatchlist(Base):
    """Trigger keywords and negative noise exclusion terms for Pillar 3 scanning."""

    __tablename__ = "qa_watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    service_line: Mapped[str] = mapped_column(String(64), default="tech_amc")
    keyword: Mapped[str] = mapped_column(String(160), nullable=False)
    platform_scope: Mapped[str] = mapped_column(String(32), default="all")
    is_negative: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QACommunityDirectory(Base):
    """Tracked FB Groups, LinkedIn searches, and Quora Spaces for human-guided capture."""

    __tablename__ = "qa_directories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)  # facebook | linkedin | quora
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), default="")
    check_cadence: Mapped[str] = mapped_column(String(32), default="daily")  # 4h | daily | weekly
    notes: Mapped[str] = mapped_column(Text, default="")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Pillar 2 (2. Content: Camera & Non Camera) Workbench Models ---


class ContentCompetitor(Base):
    """Tracked competitor creator handles across YouTube, TikTok, Insta, LinkedIn, Twitter."""

    __tablename__ = "content_competitors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    platform: Mapped[str] = mapped_column(String(32), default="youtube")
    profile_handle: Mapped[str] = mapped_column(String(128), nullable=False)
    profile_url: Mapped[str] = mapped_column(String(1024), default="")
    median_views_24h: Mapped[int] = mapped_column(Integer, default=5000)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentOutlier(Base):
    """Decoded >= 2.5x viral competitor outliers saved for script adaptation."""

    __tablename__ = "content_outliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    profile_handle: Mapped[str] = mapped_column(String(128), default="")
    platform: Mapped[str] = mapped_column(String(32), default="youtube")
    video_title: Mapped[str] = mapped_column(String(512), default="")
    video_url: Mapped[str] = mapped_column(String(1024), default="")
    views_24h: Mapped[int] = mapped_column(Integer, default=0)
    outlier_multiplier: Mapped[float] = mapped_column(Float, default=2.5)
    hook_pattern: Mapped[str] = mapped_column(Text, default="")
    format_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentStyleSample(Base):
    """Reference founder posts used by Script Studio to match Non-Camera & Camera voice."""

    __tablename__ = "content_style_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    channel: Mapped[str] = mapped_column(String(32), default="linkedin")
    title: Mapped[str] = mapped_column(String(160), default="Founder Voice Reference")
    sample_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentRenderJob(Base):
    """Camera video production plans & render job manifests (Local FFmpeg or API Avatar)."""

    __tablename__ = "content_render_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    channel: Mapped[str] = mapped_column(String(32), default="youtube")
    title: Mapped[str] = mapped_column(String(256), default="")
    render_mode: Mapped[str] = mapped_column(String(32), default="local_ffmpeg")
    manifest_path: Mapped[str] = mapped_column(String(512), default="")
    plan_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="planned")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentScheduleItem(Base):
    """Content Calendar & 48h/7d Engagement Analytics closing Pillar 2 feedback loop."""

    __tablename__ = "content_schedule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbox_items.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[str] = mapped_column(String(32), default="youtube")
    format_type: Mapped[str] = mapped_column(String(32), default="short_video")
    title: Mapped[str] = mapped_column(String(256), default="")
    scheduled_for: Mapped[str] = mapped_column(String(64), default="2026-12-30T10:00")
    status: Mapped[str] = mapped_column(String(32), default="scheduled")  # scheduled | published | metrics_logged
    views_48h: Mapped[int] = mapped_column(Integer, default=0)
    clicks_48h: Mapped[int] = mapped_column(Integer, default=0)
    leads_7d: Mapped[int] = mapped_column(Integer, default=0)
    postiz_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClientHandle(Base):
    """Per-client social, community, marketplace, and outbound handles for workspace isolation."""

    __tablename__ = "client_handles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    platform: Mapped[str] = mapped_column(String(32), default="linkedin", index=True)
    account_label: Mapped[str] = mapped_column(String(128), default="Primary Handle")
    handle_or_url: Mapped[str] = mapped_column(String(256), nullable=False)
    owner: Mapped[str] = mapped_column(String(64), default="founder")
    publish_mode: Mapped[str] = mapped_column(String(32), default="copy_only")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Phase 1 Shared Core Data Objects (One Model for All Pillars) ---


class UserAccount(Base):
    """Role-scoped team and partner user accounts."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("entities.id"), nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(32), default="operator", index=True)  # founder | operator | sales | content | partner
    password_hash: Mapped[str] = mapped_column(String(256), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Sprint 2 team backbone: one of the 5 teammate roles (founder | sales | freelance |
    # content_communities | ops_inbound); empty for partner / legacy accounts.
    team_role: Mapped[str] = mapped_column(String(32), default="", index=True)
    telegram_chat_id: Mapped[str] = mapped_column(String(64), default="")
    telegram_user_id: Mapped[str] = mapped_column(String(64), default="")
    gmail_address: Mapped[str] = mapped_column(String(256), default="")
    gmail_query: Mapped[str] = mapped_column(String(256), default="")  # Gmail search for new mail, e.g. "in:inbox newer_than:2d"
    gmail_label: Mapped[str] = mapped_column(String(128), default="GTM/Processed")  # label added after processing
    gmail_token_file: Mapped[str] = mapped_column(String(512), default="")  # path to this mailbox's OAuth token file (never the token)
    mailbox_client_id: Mapped[str] = mapped_column(String(64), default="")  # workspace this mailbox feeds (empty = home client)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    backup_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ConnectionRecord(Base):
    """Per-client outside service mode (real vs practice) and health state."""

    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("client_id", "service", name="uq_connection_client_service"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    service: Mapped[str] = mapped_column(String(64), index=True)
    display_name: Mapped[str] = mapped_column(String(128), default="")
    category: Mapped[str] = mapped_column(String(32), default="connector")  # ai | discovery | delivery | video | crm
    mode: Mapped[str] = mapped_column(String(24), default="practice")  # real | practice
    health_status: Mapped[str] = mapped_column(String(32), default="practice")  # healthy | practice | missing_key | error
    health_detail: Mapped[str] = mapped_column(Text, default="")
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_live_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SourceRecord(Base):
    """Watched source across any pillar (watchlist, subreddit, competitor, tender query, map area)."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)  # jobs | content | communities | outbound | tenders | offline
    source_type: Mapped[str] = mapped_column(String(32), default="search")
    query: Mapped[str] = mapped_column(String(512), default="")
    schedule: Mapped[str] = mapped_column(String(64), default="every_30m")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FindRecord(Base):
    """Raw item pulled from a connector, deduped per client and source platform."""

    __tablename__ = "finds"
    __table_args__ = (UniqueConstraint("client_id", "platform", "external_id", name="uq_find_client_platform_ext"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(256), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), default="")
    title: Mapped[str] = mapped_column(String(512), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(24), default="sample", index=True)  # live | sample | manual | import
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OpportunityRecord(Base):
    """Qualified or skipped Find following standard 7-step workflow statuses."""

    __tablename__ = "opportunities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    find_id: Mapped[int] = mapped_column(ForeignKey("finds.id", ondelete="CASCADE"), index=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    reasons_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    matched_service: Mapped[str] = mapped_column(String(128), default="")
    region: Mapped[str] = mapped_column(String(64), default="global")
    tier: Mapped[int] = mapped_column(Integer, default=2)  # 1=Strategic, 2=Standard Qualified, 3=Not a fit/Exploring
    tier_signals_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    assigned_owner: Mapped[str] = mapped_column(String(64), default="operator")
    status: Mapped[str] = mapped_column(String(32), default="found", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DraftRecord(Base):
    """AI or manual draft tied to an Opportunity, tracking versions and checks."""

    __tablename__ = "drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="reply")  # reply | bid | email | script | checklist | profile
    text: Mapped[str] = mapped_column(Text, default="")
    versions_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    ai_mode: Mapped[str] = mapped_column(String(24), default="practice")  # real | practice | none
    checks_passed_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class InboxItemRecord(Base):
    """Unified single Inbox table across every pillar (replaces legacy approval_queue)."""

    __tablename__ = "inbox_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), nullable=True, index=True)
    opportunity_id: Mapped[int | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=True, index=True
    )
    approval_queue_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    source_ref: Mapped[str] = mapped_column(String(128), default="")
    platform: Mapped[str] = mapped_column(String(32), default="reddit", index=True)
    channel_label: Mapped[str] = mapped_column(String(160), default="")
    source_url: Mapped[str] = mapped_column(String(1024), default="")
    title: Mapped[str] = mapped_column(String(512), default="")
    context_preview: Mapped[str] = mapped_column(Text, default="")
    draft_text: Mapped[str] = mapped_column(Text, default="")
    edited_text: Mapped[str] = mapped_column(Text, default="")
    matched_case_study_id: Mapped[str] = mapped_column(String(64), default="")
    intent_score: Mapped[int] = mapped_column(Integer, default=7)
    safety_flags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    origin: Mapped[str] = mapped_column(String(24), default="sample")  # live | sample | manual | import
    ai_mode: Mapped[str] = mapped_column(String(24), default="practice")  # real | practice | none
    send_mode: Mapped[str] = mapped_column(String(24), default="not_sent")  # api | manual | practice | not_sent
    assignee: Mapped[str] = mapped_column(String(64), default="operator")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=5)
    decision: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending | approved | rejected | handed_off | sent | failed
    reason: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str] = mapped_column(String(64), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    publish_result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    workflow: Mapped[str] = mapped_column(String(64), default="", index=True)
    task_key: Mapped[str] = mapped_column(String(48), default="", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    automation_level: Mapped[str] = mapped_column(String(4), default="L2")  # level the item was routed at
    violations_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    second_opinion_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SendRecord(Base):
    """Actual outbound/community/social delivery record."""

    __tablename__ = "sends"
    __table_args__ = (Index("uq_sends_idempotency_key", "idempotency_key", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    inbox_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbox_items.id", ondelete="SET NULL"), nullable=True, index=True
    )
    opportunity_id: Mapped[int | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pillar: Mapped[str] = mapped_column(String(32), index=True)
    channel: Mapped[str] = mapped_column(String(64), default="manual")
    send_mode: Mapped[str] = mapped_column(String(24), default="not_sent")  # api | manual | practice | not_sent
    live_url: Mapped[str] = mapped_column(String(1024), default="")
    external_message_id: Mapped[str] = mapped_column(String(256), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    # client + lead/item + campaign + step; NULL for manual hand-offs and failed attempts (retry allowed)
    idempotency_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OutcomeRecord(Base):
    """Post-send measurement closing the Track and Learn loop."""

    __tablename__ = "outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    send_id: Mapped[int | None] = mapped_column(ForeignKey("sends.id", ondelete="SET NULL"), nullable=True, index=True)
    opportunity_id: Mapped[int | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    replied: Mapped[bool] = mapped_column(Boolean, default=False)
    views: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)
    call_booked: Mapped[bool] = mapped_column(Boolean, default=False)
    won_value: Mapped[float] = mapped_column(Float, default=0.0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RunRecord(Base):
    """Unified job runner execution log across all pillars."""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    workflow: Mapped[str] = mapped_column(String(64), index=True)
    trigger: Mapped[str] = mapped_column(String(32), default="button")  # schedule | button | assistant
    counts_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="completed", index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def ingested_count(self) -> int:
        return int((self.counts_json or {}).get("found", 0))

    @property
    def triaged_count(self) -> int:
        return int((self.counts_json or {}).get("triaged", self.counts_json.get("found", 0) if self.counts_json else 0))

    @property
    def qualified_count(self) -> int:
        return int((self.counts_json or {}).get("qualified", 0))

    @property
    def drafted_count(self) -> int:
        return int((self.counts_json or {}).get("drafted", 0))


class AICallRecord(Base):
    """Per-helper AI telemetry log tracking real vs practice calls, schema validity, and cost."""

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), nullable=True, index=True)
    helper_name: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(128), default="practice-rules-v2")
    ai_mode: Mapped[str] = mapped_column(String(24), default="practice", index=True)  # real | practice
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    schema_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Phase 2-4 Governance: Suppression, GeM Document Vault, Shop Visits, Autonomy & Learning ---


class SuppressionEntry(Base):
    """Global per-client opt-out / bounce suppression list preventing re-contact."""

    __tablename__ = "suppression_list"
    __table_args__ = (UniqueConstraint("client_id", "email", name="uq_suppression_client_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="assignxperts", index=True)
    email: Mapped[str] = mapped_column(String(256), index=True)
    reason: Mapped[str] = mapped_column(String(64), default="unsubscribe")  # unsubscribe | bounced | manual
    source_detail: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClientDocumentVault(Base):
    """Client certificates & eligibility profile (GeM, MSME, GST, PAN, Turnover, Case Studies)."""

    __tablename__ = "client_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    doc_type: Mapped[str] = mapped_column(String(48), default="msme")  # pan | gst | msme | startup_india | turnover | experience
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    value_or_url: Mapped[str] = mapped_column(String(512), default="")
    turnover_inr: Mapped[float] = mapped_column(Float, default=0.0)
    years_experience: Mapped[int] = mapped_column(Integer, default=3)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ShopVisitLog(Base):
    """Offline pillar shop-visit route tracker feeding local conversion & Deals."""

    __tablename__ = "shop_visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    shop_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="Retail Store")
    area: Mapped[str] = mapped_column(String(160), default="")
    phone_or_whatsapp: Mapped[str] = mapped_column(String(64), default="")
    has_website: Mapped[bool] = mapped_column(Boolean, default=False)
    visit_status: Mapped[str] = mapped_column(String(32), default="planned", index=True)  # planned | visited | interested | follow_up | won
    follow_up_date: Mapped[str] = mapped_column(String(32), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("crm_deals.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AutoApproveRule(Base):
    """Phase 4 per-workflow autonomy rules gated by measured first-try approval rate (>= 90%)."""

    __tablename__ = "auto_approve_rules"
    __table_args__ = (UniqueConstraint("client_id", "workflow", name="uq_auto_approve_client_wf"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    workflow: Mapped[str] = mapped_column(String(64), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    min_approval_rate: Mapped[float] = mapped_column(Float, default=0.90)
    min_sample_size: Mapped[int] = mapped_column(Integer, default=20)
    measured_approval_rate: Mapped[float] = mapped_column(Float, default=0.0)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LearningSuggestion(Base):
    """Phase 4 human-reviewed golden-set improvements captured from rejections & won deals."""

    __tablename__ = "learning_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    helper_name: Mapped[str] = mapped_column(String(64), index=True)
    source_kind: Mapped[str] = mapped_column(String(32), default="rejection")  # rejection | won_deal
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    suggested_output_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending | approved | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Sprint 0/1: time audit, golden sets, accuracy system ---


class TimeLog(Base):
    """Sprint 0 time audit: minutes a teammate spent on one Section C task."""

    __tablename__ = "time_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    teammate: Mapped[str] = mapped_column(String(96), index=True)
    task_key: Mapped[str] = mapped_column(String(48), index=True)
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    tool_used: Mapped[str] = mapped_column(String(128), default="")
    log_date: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AutomationLevel(Base):
    """Per-client automation level (L1 assist, L2 one-tap approve, L3 auto + spot-check) for one task."""

    __tablename__ = "automation_levels"
    __table_args__ = (UniqueConstraint("client_id", "task_key", name="uq_automation_level_client_task"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    task_key: Mapped[str] = mapped_column(String(48), index=True)
    level: Mapped[str] = mapped_column(String(4), default="L2")
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.8)
    note: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ProcessedInboundEmail(Base):
    """A mailbox message the IMAP reply poller has already looked at (so it is handled once).

    Only the Message-ID and the match result are kept; bodies of unmatched mail are never stored.
    client_id is '*' when the message did not match any email we sent.
    """

    __tablename__ = "processed_inbound_emails"
    __table_args__ = (UniqueConstraint("mailbox", "message_id", name="uq_processed_inbound_mailbox_msg"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mailbox: Mapped[str] = mapped_column(String(256), index=True)
    message_id: Mapped[str] = mapped_column(String(512))
    client_id: Mapped[str] = mapped_column(String(64), default="*", index=True)
    matched_email: Mapped[str] = mapped_column(String(320), default="")
    match_rule: Mapped[str] = mapped_column(String(32), default="")  # in_reply_to | references | sender | bounce | none
    category: Mapped[str] = mapped_column(String(32), default="")
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssistantPendingAction(Base):
    """An assistant action waiting for the person's Confirm (single use, 10 minute expiry).

    Stored in the database so a restart or a second API worker does not lose it. Only a SHA-256
    hash of the token is kept, so a database dump cannot be used to confirm actions.
    """

    __tablename__ = "assistant_pending_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    tool: Mapped[str] = mapped_column(String(64))
    args_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    client_id: Mapped[str] = mapped_column(String(64), index=True)
    user: Mapped[str] = mapped_column(String(128))
    summary: Mapped[str] = mapped_column(Text, default="")
    effect: Mapped[str] = mapped_column(Text, default="")
    warnings_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ControlFlag(Base):
    """Kill switches: global "stop all sending" (client_id='*') and per-workflow pause."""

    __tablename__ = "control_flags"
    __table_args__ = (UniqueConstraint("client_id", "flag", name="uq_control_flag_client_flag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), default="*", index=True)
    flag: Mapped[str] = mapped_column(String(96), index=True)  # stop_all_sending | pause:<workflow>
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    set_by: Mapped[str] = mapped_column(String(64), default="operator")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SpotCheck(Base):
    """Random 10% sample of L3 actions reviewed weekly by the task owner."""

    __tablename__ = "spot_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    task_key: Mapped[str] = mapped_column(String(48), index=True)
    inbox_item_id: Mapped[int | None] = mapped_column(ForeignKey("inbox_items.id", ondelete="SET NULL"), nullable=True, index=True)
    week_label: Mapped[str] = mapped_column(String(16), index=True)
    result: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | ok | error
    note: Mapped[str] = mapped_column(Text, default="")
    checked_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EditPair(Base):
    """Before/after pair captured when a human edits a draft before approving (weekly learning input)."""

    __tablename__ = "edit_pairs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    inbox_item_id: Mapped[int | None] = mapped_column(ForeignKey("inbox_items.id", ondelete="SET NULL"), nullable=True, index=True)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id", ondelete="SET NULL"), nullable=True)
    task_key: Mapped[str] = mapped_column(String(48), default="", index=True)
    kind: Mapped[str] = mapped_column(String(32), default="reply")
    before_text: Mapped[str] = mapped_column(Text, default="")
    after_text: Mapped[str] = mapped_column(Text, default="")
    editor: Mapped[str] = mapped_column(String(64), default="operator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AlertRecord(Base):
    """Monitoring alert (run failure, connector error, cost cap, demotion) logged and pushed to Telegram."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), default="*", index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # run_failed | connector_error | cost_cap | demotion | kill_switch
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    message: Mapped[str] = mapped_column(Text, default="")
    delivered_via: Mapped[str] = mapped_column(String(24), default="practice_log")  # telegram | practice_log | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class EvalResult(Base):
    """Last hold-out evaluation per helper (feeds the AI Accuracy view)."""

    __tablename__ = "eval_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    helper_name: Mapped[str] = mapped_column(String(64), index=True)
    evaluated_set: Mapped[str] = mapped_column(String(24), default="holdout")  # holdout | examples
    label_source: Mapped[str] = mapped_column(String(24), default="author_written")  # human_labelled | author_written
    ai_mode: Mapped[str] = mapped_column(String(24), default="practice")
    count: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class DealActivity(Base):
    """Sprint 2 auto CRM logging: one row per email / meeting / stage move / brief on a deal."""

    __tablename__ = "deal_activities"
    __table_args__ = (UniqueConstraint("client_id", "source", "external_id", name="uq_deal_activity_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("crm_deals.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="note")  # email_in | email_out | meeting | stage_move | brief | call_summary | note
    source: Mapped[str] = mapped_column(String(32), default="manual")  # gmail | calendar | calcom | rule | inbound | manual
    external_id: Mapped[str] = mapped_column(String(256), default="")
    subject: Mapped[str] = mapped_column(String(512), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(128), default="")
    match_rule: Mapped[str] = mapped_column(String(64), default="")  # company_domain | full_email | manual
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MailIngestRecord(Base):
    """Idempotency log for the Gmail ingest job: one row per (client, mailbox, Gmail message id)."""

    __tablename__ = "mail_ingest_log"
    __table_args__ = (UniqueConstraint("client_id", "mailbox", "message_id", name="uq_mail_ingest_message"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    mailbox: Mapped[str] = mapped_column(String(256), default="", index=True)
    message_id: Mapped[str] = mapped_column(String(256), default="")
    thread_id: Mapped[str] = mapped_column(String(256), default="")
    sender: Mapped[str] = mapped_column(String(256), default="")
    subject: Mapped[str] = mapped_column(String(512), default="")
    classification: Mapped[str] = mapped_column(String(32), default="ignored")  # job_alert | thread_reply | inbound_lead | deal_email | ignored
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    labeled: Mapped[bool] = mapped_column(Boolean, default=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class TelegramMessageLog(Base):
    """Every Telegram payload the tool sends (or would send in Practice Mode) per teammate."""

    __tablename__ = "telegram_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), default="*", index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    chat_id: Mapped[str] = mapped_column(String(64), default="")
    kind: Mapped[str] = mapped_column(String(32), default="alert", index=True)  # approval | digest | alert | inbound_alert | brief | prompt | answer
    item_ref: Mapped[str] = mapped_column(String(64), default="", index=True)
    text_preview: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    delivered_via: Mapped[str] = mapped_column(String(24), default="practice_log")  # telegram | practice_log | failed | no_chat
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class InboundLead(Base):
    """Sprint 3 Inbound Desk: one row per lead from any source, with reply timing and gate result."""

    __tablename__ = "inbound_leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    source: Mapped[str] = mapped_column(String(24), default="form", index=True)  # form | gmail | calcom | whatsapp | manual
    external_ref: Mapped[str] = mapped_column(String(256), default="", index=True)
    contact_name: Mapped[str] = mapped_column(String(160), default="")
    contact_email: Mapped[str] = mapped_column(String(256), default="", index=True)
    phone: Mapped[str] = mapped_column(String(48), default="")
    company: Mapped[str] = mapped_column(String(256), default="")
    service: Mapped[str] = mapped_column(String(128), default="")
    inquiry_type: Mapped[str] = mapped_column(String(32), default="other")
    message: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(24), default="live")  # live | sample | manual
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)  # new | replied | waiting | booked | closed
    tier: Mapped[int] = mapped_column(Integer, default=2)
    may_ai_speak: Mapped[bool] = mapped_column(Boolean, default=False)
    handoff_reason: Mapped[str] = mapped_column(Text, default="")
    gate_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    find_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opportunity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    inbox_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    deal_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    owner_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    backup_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    after_hours: Mapped[bool] = mapped_column(Boolean, default=False)
    reply_window_minutes: Mapped[int] = mapped_column(Integer, default=30)
    first_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_reply_by: Mapped[str] = mapped_column(String(24), default="")  # ai | human
    first_reply_text: Mapped[str] = mapped_column(Text, default="")
    human_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    breached: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    breach_owner_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    breach_backup_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wa_link: Mapped[str] = mapped_column(String(256), default="")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# --- Sprint 9: Money, reporting, follow-ups ---


class WeeklyReport(Base):
    """Monday report history: one row per client and ISO week, numbers computed from the database only."""

    __tablename__ = "weekly_reports"
    __table_args__ = (UniqueConstraint("client_id", "week_label", name="uq_weekly_report_client_week"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    week_label: Mapped[str] = mapped_column(String(16), index=True)  # e.g. 2026-W52
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    text_body: Mapped[str] = mapped_column(Text, default="")
    html_body: Mapped[str] = mapped_column(Text, default="")
    sample_only: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_to_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # [{user_id, name, delivered_via}]
    trigger: Mapped[str] = mapped_column(String(24), default="schedule")  # schedule | button
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DealFollowUp(Base):
    """A stale deal, proposal without reply, or AMC renewal due: one row per deal + reason + anchor (idempotent)."""

    __tablename__ = "deal_followups"
    __table_args__ = (UniqueConstraint("client_id", "dedupe_key", name="uq_deal_followup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), default="humble_solutions", index=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("crm_deals.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(32), index=True)  # stale_deal | proposal_no_reply | amc_renewal
    dedupe_key: Mapped[str] = mapped_column(String(160))
    detail: Mapped[str] = mapped_column(Text, default="")
    days_idle: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    owner_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    owner_name: Mapped[str] = mapped_column(String(128), default="")
    inbox_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | done | dismissed
    origin: Mapped[str] = mapped_column(String(24), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
