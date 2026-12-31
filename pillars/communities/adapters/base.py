"""Base contracts and adapter registry for Pillar 3 platforms."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from core.db.models import InboxItemRecord, QASource


class IngestedPost(BaseModel):
    """Normalized thread or question ingested from any community platform."""

    external_id: str
    platform: str
    url: str = ""
    author: str = "anonymous"
    title: str = ""
    body: str = ""
    channel_label: str = ""
    discovered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class BaseQAAdapter(ABC):
    """Adapter contract for fetching community threads and safely publishing replies."""

    @abstractmethod
    def fetch(self, source: QASource) -> list[IngestedPost]:
        """Fetch recent candidate posts/questions for a configured source."""

    def publish(self, item: InboxItemRecord, text: str) -> dict[str, Any]:
        """Publish an approved reply via API if supported, else return copy_ready."""
        return {
            "published": False,
            "copy_ready": True,
            "mode": "copy_only",
            "detail": f"{item.platform} uses safe manual copy-post; copy draft and open source URL.",
            "text_length": len(text),
        }


def get_adapter(ingestion_mode: str, platform: str) -> BaseQAAdapter:
    """Resolve the concrete adapter by ingestion_mode or platform."""
    from pillars.communities.adapters.discord import DiscordAdapter
    from pillars.communities.adapters.fixture import FixtureAdapter
    from pillars.communities.adapters.reddit import RedditJSONAdapter
    from pillars.communities.adapters.substack import SubstackRSSAdapter
    from pillars.communities.adapters.web_capture import WebCaptureAdapter

    mode_map: dict[str, type[BaseQAAdapter]] = {
        "reddit_json": RedditJSONAdapter,
        "discord_api": DiscordAdapter,
        "rss": SubstackRSSAdapter,
        "web_capture": WebCaptureAdapter,
        "fixture": FixtureAdapter,
    }
    if ingestion_mode in mode_map:
        return mode_map[ingestion_mode]()

    platform_fallback: dict[str, type[BaseQAAdapter]] = {
        "reddit": RedditJSONAdapter,
        "discord": DiscordAdapter,
        "substack": SubstackRSSAdapter,
        "quora": WebCaptureAdapter,
        "linkedin": WebCaptureAdapter,
        "facebook": WebCaptureAdapter,
    }
    adapter_cls = platform_fallback.get(platform.lower(), WebCaptureAdapter)
    return adapter_cls()
