"""Pillar 2 Competitor Researcher: flags 24h viral outliers and decodes format/hooks."""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.db.models import ContentOutlier
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import OutlierDecodeResult
from core.skills import load_skill
from pillar2_content.interfaces import CompetitorDecoderInterface, CompetitorOutlier


class CompetitorVideoSample(BaseModel):
    profile_handle: str
    platform: str = "youtube"
    title: str
    video_url: str
    views_24h: int
    channel_median_24h: int


class CompetitorDecoder(CompetitorDecoderInterface):
    """Detects >= 2.5x viral outliers and decodes hook/pacing structure with Claude."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def scan_outliers(
        self,
        handles: list[str],
        samples: list[CompetitorVideoSample] | None = None,
        min_multiplier: float = 2.5,
        entity_id: str = "humble_solutions",
    ) -> list[CompetitorOutlier]:
        feed = samples or [
            CompetitorVideoSample(
                profile_handle=h,
                platform="youtube",
                title=f"Why Most Agency Websites Lose 60% of Paid Traffic ({h})",
                video_url=f"https://youtube.com/@{h.lstrip('@')}/watch?v=demo",
                views_24h=32000,
                channel_median_24h=8000,
            )
            for h in (handles or ["@agency_growth_lab"])
        ]

        skill = load_skill("competitor_outlier_decoder")
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=False)
        outliers: list[CompetitorOutlier] = []

        for sample in feed:
            mult = round(sample.views_24h / max(1, sample.channel_median_24h), 2)
            if mult < min_multiplier:
                continue
            decoded = self.router.run(
                tier="craft_nuance",
                task_name="competitor_outlier_decode",
                pillar="pillar2_content",
                entity_id=entity_id,
                system_prompt=skill or "Decode competitor viral outlier hook and pacing structure.",
                user_prompt=(
                    f"{entity_ctx}\n"
                    f"HANDLE: {sample.profile_handle}\n"
                    f"PLATFORM: {sample.platform}\n"
                    f"VIDEO_TITLE: {sample.title}\n"
                    f"OUTLIER_MULTIPLIER: {mult}x"
                ),
                schema=OutlierDecodeResult,
            ).parsed
            outlier = CompetitorOutlier(
                profile_handle=sample.profile_handle,
                platform=sample.platform,
                video_url=sample.video_url,
                views_24h=sample.views_24h,
                outlier_multiplier=mult,
                hook_pattern=decoded.hook_pattern,
                format_notes=f"{decoded.pacing_structure} | {decoded.adapted_angle_for_entity}",
            )
            self.db.add(
                ContentOutlier(
                    entity_id=entity_id,
                    profile_handle=outlier.profile_handle,
                    platform=outlier.platform,
                    video_title=sample.title[:500],
                    video_url=outlier.video_url,
                    views_24h=outlier.views_24h,
                    outlier_multiplier=outlier.outlier_multiplier,
                    hook_pattern=outlier.hook_pattern,
                    format_notes=outlier.format_notes,
                )
            )
            outliers.append(outlier)
        self.db.commit()
        return outliers
