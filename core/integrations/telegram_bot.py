"""Telegram approval buttons with signed callback data, plus a tiny sender.

Every L2 item gets four buttons: **Approve / Fix / Skip** and
**Stop all sending**. The button's ``callback_data`` carries the action, the
item id, an issue time and an HMAC signature, so a forged or replayed tap is
rejected. Telegram limits ``callback_data`` to 64 bytes, so the format is
compact::

    <action>:<item_id>:<issued_at base36>:<signature>
    action    a=approve f=fix s=skip x=stop_all
    signature first 12 chars of base64url(HMAC-SHA256(secret, payload|chat_id))

Binding the signature to the chat id means a button copied into another chat
does not verify. Keep the secret in ``TELEGRAM_CALLBACK_SECRET`` (≥ 16 chars);
the bot token in ``TELEGRAM_BOT_TOKEN``. Item ids may use ``A-Z a-z 0-9 _ -
.`` and be up to 40 characters (a UUID fits).

The pure functions (build / sign / verify / parse) have no side effects.
:class:`TelegramSender` posts to the Bot API only when called explicitly.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import re
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from core.integrations.types import DEFAULT_TIMEOUT_SECONDS, IntegrationError, IntegrationSendResult, redact

ApprovalAction = Literal["approve", "fix", "skip", "stop_all"]

ACTION_CODES: dict[str, str] = {"approve": "a", "fix": "f", "skip": "s", "stop_all": "x"}
CODE_ACTIONS: dict[str, str] = {code: action for action, code in ACTION_CODES.items()}
BUTTON_LABELS: dict[str, str] = {
    "approve": "✅ Approve",
    "fix": "✏️ Fix",
    "skip": "⏭ Skip",
    "stop_all": "🛑 Stop all sending",
}

ENV_BOT_TOKEN = "TELEGRAM_BOT_TOKEN"
ENV_CALLBACK_SECRET = "TELEGRAM_CALLBACK_SECRET"

CALLBACK_DATA_MAX_BYTES = 64
SIGNATURE_CHARS = 12
MAX_ITEM_ID_CHARS = 40
MIN_SECRET_CHARS = 16
DEFAULT_MAX_AGE_SECONDS = 7 * 24 * 3600
MESSAGE_MAX_CHARS = 4096
_ITEM_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


class TelegramSignatureError(ValueError):
    """Bad secret or item id when building buttons."""


def _to_b36(value: int) -> str:
    if value <= 0:
        return "0"
    out = ""
    while value:
        value, rem = divmod(value, 36)
        out = _B36[rem] + out
    return out


def _check_secret(secret: str | bytes) -> bytes:
    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    if len(key) < MIN_SECRET_CHARS:
        raise TelegramSignatureError(f"The callback secret must be at least {MIN_SECRET_CHARS} characters.")
    return key


def _signature(key: bytes, payload: str, chat_id: int | str | None) -> str:
    message = f"{payload}|{'' if chat_id is None else chat_id}".encode()
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")[:SIGNATURE_CHARS]


def sign_callback(
    action: ApprovalAction,
    item_id: str,
    secret: str | bytes,
    *,
    chat_id: int | str | None = None,
    now: float | None = None,
) -> str:
    """Return compact signed ``callback_data`` for one button."""
    key = _check_secret(secret)
    if action not in ACTION_CODES:
        raise TelegramSignatureError(f"Unknown action {action!r}.")
    if not _ITEM_ID_RE.match(item_id or ""):
        raise TelegramSignatureError(
            f"Item id must be 1-{MAX_ITEM_ID_CHARS} characters of letters, digits, '_', '-' or '.'."
        )
    issued = _to_b36(int(time.time() if now is None else now))
    payload = f"{ACTION_CODES[action]}:{item_id}:{issued}"
    data = f"{payload}:{_signature(key, payload, chat_id)}"
    if len(data.encode("utf-8")) > CALLBACK_DATA_MAX_BYTES:  # pragma: no cover - guarded by id length
        raise TelegramSignatureError("Callback data would exceed Telegram's 64-byte limit.")
    return data


class CallbackVerification(BaseModel):
    valid: bool
    action: str = ""
    item_id: str = ""
    issued_at: int = 0
    reason: str = ""


def verify_callback(
    data: str,
    secret: str | bytes,
    *,
    chat_id: int | str | None = None,
    max_age_seconds: int | None = DEFAULT_MAX_AGE_SECONDS,
    now: float | None = None,
) -> CallbackVerification:
    """Check a callback's signature, format and age. Never raises on bad input."""
    try:
        key = _check_secret(secret)
    except TelegramSignatureError as exc:
        return CallbackVerification(valid=False, reason=str(exc))
    parts = (data or "").split(":")
    if len(parts) != 4:
        return CallbackVerification(valid=False, reason="Button data is not in the expected format.")
    code, item_id, issued_b36, sig = parts
    action = CODE_ACTIONS.get(code, "")
    if not action or not _ITEM_ID_RE.match(item_id) or not re.fullmatch(r"[0-9a-z]{1,8}", issued_b36):
        return CallbackVerification(valid=False, reason="Button data is not in the expected format.")
    expected = _signature(key, f"{code}:{item_id}:{issued_b36}", chat_id)
    if not hmac.compare_digest(expected.encode(), sig.encode()):
        return CallbackVerification(valid=False, reason="Button signature does not match (forged or from another chat).")
    issued = int(issued_b36, 36)
    current = time.time() if now is None else now
    if max_age_seconds is not None and current - issued > max_age_seconds:
        return CallbackVerification(
            valid=False, action=action, item_id=item_id, issued_at=issued, reason="This button has expired."
        )
    if issued - current > 300:
        return CallbackVerification(valid=False, reason="Button issue time is in the future.")
    return CallbackVerification(valid=True, action=action, item_id=item_id, issued_at=issued)


def build_approval_keyboard(
    item_id: str,
    secret: str | bytes,
    *,
    chat_id: int | str | None = None,
    include_stop_all: bool = True,
    now: float | None = None,
) -> dict[str, Any]:
    """Inline keyboard: [Approve, Fix, Skip] and an optional [Stop all sending] row."""

    def button(action: ApprovalAction) -> dict[str, str]:
        return {
            "text": BUTTON_LABELS[action],
            "callback_data": sign_callback(action, item_id, secret, chat_id=chat_id, now=now),
        }

    rows = [[button("approve"), button("fix"), button("skip")]]
    if include_stop_all:
        rows.append([button("stop_all")])
    return {"inline_keyboard": rows}


def build_approval_message(
    *,
    item_id: str,
    title: str,
    secret: str | bytes,
    chat_id: int | str | None = None,
    summary: str = "",
    pillar: str = "",
    confidence: float | None = None,
    reasons: list[str] | None = None,
    link: str = "",
    include_stop_all: bool = True,
    now: float | None = None,
) -> dict[str, Any]:
    """Build a ``sendMessage`` payload (HTML, escaped, ≤ 4096 chars) with signed buttons."""
    lines = []
    header = f"<b>{html.escape(title.strip() or 'Item to review')}</b>"
    if pillar:
        header = f"[{html.escape(pillar)}] " + header
    lines.append(header)
    if confidence is not None:
        lines.append(f"Confidence: {round(max(0.0, min(1.0, confidence)) * 100)}%")
    if summary:
        lines.append("")
        lines.append(html.escape(summary.strip()))
    if reasons:
        lines.append("")
        lines.extend(f"• {html.escape(r)}" for r in reasons[:5])
    if link and re.match(r"^https?://", link):
        lines.append("")
        lines.append(f'<a href="{html.escape(link, quote=True)}">Open</a>')
    text = "\n".join(lines)
    if len(text) > MESSAGE_MAX_CHARS:
        # Cut the escaped summary rather than risk breaking a tag at the end.
        text = header + "\n\n" + html.escape(summary.strip())[: MESSAGE_MAX_CHARS - len(header) - 10] + "…"
    payload: dict[str, Any] = {
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": build_approval_keyboard(
            item_id, secret, chat_id=chat_id, include_stop_all=include_stop_all, now=now
        ),
    }
    if chat_id is not None:
        payload["chat_id"] = chat_id
    return payload


class ApprovalDecision(BaseModel):
    valid: bool
    action: str = ""
    item_id: str = ""
    reason: str = ""
    callback_query_id: str = ""
    chat_id: int | None = None
    message_id: int | None = None
    user_id: int | None = None
    username: str = ""


def parse_callback_update(
    update: dict[str, Any],
    secret: str | bytes,
    *,
    allowed_user_ids: set[int] | list[int] | None = None,
    bind_to_chat: bool = True,
    max_age_seconds: int | None = DEFAULT_MAX_AGE_SECONDS,
    now: float | None = None,
) -> ApprovalDecision | None:
    """Turn a Telegram webhook update into a decision. ``None`` if it isn't a button tap.

    When ``allowed_user_ids`` is given, taps from anyone else are rejected.
    """
    query = update.get("callback_query") if isinstance(update, dict) else None
    if not isinstance(query, dict):
        return None
    message = query.get("message") or {}
    chat = message.get("chat") or {}
    sender = query.get("from") or {}
    chat_id = chat.get("id")
    decision = ApprovalDecision(
        valid=False,
        callback_query_id=str(query.get("id", "")),
        chat_id=chat_id if isinstance(chat_id, int) else None,
        message_id=message.get("message_id") if isinstance(message.get("message_id"), int) else None,
        user_id=sender.get("id") if isinstance(sender.get("id"), int) else None,
        username=str(sender.get("username", "")),
    )
    if allowed_user_ids is not None and decision.user_id not in set(allowed_user_ids):
        decision.reason = "This Telegram user is not allowed to approve items."
        return decision
    check = verify_callback(
        str(query.get("data", "")),
        secret,
        chat_id=chat_id if bind_to_chat else None,
        max_age_seconds=max_age_seconds,
        now=now,
    )
    decision.valid = check.valid
    decision.action = check.action
    decision.item_id = check.item_id
    decision.reason = check.reason
    return decision


class TelegramSender:
    """Minimal Bot API caller. Only acts when a method is called explicitly."""

    def __init__(self, bot_token: str, *, http: httpx.Client | None = None, api_base: str = "https://api.telegram.org") -> None:
        if not bot_token:
            raise IntegrationError("Telegram bot token is missing (set TELEGRAM_BOT_TOKEN).")
        self._token = bot_token
        self._http = http
        self._api_base = api_base.rstrip("/")

    @classmethod
    def from_env(cls, *, http: httpx.Client | None = None) -> TelegramSender | None:
        token = os.environ.get(ENV_BOT_TOKEN, "")
        return cls(token, http=http) if token else None

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
        return self._http

    def _call(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self._api_base}/bot{self._token}/{method}"
        try:
            resp = self._client().post(url, json=payload, timeout=DEFAULT_TIMEOUT_SECONDS)
        except httpx.HTTPError as exc:
            raise IntegrationError(f"Could not reach Telegram: {redact(str(exc))}") from exc
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400 or not data.get("ok"):
            description = redact(str(data.get("description") or f"HTTP {resp.status_code}"))
            raise IntegrationError(f"Telegram {method} failed: {description}", status_code=resp.status_code)
        result = data.get("result")
        return result if isinstance(result, dict) else {"result": result}

    def send_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str | None = "HTML",
    ) -> IntegrationSendResult:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text[:MESSAGE_MAX_CHARS], "disable_web_page_preview": True}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            result = self._call("sendMessage", payload)
        except IntegrationError as exc:
            return IntegrationSendResult(service="telegram", send_mode="not_sent", error=str(exc))
        return IntegrationSendResult(
            service="telegram",
            send_mode="api",
            confirmed=True,
            external_id=str(result.get("message_id", "")),
            detail="Telegram message delivered.",
        )

    def send_approval(self, payload: dict[str, Any]) -> IntegrationSendResult:
        """Send a payload built by :func:`build_approval_message` (needs ``chat_id``)."""
        if "chat_id" not in payload:
            return IntegrationSendResult(service="telegram", send_mode="not_sent", error="chat_id is required.")
        return self.send_message(
            payload["chat_id"], payload["text"], reply_markup=payload.get("reply_markup"), parse_mode=payload.get("parse_mode")
        )

    def answer_callback_query(self, callback_query_id: str, text: str = "", *, show_alert: bool = False) -> bool:
        self._call("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text[:200], "show_alert": show_alert})
        return True

    def clear_buttons(self, chat_id: int | str, message_id: int) -> bool:
        """Remove the inline keyboard after a decision so it can't be tapped twice."""
        self._call("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
        return True
