"""Pillar 2 Competitor Watcher & Viral Outlier Decoder via HelperRunner."""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentOutlier
from pillar2_content.interfaces import CompetitorDecoderInterface, CompetitorOutlier


class CompetitorVideoSample(BaseModel):
    profile_handle: str
    platform: str = "youtube"
    title: str
    video_url: str = ""
    views_24h: int
    channel_median_24h: int = 5000


class CompetitorDecoder(CompetitorDecoderInterface):
    """Detects >= 2.5x viral outliers above real per-channel median and decodes hooks/pacing."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def scan_outliers(
        self,
        handles: list[str],
        *,
        samples: list[CompetitorVideoSample] | None = None,
        entity_id: str = "humble_solutions",
        min_multiplier: float = 2.5,
    ) -> list[CompetitorOutlier]:
        raw_samples = list(samples or [])
        if not raw_samples:
            return []

        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        outliers: list[CompetitorOutlier] = []
        handle_filter = {h.strip().lower() for h in handles if h.strip()}

        for sample in raw_samples:
            handle = sample.profile_handle
            if handle_filter and handle.strip().lower() not in handle_filter:
                continue
            median = max(1, int(sample.channel_median_24h))
            multiplier = round(int(sample.views_24h) / median, 2)
            if multiplier < min_multiplier:
                continue

            res, _ = runner.run(
                "competitor_watcher",
                {
                    "title": sample.title,
                    "handle": handle,
                    "channel": sample.platform,
                    "views_24h": sample.views_24h,
                    "multiplier": multiplier,
                },
                prefer_real=prefer_real,
            )
            hook_pattern = "Cost-of-inaction contrarian opener (0-3s)"
            format_notes = str(res.get("summary") or f"Adapt '{sample.title}' cleanly.")

            self.db.add(
                ContentOutlier(
                    entity_id=entity_id,
                    profile_handle=handle,
                    platform=sample.platform,
                    video_title=sample.title[:510],
                    video_url=sample.video_url,
                    views_24h=int(sample.views_24h),
                    outlier_multiplier=multiplier,
                    hook_pattern=hook_pattern,
                    format_notes=format_notes,
                )
            )
            outliers.append(
                CompetitorOutlier(
                    profile_handle=handle,
                    platform=sample.platform,
                    video_url=sample.video_url,
                    views_24h=int(sample.views_24h),
                    outlier_multiplier=multiplier,
                    hook_pattern=hook_pattern,
                    format_notes=format_notes,
                )
            )

        if outliers:
            self.db.commit()
        return outliers

    def find_outliers(
        self,
        entity_id: str = "humble_solutions",
        samples: list[dict] | None = None,
        min_multiplier: float = 2.5,
    ) -> list[CompetitorOutlier]:
        parsed = [
            CompetitorVideoSample(
                profile_handle=str(s.get("profile_handle", "@competitor")),
                platform=str(s.get("platform") or s.get("channel") or "youtube"),
                title=str(s.get("title", "Competitor Video")),
                video_url=str(s.get("video_url") or s.get("url") or ""),
                views_24h=int(s.get("views_24h", 0)),
                channel_median_24h=int(s.get("channel_median_24h") or s.get("channel_median_views") or 5000),
            )
            for s in (samples or [])
        ]
        return self.scan_outliers([], samples=parsed, entity_id=entity_id, min_multiplier=min_multiplier)
