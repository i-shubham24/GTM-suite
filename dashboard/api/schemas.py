"""Shared Pydantic request/response DTOs for dashboard API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ApprovalItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pillar: str
    entity_id: str
    source_ref: str
    opportunity_id: int | None
    platform: str
    channel_label: str
    source_url: str
    title: str
    context_preview: str
    draft_text: str
    edited_text: str
    matched_case_study_id: str
    intent_score: int
    safety_flags_json: list[str]
    status: str
    origin: str = "manual"
    ai_mode: str = "practice"
    send_mode: str = "not_sent"
    reviewer_notes: str
    reviewed_by: str
    reviewed_at: datetime | None
    published_at: datetime | None
    publish_result_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DraftPatchRequest(BaseModel):
    edited_text: str
    reviewer_notes: str | None = None


class ApprovalCreateRequest(BaseModel):
    pillar: str = "pillar2_content"
    entity_id: str = "humble_solutions"
    platform: str = "linkedin"
    channel_label: str = "LinkedIn Founder"
    title: str
    draft_text: str
    context_preview: str = ""
    safety_flags: list[str] = Field(default_factory=list)
    intent_score: int = Field(default=8, ge=1, le=10)


class ApproveRequest(BaseModel):
    edited_text: str | None = None
    reviewer_notes: str | None = None
    publish_now: bool = False
    mark_posted: bool = False


class RejectRequest(BaseModel):
    reason: str = ""


class QASourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_id: str
    platform: str
    source_key: str
    display_name: str
    ingestion_mode: str
    publish_mode: str
    enabled: bool
    config_json: dict[str, Any]
    last_polled_at: datetime | None
    created_at: datetime


class QASourceCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    platform: str
    source_key: str
    display_name: str
    ingestion_mode: str = "reddit_json"
    publish_mode: str = "api_or_copy"
    enabled: bool = True
    config_json: dict[str, Any] = Field(default_factory=dict)


class QASourcePatchRequest(BaseModel):
    enabled: bool | None = None
    display_name: str | None = None
    config_json: dict[str, Any] | None = None


class ScanRequest(BaseModel):
    entity_id: str = "humble_solutions"
    source_ids: list[int] | None = None
    include_fixtures: bool = False
    fixtures_only: bool = False
    max_drafts: int | None = Field(default=None, ge=1, le=50)


class ManualCaptureRequest(BaseModel):
    entity_id: str = "humble_solutions"
    platform: str
    title: str
    body: str
    url: str = ""
    author: str = "founder"
    channel_label: str = ""


class UrlFetchRequest(BaseModel):
    url: str
    prefer_chromium: bool = True


class DigestGenerateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    week_label: str | None = None
    limit: int = Field(default=8, ge=1, le=25)
    approval_ids: list[int] | None = None


class QASettingPatchRequest(BaseModel):
    min_intent_score: int | None = Field(default=None, ge=1, le=10)
    daily_post_cap: int | None = Field(default=None, ge=1, le=50)
    cooldown_minutes: int | None = Field(default=None, ge=1, le=1440)
    worker_enabled: bool | None = None
    require_target_region: bool | None = None


class QAWatchlistCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    service_line: str = "tech_amc"
    keyword: str
    platform_scope: str = "all"
    is_negative: bool = False


class QADirectoryCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    platform: str
    name: str
    url: str = ""
    check_cadence: str = "daily"
    notes: str = ""


class TriageDryRunRequest(BaseModel):
    entity_id: str = "humble_solutions"
    platform: str = "reddit"
    channel_label: str = ""
    title: str
    body: str


class PromoteOpportunityRequest(BaseModel):
    case_study_id: str = ""
    angle: str = "diagnostic"


class DraftRegenerateRequest(BaseModel):
    platform_preset: str = ""
    angle: str = "Diagnostic Checklist"
    case_study_id: str = ""
    cta_mode: str = "no_link"
    tone_modifier: str = "default"


class FollowUpGenerateRequest(BaseModel):
    op_reply_text: str
    booking_url: str = ""


class QAOutcomeCreateRequest(BaseModel):
    approval_id: int | None = None
    opportunity_id: int | None = None
    platform: str = "reddit"
    outcome_stage: str = "posted"
    utm_link: str = ""
    notes: str = ""
    deal_id: int | None = None


class EntityYamlUpdateRequest(BaseModel):
    yaml_text: str


# --- Central CRM & Partner Portal Schemas ---

class CRMDealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_id: str
    company_entity: str
    source_pillar: str
    source_detail: str
    region: str
    revenue_model: str
    deal_value: float
    mrr: float
    partner_id: int | None
    commission_rate: float
    stage: str
    company_name: str
    contact_name: str
    contact_email: str
    domain: str
    notes: str
    pre_call_brief: str
    cal_booking_uid: str
    created_at: datetime
    updated_at: datetime


class CRMDealCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    source_pillar: str = "Pillar 3"
    source_detail: str = ""
    region: str = "US"
    revenue_model: str = "MRR / AMC"
    deal_value: float = 0.0
    mrr: float = 0.0
    partner_code: str | None = None
    stage: str = "Lead"
    company_name: str
    contact_name: str = ""
    contact_email: str = ""
    domain: str = ""
    notes: str = ""


class CRMDealPatchRequest(BaseModel):
    stage: str | None = None
    deal_value: float | None = None
    mrr: float | None = None
    notes: str | None = None


class PartnerCreateRequest(BaseModel):
    agency_name: str
    contact_name: str = ""
    contact_email: str
    password: str
    partner_code: str | None = None
    commission_rate: float = Field(default=0.20, ge=0.0, le=1.0)


class PartnerLoginRequest(BaseModel):
    identifier: str  # email or partner_code
    password: str


class PartnerLeadCreateRequest(BaseModel):
    company_name: str
    contact_name: str
    contact_email: str
    service_interest: str
    region: str = "US"


class CommissionCreateRequest(BaseModel):
    deal_id: int | None = None
    invoice_type: str = "Monthly AMC"
    invoice_amount: float = Field(gt=0)
    status: str = "Pending"
    notes: str = ""


class CommissionPatchRequest(BaseModel):
    status: str
