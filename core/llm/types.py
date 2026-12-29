"""Shared Pydantic schemas and helper utilities for LLM clients."""

from __future__ import annotations

import json
import re
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)


class TriageResult(BaseModel):
    """Structured output returned by the fast Gemini triage tier."""

    intent_score: int = Field(ge=1, le=10, description="Commercial/buyer intent score from 1 to 10.")
    intent_category: Literal["high_intent", "medium_intent", "low_intent", "noise"]
    matched_service: Literal[
        "tech_amc",
        "tech_outsourcing",
        "web_portfolio",
        "marketing_retainer",
        "assignx_core",
        "gem_contracts",
        "none",
    ]
    region_match: str = Field(default="global", description="Detected region or target market match.")
    rationale: str = Field(description="Concise explanation for the score and service match.")
    should_draft: bool = Field(description="Whether to escalate to Claude for reply drafting.")


class DraftReplyResult(BaseModel):
    """Structured output returned by the high-nuance Claude drafting tier."""

    reply_text: str = Field(description="Platform-appropriate, value-first response with zero hard-sell spam.")
    matched_case_study_id: str = Field(default="", description="ID of referenced case study if applicable.")
    angle_summary: str = Field(description="1-line summary of the diagnostic/value angle taken.")
    safety_flags: list[str] = Field(
        default_factory=list,
        description="Any advisory flags (e.g., 'no_links_included', 'platform_copy_only').",
    )


class DigestResult(BaseModel):
    """Structured weekly Substack digest compiled from winning Q&A threads."""

    title: str
    markdown_body: str


class SiteAuditBrief(BaseModel):
    """5-bullet pre-call site audit and GTM brief generated on Cal.com bookings."""

    bullets: list[str] = Field(min_length=3, max_length=6)
    recommended_offer: str


class TrendRankItem(BaseModel):
    topic: str
    channel: Literal["youtube", "tiktok", "instagram", "linkedin", "x"]
    demand_score: int = Field(ge=1, le=10)
    keywords: list[str] = Field(default_factory=list)
    angle: str = ""


class TrendClusterResult(BaseModel):
    trends: list[TrendRankItem]


class OutlierDecodeResult(BaseModel):
    hook_pattern: str
    pacing_structure: str
    cta_formula: str
    adapted_angle_for_entity: str


class ScriptStudioResult(BaseModel):
    hooks: list[str] = Field(min_length=3, max_length=7)
    best_hook_score: int = Field(ge=1, le=10)
    script_body: str
    broll_cues: list[str] = Field(default_factory=list)
    fact_check_notes: str = "Verified against Knowledge Base."


class OutboundEnrichResult(BaseModel):
    icp_score: int = Field(ge=1, le=10)
    trigger_signals: list[str] = Field(default_factory=list)
    pain_hypothesis: str
    should_target: bool


class OutboundCopyResult(BaseModel):
    subject_lines: list[str] = Field(min_length=1)
    email_steps: list[str] = Field(min_length=1)
    call_opener: str
    diagnostic_questions: list[str]
    likely_objections: dict[str, str] = Field(default_factory=dict)


class GeMTenderScoreResult(BaseModel):
    fit_score: int = Field(ge=1, le=10)
    eligibility_summary: str
    action_checklist: list[str] = Field(default_factory=list)


class JobFitDraftResult(BaseModel):
    fit_score: int = Field(ge=1, le=10)
    matched_service: str
    cover_letter: str
    amc_upsell_angle: str


class DraftVariationItem(BaseModel):
    label: str
    hook_style: str
    reply_text: str


class DraftVariationsResult(BaseModel):
    variations: list[DraftVariationItem] = Field(min_length=2, max_length=4)


class FollowUpResult(BaseModel):
    followup_text: str
    cta_type: str = "booking_link"


class LLMCallMetadata(BaseModel):
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


class LLMExecutionResult(BaseModel, Generic[T]):
    parsed: T
    meta: LLMCallMetadata


def extract_json_object(raw_text: str) -> dict:
    """Extract the first valid JSON object from model text output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        loaded = json.loads(cleaned)
        if isinstance(loaded, dict):
            return loaded
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        loaded = json.loads(match.group(0))
        if isinstance(loaded, dict):
            return loaded
    raise ValueError(f"Could not parse JSON object from LLM response: {raw_text[:200]}")
