"""Real Media & Delivery connectors (YouTube Data API v3, Postiz, Telegram Bot)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)
from core.connectors.live_health import probe


class YouTubeRealConnector(BaseConnector):
    service = "youtube"
    display_name = "YouTube Data API v3"
    category = "discovery"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        env = ["YOUTUBE_API_KEY"]
        if not self.api_key:
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="YOUTUBE_API_KEY missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://www.googleapis.com/youtube/v3/videos",
            params={"part": "id", "chart": "mostPopular", "maxResults": 1, "key": self.api_key},
            success_detail="YouTube key verified with a 1-unit live call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        query = str(p.get("query", "shopify agency speed optimization")).strip()
        limit = int(p.get("limit", 10))
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                s_resp = client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={"part": "snippet", "q": query, "type": "video", "maxResults": min(20, limit), "key": self.api_key},
                )
                s_resp.raise_for_status()
                video_ids = [item["id"]["videoId"] for item in s_resp.json().get("items", []) if item.get("id", {}).get("videoId")]
                if video_ids:
                    v_resp = client.get(
                        "https://www.googleapis.com/youtube/v3/videos",
                        params={"part": "snippet,statistics", "id": ",".join(video_ids), "key": self.api_key},
                    )
                    v_resp.raise_for_status()
                    videos = [
                        {
                            "video_id": v["id"],
                            "title": v["snippet"]["title"],
                            "url": f"https://www.youtube.com/watch?v={v['id']}",
                            "views": int(v.get("statistics", {}).get("viewCount", 0)),
                        }
                        for v in v_resp.json().get("items", [])
                    ]
                    items.append({"profile_handle": f"Search: {query}", "platform": "youtube", "videos": videos})
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"YouTube API error: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error="Publish videos via Postiz.")


class PostizRealConnector(BaseConnector):
    service = "postiz"
    display_name = "Postiz Social Scheduler"
    category = "delivery"

    def __init__(self, api_url: str, api_key: str) -> None:
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        env = ["POSTIZ_API_URL", "POSTIZ_API_KEY"]
        if not (self.api_url and self.api_key):
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="POSTIZ_API_URL or POSTIZ_API_KEY missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url=f"{self.api_url}/public/v1/integrations", headers={"Authorization": self.api_key},
            success_detail="Postiz key verified with a live call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[])

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        try:
            with httpx.Client(timeout=15.0, headers={"Authorization": f"Bearer {self.api_key}"}) as client:
                resp = client.post(f"{self.api_url}/public/v1/posts", json={"client_id": client_id, **payload})
                resp.raise_for_status()
                body = resp.json() if "json" in resp.headers.get("content-type", "") else {}
                post_id = str(body.get("id") or body.get("postId") or "")
                post_url = str(body.get("releaseURL") or body.get("url") or "")
                confirmed = bool(post_id or post_url)
                return ConnectorSendResult(
                    service=self.service,
                    send_mode="api" if confirmed else "manual",
                    confirmed=confirmed,
                    external_id=post_id,
                    live_url=post_url,
                    detail="Confirmed scheduled/published via Postiz public API." if confirmed else "Postiz returned no release ID.",
                )
        except Exception as exc:  # noqa: BLE001
            return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error=str(exc))


class TelegramRealConnector(BaseConnector):
    service = "telegram"
    display_name = "Telegram Bot"
    category = "delivery"

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id

    def health(self) -> ConnectorHealth:
        env = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
        if not (self.bot_token and self.chat_id):
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url=f"https://api.telegram.org/bot{self.bot_token}/getMe",
            ok=lambda r: r.status_code < 300 and bool((r.json() or {}).get("ok")),
            success_detail="Telegram bot verified with getMe.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[])

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        """Send through core.integrations.telegram_bot. Approval buttons are always signed (never plain ids).

        ``payload`` may carry a ready Bot API payload (``telegram_payload`` with chat_id/text/reply_markup),
        or plain ``text`` (+ optional ``approval_id`` and ``chat_id``).
        """
        from core.integrations.telegram_bot import TelegramSender, build_approval_message

        sender = TelegramSender(self.bot_token)
        ready = payload.get("telegram_payload")
        if isinstance(ready, dict) and ready.get("text"):
            body = dict(ready)
            body.setdefault("chat_id", payload.get("chat_id") or self.chat_id)
        else:
            text = str(payload.get("text", "")).strip()
            chat_id = payload.get("chat_id") or self.chat_id
            approval_id = payload.get("approval_id")
            secret = os.environ.get("TELEGRAM_CALLBACK_SECRET", "").strip()
            if approval_id and len(secret) >= 16:
                body = build_approval_message(
                    item_id=f"ib.{approval_id}", title=str(payload.get("title") or "Item to review"), secret=secret,
                    chat_id=chat_id, summary=text,
                )
            else:
                body = {"chat_id": chat_id, "text": text, "parse_mode": None}
        res = sender.send_message(body["chat_id"], str(body.get("text", "")), reply_markup=body.get("reply_markup"), parse_mode=body.get("parse_mode"))
        return ConnectorSendResult(
            service=self.service,
            send_mode=res.send_mode,
            confirmed=res.confirmed,
            external_id=res.external_id,
            detail=res.detail,
            error=res.error,
        )
