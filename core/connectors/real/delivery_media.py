"""Real Media & Delivery connectors (YouTube Data API v3, Postiz, Telegram Bot)."""

from __future__ import annotations

from typing import Any

import httpx

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)


class YouTubeRealConnector(BaseConnector):
    service = "youtube"
    display_name = "YouTube Data API v3"
    category = "discovery"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        ok = bool(self.api_key)
        return ConnectorHealth(
            service=self.service,
            display_name=self.display_name,
            category=self.category,
            mode="real",
            healthy=ok,
            status="healthy" if ok else "missing_key",
            detail="YouTube Data API v3 configured." if ok else "YOUTUBE_API_KEY missing.",
            requires_env_vars=["YOUTUBE_API_KEY"],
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
        ok = bool(self.api_url and self.api_key)
        return ConnectorHealth(
            service=self.service,
            display_name=self.display_name,
            category=self.category,
            mode="real",
            healthy=ok,
            status="healthy" if ok else "missing_key",
            detail="Postiz API ready for YT/TikTok/IG/LinkedIn/X/FB." if ok else "POSTIZ_API_URL or POSTIZ_API_KEY missing.",
            requires_env_vars=["POSTIZ_API_URL", "POSTIZ_API_KEY"],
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
        ok = bool(self.bot_token and self.chat_id)
        return ConnectorHealth(
            service=self.service,
            display_name=self.display_name,
            category=self.category,
            mode="real",
            healthy=ok,
            status="healthy" if ok else "missing_key",
            detail="Telegram bot ready for mobile approvals & alerts." if ok else "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing.",
            requires_env_vars=["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"],
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[])

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        text = str(payload.get("text", "")).strip()
        approval_id = payload.get("approval_id")
        body: dict[str, Any] = {"chat_id": self.chat_id, "text": text}
        if approval_id:
            body["reply_markup"] = {
                "inline_keyboard": [
                    [
                        {"text": "Approve", "callback_data": f"approve:{approval_id}"},
                        {"text": "Reject", "callback_data": f"reject:{approval_id}"},
                    ]
                ]
            }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(f"https://api.telegram.org/bot{self.bot_token}/sendMessage", json=body)
                resp.raise_for_status()
                msg_id = str((resp.json().get("result") or {}).get("message_id", ""))
                return ConnectorSendResult(
                    service=self.service,
                    send_mode="api",
                    confirmed=bool(msg_id),
                    external_id=msg_id,
                    detail="Delivered approval/alert card to Telegram.",
                )
        except Exception as exc:  # noqa: BLE001
            return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error=str(exc))
