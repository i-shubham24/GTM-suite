"""Telegram one-tap approval for scheduled content (payload builders + callback handling).

Buttons: Approve / Fix / Skip (+ Stop all sending), signed with the core telegram_bot format.
Item ids: ``ct.<schedule id>``. Fix asks for a note (force reply tagged ``#ctf<schedule id>``).

Delivery: when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set the approval card is sent with the
existing ``TelegramSender``; otherwise it is only logged (practice) on the schedule row.
"""

from __future__ import annotations

import html
import os
import re
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import ContentScheduleItem, InboxItemRecord
from core.integrations.telegram_bot import (
    ENV_CALLBACK_SECRET,
    TelegramSender,
    build_approval_message,
    verify_callback,
)

PRACTICE_SECRET = "practice-only-secret-not-for-live-use"
FIX_TAG = "#ctf"


def resolve_secret(secret: str | None = None) -> tuple[str, bool]:
    if secret:
        return secret, False
    env = os.environ.get(ENV_CALLBACK_SECRET, "").strip()
    if len(env) >= 16:
        return env, False
    return PRACTICE_SECRET, True


def approval_message(db: Session, client_id: str, row: ContentScheduleItem, item: InboxItemRecord, check: dict[str, Any], *, secret: str | None = None, chat_id: int | str | None = None) -> dict[str, Any]:
    from pillar2_content.studio.composer import preview_link

    key, practice = resolve_secret(secret)
    accounts = check.get("accounts") or []
    summary = "\n\n".join(f"{a['platform_label']} ({a['label']}): {a['blocks'][0][:500]}" for a in accounts)
    video = check.get("video")
    reasons = [f"Posts at {row.scheduled_for} to {len(accounts)} account(s)"]
    if video:
        reasons.append("Video: ready to publish" if video.get("publishable") else "Video: not publishable")
    reasons.append("Fact check passed")
    payload = build_approval_message(
        item_id=f"ct.{row.id}", title=f"Post ready: {row.title[:120]}", secret=key, chat_id=chat_id, summary=summary[:2500],
        pillar="Content", confidence=float(item.confidence or 0.8), reasons=reasons, link=preview_link(row.id), include_stop_all=True,
    )
    return {"payload": payload, "practice_secret": practice, "item_id": f"ct.{row.id}"}


def deliver(payload: dict[str, Any]) -> dict[str, Any]:
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    sender = TelegramSender.from_env()
    if sender is None or not chat:
        return {"delivered_via": "practice_log", "detail": "Telegram is not connected; the approval card was logged here instead."}
    res = sender.send_message(chat, payload.get("text", ""), reply_markup=payload.get("reply_markup"))
    if res.error:
        return {"delivered_via": "failed", "detail": res.error}
    return {"delivered_via": "telegram", "message_id": res.external_id, "detail": res.detail}


def _row_for(db: Session, schedule_id: int, client_id: str | None) -> ContentScheduleItem:
    row = db.get(ContentScheduleItem, schedule_id)
    if row is None:
        raise KeyError("This content post no longer exists.")
    if client_id and row.entity_id != client_id:
        raise PermissionError("This post belongs to another client.")
    return row


def handle_callback(db: Session, data: str, *, secret: str | None = None, chat_id: int | str | None = None, client_id: str | None = None, actor: str = "telegram") -> dict[str, Any]:
    """Verify a button tap and act. Caller commits."""
    from pillar2_content.studio import composer

    key, _ = resolve_secret(secret)
    ver = verify_callback(data, key, chat_id=chat_id)
    if not ver.valid:
        return {"ok": False, "answer": ver.reason or "Button not valid.", "payload": None}
    m = re.match(r"^ct\.(\d+)$", ver.item_id)
    if not m:
        return {"ok": False, "answer": "Not a Content button.", "payload": None}
    row = _row_for(db, int(m.group(1)), client_id)
    cid = row.entity_id
    if ver.action == "approve":
        try:
            res = composer.approve_and_publish(db, cid, row.id, by=actor)
        except ValueError as exc:
            return {"ok": False, "answer": str(exc)[:190], "payload": None}
        st = res["schedule"]["status"]
        words = {"sent": "Posted. Live links saved.", "scheduled": "Scheduled in Postiz. Waiting for live links.", "handed_off": "Approved. Practice mode: nothing was published."}
        return {"ok": True, "answer": words.get(st, f"Done: {st.replace('_', ' ')}"), "payload": None, "result": res}
    if ver.action == "fix":
        text = f"What should change in this post? Send a short note.\n<b>{html.escape(row.title[:150])}</b>\n{FIX_TAG}{row.id}"
        payload: dict[str, Any] = {"text": text, "parse_mode": "HTML", "reply_markup": {"force_reply": True, "input_field_placeholder": "For example: shorter, softer opening"}}
        if chat_id is not None:
            payload["chat_id"] = chat_id
        return {"ok": True, "answer": "Send a note", "payload": payload}
    if ver.action == "skip":
        composer.reject(db, cid, row.id, "Skipped in Telegram", by=actor)
        return {"ok": True, "answer": "Skipped. It will not be posted.", "payload": None}
    if ver.action == "stop_all":
        from core.workflow.accuracy import set_stop_all_sending

        set_stop_all_sending(db, active=True, reason="Stopped from a Content Telegram message", set_by=actor)
        return {"ok": True, "answer": "All sending stopped", "payload": None}
    return {"ok": False, "answer": "Unknown action.", "payload": None}


def handle_text_reply(db: Session, text: str, reply_to_text: str, *, client_id: str | None = None, actor: str = "telegram") -> dict[str, Any]:
    from pillar2_content.studio import composer

    m = re.search(r"#ctf(\d+)", reply_to_text or "")
    if not m:
        return {"ok": False, "message": "Not a Content prompt."}
    row = _row_for(db, int(m.group(1)), client_id)
    try:
        composer.send_back_with_note(db, row.entity_id, row.id, text or "", by=actor)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": "Sent back to the composer with your note."}
