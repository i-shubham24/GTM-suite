"""Outbound operator & partner notifications via Telegram, Slack, or n8n."""

from __future__ import annotations

from typing import Any

import httpx

from core.config import get_settings


def send_operator_alert(title: str, body: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dispatch pre-call briefs or commission payout alerts to configured channels."""
    settings = get_settings()
    message = f"*{title}*\n{body}"
    sent_to: list[str] = []

    if settings.telegram_bot_token and settings.telegram_chat_id:
        try:
            url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    url,
                    json={"chat_id": settings.telegram_chat_id, "text": message, "parse_mode": "Markdown"},
                )
                if resp.is_success:
                    sent_to.append("telegram")
        except Exception:
            pass

    if settings.slack_webhook_url:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(settings.slack_webhook_url, json={"text": message})
                if resp.is_success:
                    sent_to.append("slack")
        except Exception:
            pass

    if settings.n8n_webhook_url:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    settings.n8n_webhook_url,
                    json={"event": "operator_alert", "title": title, "body": body, "metadata": metadata or {}},
                )
                if resp.is_success:
                    sent_to.append("n8n")
        except Exception:
            pass

    return {"sent_to": sent_to, "preview": message}
