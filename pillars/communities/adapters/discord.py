"""Discord channel reader and bot reply adapter for opted-in communities."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from core.config import get_settings
from core.db.models import InboxItemRecord, QASource
from pillars.communities.adapters.base import BaseQAAdapter, IngestedPost


class DiscordAdapter(BaseQAAdapter):
    """Fetches messages and replies via Discord REST v10 when `DISCORD_BOT_TOKEN` is set."""

    API_BASE = "https://discord.com/api/v10"

    def fetch(self, source: QASource) -> list[IngestedPost]:
        settings = get_settings()
        channel_id = source.source_key.strip()
        if not settings.has_discord_creds:
            raise RuntimeError("DISCORD_BOT_TOKEN is not configured.")
        if not channel_id or channel_id == "000000000000000000":
            raise RuntimeError("Replace placeholder Discord channel ID before polling.")

        cfg = source.config_json or {}
        limit = min(int(cfg.get("limit", 15)), 50)
        headers = {"Authorization": f"Bot {settings.discord_bot_token}"}
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(f"{self.API_BASE}/channels/{channel_id}/messages?limit={limit}", headers=headers)
            resp.raise_for_status()
            messages = resp.json()

        posts: list[IngestedPost] = []
        for msg in messages:
            author_obj = msg.get("author", {})
            if author_obj.get("bot"):
                continue
            content = str(msg.get("content", "")).strip()
            if len(content) < 20:
                continue
            msg_id = str(msg.get("id", ""))
            guild_id = str(cfg.get("guild_id", "@me"))
            posts.append(
                IngestedPost(
                    external_id=f"discord_{channel_id}_{msg_id}",
                    platform="discord",
                    url=f"https://discord.com/channels/{guild_id}/{channel_id}/{msg_id}",
                    author=str(author_obj.get("username", "member")),
                    title=content[:96],
                    body=content,
                    channel_label=source.display_name,
                    discovered_at=datetime.now(timezone.utc),
                    raw_payload={"channel_id": channel_id, "message_id": msg_id},
                )
            )
        return posts

    def publish(self, item: InboxItemRecord, text: str) -> dict[str, Any]:
        settings = get_settings()
        if not settings.has_discord_creds:
            return {
                "published": False,
                "copy_ready": True,
                "mode": "copy_ready",
                "detail": "DISCORD_BOT_TOKEN not configured; draft ready to copy & paste.",
            }
        parts = item.source_ref.split(":")
        # Expected source_ref for live discord items: discord:<channel_id>:<message_id>
        if len(parts) != 3:
            return {
                "published": False,
                "copy_ready": True,
                "mode": "copy_ready",
                "detail": "No Discord channel/message ID bound; saved as copy_ready.",
            }
        _, channel_id, message_id = parts
        headers = {"Authorization": f"Bot {settings.discord_bot_token}"}
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    f"{self.API_BASE}/channels/{channel_id}/messages",
                    headers=headers,
                    json={"content": text, "message_reference": {"message_id": message_id}},
                )
                resp.raise_for_status()
                return {
                    "published": True,
                    "copy_ready": False,
                    "mode": "discord_bot",
                    "detail": "Replied in Discord channel via bot token.",
                }
        except Exception as exc:  # noqa: BLE001
            return {
                "published": False,
                "copy_ready": True,
                "mode": "discord_error_fallback",
                "detail": f"Discord post failed ({exc}); preserved as copy_ready.",
            }
