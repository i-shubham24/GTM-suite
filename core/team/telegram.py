"""Telegram per person (Sprint 2): signed approval buttons to each item's owner, callbacks, digests.

- Every L2 Inbox item goes to its owner's chat with signed Approve / Fix / Skip / Stop all buttons
  (``core.integrations.telegram_bot``). Communities items use the Communities flow's own payload.
- Callbacks are verified (signature bound to the chat, max age) and accepted only from a teammate's
  chat (and user id when set). Approve calls the same ``approve_inbox_item`` path as the dashboard.
- Practice Mode (no live Telegram connection): payloads are logged in ``telegram_messages`` and shown
  in Activity. Nothing leaves the computer.
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from core.db.models import InboxItemRecord, TelegramMessageLog, UserAccount
from core.integrations.telegram_bot import (
    ENV_BOT_TOKEN,
    ENV_CALLBACK_SECRET,
    TelegramSender,
    build_approval_message,
    parse_callback_update,
)
from core.models.scope import require_client_id
from core.team.service import list_teammates, owner_for_item, safe_zone, teammate_by_chat

# Same practice secret as the Communities flow, so practice buttons verify in both places.
PRACTICE_SECRET = "practice-only-secret-not-for-live-use"
FIX_TAG = "#ibf"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def callback_secret() -> tuple[str, bool]:
    """(secret, is_practice). Live buttons need TELEGRAM_CALLBACK_SECRET (16+ characters)."""
    env = os.environ.get(ENV_CALLBACK_SECRET, "").strip()
    if len(env) >= 16:
        return env, False
    return PRACTICE_SECRET, True


def _live_sender(db: Session, client_id: str) -> TelegramSender | None:
    """A real sender only when the client's Telegram connection is real AND passed its live test."""
    token = os.environ.get(ENV_BOT_TOKEN, "").strip()
    if not token or not client_id or client_id == "*":
        return None
    try:
        from core.connectors.registry import check_connection_health

        health = check_connection_health(db, client_id=client_id, service="telegram")
    except Exception:  # noqa: BLE001
        return None
    if not (health.mode == "real" and health.healthy):
        return None
    if callback_secret()[1]:
        return None  # never send live buttons signed with the public practice secret
    return TelegramSender(token)


def send_payload(
    db: Session,
    *,
    client_id: str,
    user: UserAccount | None,
    kind: str,
    payload: dict[str, Any],
    item_ref: str = "",
) -> TelegramMessageLog:
    """Send (live) or log (practice) one Bot API payload, always writing a telegram_messages row."""
    chat_id = str(payload.get("chat_id") or (user.telegram_chat_id if user else "") or "").strip()
    row = TelegramMessageLog(
        client_id=client_id or "*",
        user_id=user.id if user else None,
        chat_id=chat_id,
        kind=kind,
        item_ref=item_ref[:64],
        text_preview=re.sub(r"<[^>]+>", "", str(payload.get("text", "")))[:600],
        payload_json={**payload, "chat_id": chat_id} if chat_id else dict(payload),
        delivered_via="practice_log",
    )
    if not chat_id:
        row.delivered_via = "no_chat"
        row.error = "This teammate has no Telegram chat id yet (Settings -> Team)."
    else:
        sender = _live_sender(db, client_id)
        if sender is not None:
            res = sender.send_message(
                chat_id, str(payload.get("text", "")), reply_markup=payload.get("reply_markup"), parse_mode=payload.get("parse_mode", "HTML")
            )
            row.delivered_via = "telegram" if res.confirmed else "failed"
            row.error = res.error
    db.add(row)
    db.flush()
    return row


def send_text(db: Session, *, client_id: str, user: UserAccount | None, kind: str, text: str, item_ref: str = "") -> TelegramMessageLog:
    return send_payload(
        db, client_id=client_id, user=user, kind=kind, item_ref=item_ref,
        payload={"text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True},
    )


# ---------------------------------------------------------------- approvals to the owner


def approval_payload(db: Session, item: InboxItemRecord, chat_id: str | None) -> dict[str, Any]:
    secret, _ = callback_secret()
    if (item.pillar or "") == "communities":
        try:
            from pillars.communities.communities.telegram_flow import approval_message

            return approval_message(db, item.client_id, item.id, secret=secret, chat_id=chat_id or None)["payload"]
        except Exception:  # noqa: BLE001 - fall back to the generic card
            pass
    text = (item.edited_text or "").strip() or item.draft_text or ""
    reasons = [str(v.get("message", "")) for v in (item.violations_json or [])][:3]
    held = ((item.publish_result_json or {}).get("routing") or {}).get("held_because") or []
    return build_approval_message(
        item_id=f"ib.{item.id}",
        title=item.title or "Item to review",
        secret=secret,
        chat_id=chat_id or None,
        summary=text[:2500],
        pillar=(item.pillar or "").capitalize(),
        confidence=float(item.confidence or 0.0),
        reasons=reasons or [f"Waiting because: {h}" for h in held[:2]],
        link=item.source_url if (item.source_url or "").startswith("http") else "",
    )


def notify_owner_of_item(db: Session, item: InboxItemRecord) -> TelegramMessageLog | None:
    """Route one pending (L2) Inbox item to its owner's chat. Idempotent per item."""
    if item.decision != "pending":
        return None
    ref = f"ib.{item.id}"
    exists = db.scalars(
        select(TelegramMessageLog.id).where(TelegramMessageLog.item_ref == ref, TelegramMessageLog.kind == "approval")
    ).first()
    if exists is not None:
        return None
    owner = owner_for_item(db, item)
    if owner is None:
        return None
    payload = approval_payload(db, item, owner.telegram_chat_id or None)
    return send_payload(db, client_id=item.client_id, user=owner, kind="approval", payload=payload, item_ref=ref)


# ---------------------------------------------------------------- callbacks


def _allowed_ids(db: Session) -> set[int]:
    ids: set[int] = set()
    for u in db.scalars(select(UserAccount).where(UserAccount.team_role != "", UserAccount.active.is_(True))).all():
        if (u.telegram_user_id or "").strip().lstrip("-").isdigit():
            ids.add(int(u.telegram_user_id))
    return ids


def _redraft(db: Session, item: InboxItemRecord, note: str) -> InboxItemRecord:
    """Fix: re-run the writer with the teammate's note, save as an edit, re-check, back to pending."""
    from core.ai.runner import HelperRunner
    from core.db.models import FindRecord, OpportunityRecord
    from core.workflow.accuracy import evaluate_item
    from core.workflow.inbox_service import update_inbox_draft

    helper_for_task = {
        "inbound_reply": ("inbound_replier", "reply_text"),
        "proposal_writing": ("bid_writer", "proposal_text"),
        "cold_sequences": ("email_writer", "body_text"),
        "community_scanning": ("reply_writer", "reply_text"),
        "call_followups": ("", ""),
    }
    helper, key = helper_for_task.get(item.task_key or "", ("", ""))
    new_text = ""
    if helper:
        opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
        find = db.get(FindRecord, opp.find_id) if opp else None
        payload = dict((find.raw_json or {}) if find else {})
        payload.setdefault("title", item.title)
        payload.setdefault("body", item.context_preview)
        payload["fix_note"] = note
        try:
            out, _mode = HelperRunner(db, item.client_id).run(helper, payload, prefer_real=True)
            new_text = str(out.get(key) or "").strip()
        except Exception:  # noqa: BLE001
            new_text = ""
    if not new_text:
        new_text = (item.edited_text or "").strip() or item.draft_text
    update_inbox_draft(db, item.id, new_text, reviewer_notes=f"Fix note (Telegram): {note.strip()[:400]}")
    item = db.get(InboxItemRecord, item.id)
    evaluate_item(db, item, check_delivery=False)
    item.decision = "pending"
    db.flush()
    return item


def handle_update(db: Session, update: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """Handle a Telegram webhook update for generic Inbox items (callbacks and #ibf fix replies)."""
    message = update.get("message") if isinstance(update.get("message"), dict) else None
    if message is not None:
        reply_to = str(((message.get("reply_to_message") or {}).get("text")) or "")
        if re.search(r"#ctf\d+", reply_to):
            user = teammate_by_chat(db, (message.get("chat") or {}).get("id"))
            if user is None:
                return {"ok": False, "reason": "This chat is not a teammate's chat."}
            from pillars.content.studio import telegram as content_tg

            res = content_tg.handle_text_reply(
                db, str(message.get("text") or ""), reply_to, client_id=user.client_id or None, actor=f"telegram:{user.name}"
            )
            db.commit()
            return res
        m = re.search(rf"{FIX_TAG}(\d+)", reply_to)
        if not m:
            return {"ok": True, "ignored": True}
        user = teammate_by_chat(db, (message.get("chat") or {}).get("id"))
        if user is None:
            return {"ok": False, "reason": "This chat is not a teammate's chat."}
        item = db.get(InboxItemRecord, int(m.group(1)))
        if item is None:
            return {"ok": False, "reason": "Item not found."}
        item = _redraft(db, item, str(message.get("text") or ""))
        log = send_payload(
            db, client_id=item.client_id, user=user, kind="approval",
            payload=approval_payload(db, item, user.telegram_chat_id), item_ref=f"ib.{item.id}.fix",
        )
        db.commit()
        return {"ok": True, "action": "redrafted", "inbox_id": item.id, "telegram_log_id": log.id}

    secret, _practice = callback_secret()
    decision = parse_callback_update(update, secret, allowed_user_ids=None, now=now)
    if decision is None:
        return {"ok": True, "ignored": True}
    user = teammate_by_chat(db, decision.chat_id)
    if user is None:
        return {"ok": False, "rejected": True, "reason": "This chat is not a teammate's chat."}
    allowed = _allowed_ids(db)
    if (user.telegram_user_id or "").strip() and decision.user_id not in allowed:
        return {"ok": False, "rejected": True, "reason": "This Telegram user is not allowed to approve items."}
    if not decision.valid:
        return {"ok": False, "rejected": True, "reason": decision.reason}
    if decision.item_id.startswith("ct."):
        from pillars.content.studio import telegram as content_tg

        who = f"telegram:{(user.name or user.email)[:40]}"
        raw_cb = str(((update.get("callback_query") or {}).get("data")) or "")
        res = content_tg.handle_callback(db, raw_cb, chat_id=decision.chat_id, client_id=user.client_id or None, actor=who)
        cid = user.client_id or user.mailbox_client_id or "humble_solutions"
        if res.get("payload"):
            send_payload(db, client_id=cid, user=user, kind="approval", payload=res["payload"], item_ref=decision.item_id)
        db.commit()
        return {"ok": bool(res.get("ok")), "content": True, "answer": res.get("answer", "")}
    m = re.match(r"^ib\.(\d+)$", decision.item_id)
    if not m:
        return {"ok": False, "rejected": True, "reason": "Unknown button."}
    item = db.get(InboxItemRecord, int(m.group(1)))
    if item is None:
        return {"ok": False, "reason": "Item not found."}
    client_ids = {item.client_id}
    if user.client_id and user.client_id not in client_ids:
        return {"ok": False, "rejected": True, "reason": "This item belongs to a workspace you do not work in."}
    who = f"telegram:{(user.name or user.email)[:40]}"
    out: dict[str, Any] = {"ok": True, "action": decision.action, "inbox_id": item.id, "approval_id": item.id}

    if decision.action == "approve":
        from core.workflow.inbox_service import approve_inbox_item, to_ui_item_dict

        try:
            item = approve_inbox_item(db, item.id, publish_now=True, reviewed_by=who)
        except ValueError as exc:
            db.rollback()
            send_text(db, client_id=item.client_id, user=user, kind="answer", text=f"Not approved: {html.escape(str(exc))}", item_ref=f"ib.{item.id}")
            db.commit()
            return {"ok": False, "action": "approve", "inbox_id": item.id, "approval_id": item.id, "reason": str(exc)}
        out["status"] = to_ui_item_dict(item)["status"]
        answer = "Approved."
    elif decision.action == "fix":
        prompt = {
            "text": f"What should change? Reply to this message with a short note.\n<b>{html.escape(item.title[:150])}</b>\n{FIX_TAG}{item.id}",
            "parse_mode": "HTML",
            "reply_markup": {"force_reply": True, "input_field_placeholder": "For example: shorter, ask about their stack"},
        }
        send_payload(db, client_id=item.client_id, user=user, kind="prompt", payload=prompt, item_ref=f"ib.{item.id}")
        answer = "Send a note"
    elif decision.action == "skip":
        from core.workflow.inbox_service import reject_inbox_item

        reject_inbox_item(db, item.id, reason="Skipped in Telegram", reviewed_by=who)
        answer = "Skipped"
    elif decision.action == "stop_all":
        from core.workflow.accuracy import set_stop_all_sending

        set_stop_all_sending(db, active=True, reason="Stopped from a Telegram button", set_by=who)
        answer = "All sending stopped"
    else:
        return {"ok": False, "rejected": True, "reason": "Unknown action."}

    send_payload(
        db, client_id=item.client_id, user=user, kind="answer", item_ref=f"ib.{item.id}",
        payload={"method": "answerCallbackQuery", "callback_query_id": decision.callback_query_id, "text": answer},
    )
    db.commit()
    out["answer"] = answer
    return out


# ---------------------------------------------------------------- morning digest


def digest_text(user: UserAccount, tasks: list[dict[str, Any]]) -> str:
    first = (user.name or "there").split()[0]
    if not tasks:
        return f"Good morning {html.escape(first)}. Nothing is waiting on you today."
    lines = [f"<b>Good morning {html.escape(first)}. Your Today list ({len(tasks)}):</b>"]
    for i, t in enumerate(tasks[:15], start=1):
        lines.append(f"{i}. {html.escape(str(t.get('title', ''))[:140])}")
    return "\n".join(lines)


def send_morning_digests(db: Session, client_id: str, *, now: datetime | None = None, hour: int = 8, minute: int = 30) -> list[TelegramMessageLog]:
    """Send each teammate their Today list once per local day, at or after 08:30 in their time zone."""
    from core.team.today import personal_today

    cid = require_client_id(client_id)
    cur = now or _utcnow()
    if cur.tzinfo is None:
        cur = cur.replace(tzinfo=timezone.utc)
    sent: list[TelegramMessageLog] = []
    for user in list_teammates(db, cid):
        local = cur.astimezone(safe_zone(user.timezone))
        if (local.hour, local.minute) < (hour, minute):
            continue
        ref = f"digest:{cid}:{local.date().isoformat()}"
        already = db.scalars(
            select(TelegramMessageLog.id).where(
                TelegramMessageLog.user_id == user.id, TelegramMessageLog.kind == "digest", TelegramMessageLog.item_ref == ref
            )
        ).first()
        if already is not None:
            continue
        tasks = personal_today(db, cid, user_id=user.id)["tasks"]
        sent.append(send_text(db, client_id=cid, user=user, kind="digest", text=digest_text(user, tasks), item_ref=ref))
    db.flush()
    return sent


def list_telegram_log(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(
        select(TelegramMessageLog)
        .where(TelegramMessageLog.client_id.in_((cid, "*")))
        .order_by(desc(TelegramMessageLog.id))
        .limit(limit)
    ).all()
    names = {u.id: u.name for u in db.scalars(select(UserAccount)).all()}
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "user_name": names.get(r.user_id or -1, ""),
            "chat_id": r.chat_id,
            "kind": r.kind,
            "item_ref": r.item_ref,
            "text_preview": r.text_preview,
            "delivered_via": r.delivered_via,
            "error": r.error,
            "has_buttons": bool((r.payload_json or {}).get("reply_markup")),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
