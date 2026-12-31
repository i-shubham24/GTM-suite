"""Telegram approval flow for Communities drafts (payload builders + callback handling; never posts).

Flow:
1. Draft ready -> approval message with signed buttons [Approve, Fix, Skip] (+ Stop all sending).
2. Approve -> bot replies with the copy-ready reply in a <pre> block, an "Open thread" URL button and a
   signed "Mark posted" button. Approving never posts anything; the human posts from their account.
3. Mark posted -> bot asks for the live comment link (force reply, tagged ``#cmp<id>``); the reply text
   is passed to ``handle_text_reply`` which records the manual Send.
4. Fix -> bot asks for a short note (force reply, tagged ``#cmf<id>``); the note redrafts the reply and a
   fresh approval message is returned.
5. Skip -> item rejected with reason "Skipped in Telegram".

Item ids: ``cm.<inbox_id>`` for the approval buttons, ``cmp.<inbox_id>`` for the Mark posted button
(signed with the existing "approve" action code, so the core signing format is unchanged).
"""

from __future__ import annotations

import html
import os
import re
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import InboxItemRecord
from core.integrations.telegram_bot import (
    ENV_CALLBACK_SECRET,
    build_approval_message,
    sign_callback,
    verify_callback,
)
from pillars.communities.communities.common import PILLAR
from pillars.communities.communities.replies import (
    _item_and_parts,
    approve_reply,
    copy_payload,
    draft_for_opportunity,
    mark_posted,
    skip_reply,
)
from pillars.communities.communities.urls import platform_label

PRACTICE_SECRET = "practice-only-secret-not-for-live-use"
MARK_POSTED_TAG = "#cmp"
FIX_TAG = "#cmf"


def resolve_secret(secret: str | None = None) -> tuple[str, bool]:
    """Return (secret, is_practice). Practice secret is only for previews; live buttons need the env secret."""
    if secret:
        return secret, False
    env = os.environ.get(ENV_CALLBACK_SECRET, "").strip()
    if len(env) >= 16:
        return env, False
    return PRACTICE_SECRET, True


def approval_message(db: Session, client_id: str, inbox_id: int, *, secret: str | None = None, chat_id: int | str | None = None) -> dict[str, Any]:
    item, opp, find = _item_and_parts(db, client_id, inbox_id)
    key, practice = resolve_secret(secret)
    text = (item.edited_text or "").strip() or item.draft_text
    where = platform_label(find.platform) + (f" {(find.raw_json or {}).get('community')}" if (find.raw_json or {}).get("community") else "")
    reasons = [v.get("message", "") for v in (item.violations_json or [])][:3] or list(opp.reasons_json or [])[:3]
    payload = build_approval_message(
        item_id=f"cm.{item.id}",
        title=f"Reply ready ({where}, score {opp.score}/10): {find.title[:120]}",
        secret=key,
        chat_id=chat_id,
        summary=text[:2500],
        pillar="Communities",
        confidence=float(item.confidence or 0.0),
        reasons=reasons,
        link=find.url,
        include_stop_all=True,
    )
    return {"payload": payload, "practice_secret": practice, "item_id": f"cm.{item.id}"}


def approved_message(db: Session, client_id: str, inbox_id: int, *, secret: str | None = None, chat_id: int | str | None = None) -> dict[str, Any]:
    cp = copy_payload(db, client_id, inbox_id, copied_by="telegram")
    key, practice = resolve_secret(secret)
    lines = [
        f"<b>Approved. Post it yourself on {html.escape(cp['platform_label'])}.</b>",
        "Tap and hold the text below to copy it:",
        f"<pre>{html.escape(cp['reply_text'])}</pre>",
    ]
    if cp["stopped_reason"]:
        lines.insert(1, html.escape(cp["stopped_reason"]))
    if cp["warnings"]:
        lines.append("Note: " + html.escape(cp["warnings"][0]))
    lines.append("After posting, tap Mark posted and paste the link to your comment.")
    rows: list[list[dict[str, str]]] = []
    if cp["thread_url"] and re.match(r"^https?://", cp["thread_url"]):
        rows.append([{"text": "Open thread", "url": cp["thread_url"]}])
    rows.append([{"text": "📌 Mark posted", "callback_data": sign_callback("approve", f"cmp.{inbox_id}", key, chat_id=chat_id)}])
    payload: dict[str, Any] = {"text": "\n".join(lines)[:4096], "parse_mode": "HTML", "disable_web_page_preview": True, "reply_markup": {"inline_keyboard": rows}}
    if chat_id is not None:
        payload["chat_id"] = chat_id
    return {"payload": payload, "practice_secret": practice}


def _force_reply(text: str, chat_id: int | str | None, placeholder: str) -> dict[str, Any]:
    payload: dict[str, Any] = {"text": text, "parse_mode": "HTML", "reply_markup": {"force_reply": True, "input_field_placeholder": placeholder}}
    if chat_id is not None:
        payload["chat_id"] = chat_id
    return payload


def _client_for_item(db: Session, inbox_id: int, client_id: str | None) -> str:
    item = db.get(InboxItemRecord, inbox_id)
    if item is None or (item.pillar or "") != PILLAR:
        raise KeyError("This Communities item no longer exists.")
    if client_id and item.client_id != client_id:
        raise PermissionError("This item belongs to another client.")
    return item.client_id


def handle_callback(
    db: Session,
    data: str,
    *,
    secret: str | None = None,
    chat_id: int | str | None = None,
    client_id: str | None = None,
    actor: str = "telegram",
) -> dict[str, Any]:
    """Verify a button tap and return what the bot should send next. Commits nothing; caller commits."""
    key, _practice = resolve_secret(secret)
    ver = verify_callback(data, key, chat_id=chat_id)
    if not ver.valid:
        return {"ok": False, "answer": ver.reason or "Button not valid.", "payload": None}
    item_id = ver.item_id
    m = re.match(r"^(cm|cmp)\.(\d+)$", item_id)
    if not m:
        return {"ok": False, "answer": "Not a Communities button.", "payload": None}
    kind, inbox_id = m.group(1), int(m.group(2))
    cid = _client_for_item(db, inbox_id, client_id)
    _item, _opp, find = _item_and_parts(db, cid, inbox_id)

    if kind == "cmp":
        text = f"Paste the link to your live comment for:\n<b>{html.escape(find.title[:150])}</b>\n{MARK_POSTED_TAG}{inbox_id}"
        return {"ok": True, "answer": "Paste your comment link", "payload": _force_reply(text, chat_id, "https://...")}
    if ver.action == "approve":
        approve_reply(db, cid, inbox_id, by=actor)
        return {"ok": True, "answer": "Approved. Copy and post it.", "payload": approved_message(db, cid, inbox_id, secret=key, chat_id=chat_id)["payload"]}
    if ver.action == "fix":
        text = f"What should change in this reply? Send a short note.\n<b>{html.escape(find.title[:150])}</b>\n{FIX_TAG}{inbox_id}"
        return {"ok": True, "answer": "Send a note", "payload": _force_reply(text, chat_id, "For example: shorter, mention backups first")}
    if ver.action == "skip":
        skip_reply(db, cid, inbox_id, reason="Skipped in Telegram", by=actor)
        return {"ok": True, "answer": "Skipped", "payload": None}
    if ver.action == "stop_all":
        from core.workflow.accuracy import set_stop_all_sending

        set_stop_all_sending(db, active=True, reason="Stopped from a Communities Telegram message", set_by=actor)
        return {"ok": True, "answer": "All sending stopped", "payload": None}
    return {"ok": False, "answer": "Unknown action.", "payload": None}


def handle_text_reply(
    db: Session,
    text: str,
    reply_to_text: str,
    *,
    secret: str | None = None,
    chat_id: int | str | None = None,
    client_id: str | None = None,
    actor: str = "telegram",
) -> dict[str, Any]:
    """Handle the user's reply to a force-reply prompt (#cmp = live link, #cmf = fix note)."""
    m = re.search(r"#(cmp|cmf)(\d+)", reply_to_text or "")
    if not m:
        return {"ok": False, "message": "Not a Communities prompt."}
    kind, inbox_id = m.group(1), int(m.group(2))
    cid = _client_for_item(db, inbox_id, client_id)
    if kind == "cmp":
        url_m = re.search(r"https?://\S+", text or "")
        if not url_m:
            return {"ok": False, "message": "That is not a link. Paste the full link to your comment."}
        try:
            res = mark_posted(db, cid, inbox_id, url_m.group(0), posted_by=actor)
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        return {"ok": True, "message": "Marked as posted. I will check for replies in 24 and 72 hours.", "result": res}
    item = draft_for_opportunity(db, cid, _item_and_parts(db, cid, inbox_id)[1].id, note=text or "")
    msg = approval_message(db, cid, item.id, secret=secret, chat_id=chat_id)
    return {"ok": True, "message": "Redrafted with your note.", "payload": msg["payload"]}
