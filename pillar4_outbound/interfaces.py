"""Typed contracts for AssignXperts / AssignX Outbound, GeM Tenders, and Agency Partner outreach."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, Field


class ProspectProfile(BaseModel):
    entity_id: str = "assignxperts"
    track: Literal["cold_email", "cold_call", "gem_portal", "offline_agency"] = "cold_email"
    company_name: str
    website: str = ""
    region: str = ""
    contact_name: str = ""
    contact_role: str = ""
    contact_email: str = ""
    trigger_signals: list[str] = Field(default_factory=list)
    icp_score: int = Field(default=0, ge=0, le=10)


class EmailSequence(BaseModel):
    prospect: ProspectProfile
    subject_lines: list[str]
    steps: list[str]


class ColdCallBrief(BaseModel):
    prospect: ProspectProfile
    opener: str
    diagnostic_questions: list[str]
    likely_objections: dict[str, str] = Field(default_factory=dict)


class GeMTenderAlert(BaseModel):
    tender_id: str
    title: str
    department: str
    deadline: str
    eligibility_summary: str
    fit_score: int = Field(ge=1, le=10)


class OutboundEnricherInterface(ABC):
    @abstractmethod
    def enrich_and_score(self, raw_prospects: list[dict]) -> list[ProspectProfile]:
        """Use Gemini Flash to audit prospect signals and score ICP fit."""


class OutboundWriterInterface(ABC):
    @abstractmethod
    def build_sequence(self, prospect: ProspectProfile) -> EmailSequence:
        """Use Claude Sonnet to generate personalized outbound email sequence."""

    @abstractmethod
    def build_call_brief(self, prospect: ProspectProfile) -> ColdCallBrief:
        """Use Claude Sonnet to generate a concise 60-second cold call brief."""
