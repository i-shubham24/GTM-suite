"""Typed interfaces for freelance marketplace job scoring and proposal drafting."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel


class JobListing(BaseModel):
    platform: Literal[
        "upwork", "fiverr", "freelancer", "toptal", "peopleperhour", "contra", "wellfound", "remotive", "hn", "job_board",
    ]
    external_id: str
    title: str
    description: str
    budget_label: str = ""
    client_region: str = ""
    url: str = ""
    channel_label: str = ""
    origin: str = "manual"


class ProposalDraft(BaseModel):
    job_external_id: str
    fit_score: int
    matched_service: str
    cover_letter: str
    amc_upsell_angle: str = ""


class JobScorerInterface(ABC):
    @abstractmethod
    def score_and_draft(self, listing: JobListing) -> ProposalDraft:
        """Score platform listing via Gemini and draft custom proposal via Claude."""
