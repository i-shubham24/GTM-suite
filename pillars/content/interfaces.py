"""Typed contracts for the 30-agent inspired Pillar 2 Content Engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, Field


class TrendTopic(BaseModel):
    channel: Literal["youtube", "tiktok", "instagram", "linkedin", "x"]
    topic: str
    keyword_cluster: list[str] = Field(default_factory=list)
    demand_score: int = Field(ge=1, le=10)
    source_question_id: int | None = None


class CompetitorOutlier(BaseModel):
    profile_handle: str
    platform: str
    video_url: str
    views_24h: int
    outlier_multiplier: float
    hook_pattern: str = ""
    format_notes: str = ""


class ContentDraftSpec(BaseModel):
    entity_id: str = "humble_solutions"
    channel: Literal["youtube", "tiktok", "instagram", "linkedin", "x"]
    format_type: Literal["short_video", "long_video", "text_post", "thread", "carousel"]
    hooks: list[str] = Field(default_factory=list)
    script_body: str
    fact_check_passed: bool = True


class VideoRenderConfig(BaseModel):
    mode: Literal["local_ffmpeg", "api_avatar"] = "local_ffmpeg"
    tts_provider: str = "edge_tts"  # or kokoro / elevenlabs
    captions_enabled: bool = True
    avatar_provider: str = "none"  # or heygen


class ResearcherInterface(ABC):
    @abstractmethod
    def discover_trends(self, entity_id: str, limit: int = 20) -> list[TrendTopic]:
        """Populate `content_trends` and `content_questions` via Gemini Flash."""


class CompetitorDecoderInterface(ABC):
    @abstractmethod
    def scan_outliers(self, handles: list[str]) -> list[CompetitorOutlier]:
        """Identify 24h viral outliers and decode format/hooks."""


class ScriptStudioInterface(ABC):
    @abstractmethod
    def generate_script(self, entity_id: str, topic: TrendTopic) -> ContentDraftSpec:
        """Use Claude Sonnet + brand style memory to draft hooks, script, and fact check."""


class VideoRendererInterface(ABC):
    @abstractmethod
    def render(self, draft: ContentDraftSpec, config: VideoRenderConfig) -> str:
        """Render video via local TTS+Whisper+FFmpeg or ElevenLabs+HeyGen and return media path."""
