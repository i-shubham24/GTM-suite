"""Safe webhook / manual capture adapter for Quora, LinkedIn, and Facebook Groups."""

from __future__ import annotations

from core.db.models import QASource
from pillars.communities.adapters.base import BaseQAAdapter, IngestedPost


class WebCaptureAdapter(BaseQAAdapter):
    """Push-based adapter for strict platforms where headless scraping or auto-posting risks bans."""

    def fetch(self, source: QASource) -> list[IngestedPost]:  # noqa: ARG002
        # Threads enter via `/api/pillar3/capture` webhook or the Dashboard Quick Capture form.
        return []
