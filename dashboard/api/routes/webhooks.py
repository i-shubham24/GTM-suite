"""Inbound webhooks: Cal.com bookings, Outbound Reply Sorter, and Telegram mobile approvals."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.crm.webhooks import process_calcom_booking, verify_calcom_signature
from core.db.connection import get_db
from core.db.models import CRMDeal, SuppressionEntry
from core.models.scope import scoped_select

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


class OutboundReplyWebhookIn(BaseModel):
    client_id: str = "assignxperts"
    sender_email: str
    company_name: str = ""
    reply_text: str
    source_detail: str = "Outbound Sequence"


@router.post("/calcom")
async def calcom_booking_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    raw_body = await request.body()
    sig = request.headers.get("X-Cal-Signature-256")
    if not verify_calcom_signature(raw_body, sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Cal.com webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    # A signed webhook is the live proof that the Cal.com connection works.
    from datetime import datetime, timezone

    from core.db.models import ConnectionRecord

    for row in db.query(ConnectionRecord).filter(ConnectionRecord.service == "calcom", ConnectionRecord.mode == "real").all():
        row.last_live_ok_at = datetime.now(timezone.utc)
        row.last_checked_at = row.last_live_ok_at
        row.health_status = "healthy"
        row.health_detail = "Signed Cal.com webhook received."
    db.flush()

    result = process_calcom_booking(db, payload)
    deal = result.get("deal")
    inbound: dict[str, Any] = {}
    if deal is not None and not result.get("cancelled"):
        try:
            from core.inbound.calls import on_calcom_booking

            inbound = on_calcom_booking(db, deal, payload)
        except Exception as exc:  # noqa: BLE001 - the booking itself is already saved
            db.rollback()
            inbound = {"error": str(exc)[:200]}
    if deal is None:
        return {
            "received": True,
            "ignored": result.get("ignored", False),
            "cancelled": result.get("cancelled", False),
            "reason": result.get("reason", "No active deal created"),
        }
    return {
        "received": True,
        "deal_id": deal.id,
        "company_entity": deal.company_entity,
        "source_pillar": deal.source_pillar,
        "partner_id": deal.partner_id,
        "stage": deal.stage,
        "pre_call_brief": deal.pre_call_brief,
        "crm_sync": result["crm_sync"],
        "alert": result["alert"],
        "inbound": inbound,
    }


@router.post("/outbound-reply")
def outbound_reply_webhook(payload: OutboundReplyWebhookIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Classify an outbound email reply and enforce instant unsubscribe suppression or CRM deal promotion."""
    runner = HelperRunner(db, payload.client_id)
    sorted_res, ai_mode = runner.run(
        "reply_sorter",
        {"reply_text": payload.reply_text, "company_name": payload.company_name},
        prefer_real=True,
    )
    category = str(sorted_res.get("category", "later"))
    suppressed = False
    deal_id: int | None = None

    clean_email = payload.sender_email.strip().lower()
    if category == "unsubscribe" or sorted_res.get("suppress_immediately"):
        exists = db.scalars(
            scoped_select(SuppressionEntry, payload.client_id, SuppressionEntry.email == clean_email)
        ).first()
        if exists is None:
            db.add(
                SuppressionEntry(
                    client_id=payload.client_id,
                    email=clean_email,
                    reason="unsubscribe",
                    source_detail=payload.source_detail,
                )
            )
            suppressed = True
        db.commit()
    elif category == "interested":
        deal = CRMDeal(
            entity_id=payload.client_id,
            company_entity="AssignXperts (AssignX)" if "assign" in payload.client_id else "Humble Solutions",
            source_pillar="Pillar 4",
            source_detail=payload.source_detail,
            company_name=payload.company_name or clean_email.split("@")[-1],
            contact_email=clean_email,
            stage="Replied",
            notes=f"Positive reply sorted by AI: {payload.reply_text[:300]}",
        )
        db.add(deal)
        db.commit()
        db.refresh(deal)
        deal_id = deal.id

    return {
        "received": True,
        "client_id": payload.client_id,
        "category": category,
        "ai_mode": ai_mode,
        "suppressed": suppressed,
        "deal_id": deal_id,
    }


@router.post("/telegram")
async def telegram_callback_webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Telegram updates: kill-switch commands, signed Approve / Fix / Skip / Stop-all buttons, fix-note replies.

    Buttons are HMAC-signed and bound to the teammate's chat (core.integrations.telegram_bot); unsigned,
    forged, expired or foreign-chat taps are rejected. Communities buttons (cm. / cmp.) go to the Communities flow.
    """
    import os

    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if expected and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != expected:
        raise HTTPException(status_code=401, detail="Bad Telegram webhook secret.")
    payload = await request.json()
    if not isinstance(payload, dict):
        return {"ok": True, "ignored": True}
    message = payload.get("message") or {}
    if isinstance(message, dict) and str(message.get("text") or "").startswith("/"):
        from core.workflow.telegram_commands import handle_telegram_command

        res = handle_telegram_command(
            db,
            str(message.get("text")),
            chat_id=(message.get("chat") or {}).get("id"),
            sender=str((message.get("from") or {}).get("username") or (message.get("from") or {}).get("id") or "telegram"),
        )
        return {"ok": bool(res.get("ok", True)), **res}

    from core.team.service import teammate_by_chat
    from core.team.telegram import handle_update, send_payload, send_text

    if isinstance(message, dict) and message.get("reply_to_message"):
        reply_to = str((message.get("reply_to_message") or {}).get("text") or "")
        if "#cmp" in reply_to or "#cmf" in reply_to:
            chat_id = (message.get("chat") or {}).get("id")
            user = teammate_by_chat(db, chat_id)
            if user is None:
                return {"ok": False, "rejected": True, "reason": "This chat is not a teammate's chat."}
            from pillar3_qa.communities.telegram_flow import handle_text_reply

            try:
                res = handle_text_reply(db, str(message.get("text") or ""), reply_to, chat_id=chat_id, actor=f"telegram:{user.name}")
            except (KeyError, PermissionError, ValueError) as exc:
                db.rollback()
                return {"ok": False, "reason": str(exc)}
            cid = user.client_id or user.mailbox_client_id or "humble_solutions"
            if res.get("payload"):
                send_payload(db, client_id=cid, user=user, kind="approval", payload=res["payload"], item_ref="communities")
            elif res.get("message"):
                send_text(db, client_id=cid, user=user, kind="answer", text=str(res["message"]), item_ref="communities")
            db.commit()
            return {"ok": bool(res.get("ok")), "message": res.get("message", ""), "communities": True}
        return handle_update(db, payload)

    cb = payload.get("callback_query") or {}
    data = str((cb.get("data") if isinstance(cb, dict) else "") or "")
    if not data:
        return {"ok": True, "ignored": True}
    parts = data.split(":")
    if len(parts) == 4 and parts[1].startswith(("cm.", "cmp.")):
        chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
        user = teammate_by_chat(db, chat_id)
        sender_id = str((cb.get("from") or {}).get("id") or "")
        if user is None or ((user.telegram_user_id or "").strip() and sender_id != user.telegram_user_id.strip()):
            return {"ok": False, "rejected": True, "reason": "This chat is not allowed to approve items."}
        from pillar3_qa.communities.telegram_flow import handle_callback

        try:
            res = handle_callback(db, data, chat_id=chat_id, client_id=user.client_id or None, actor=f"telegram:{user.name}")
        except (KeyError, PermissionError, ValueError) as exc:
            db.rollback()
            return {"ok": False, "reason": str(exc)}
        if not res.get("ok"):
            return {"ok": False, "rejected": True, "reason": res.get("answer", "")}
        cid = user.client_id or user.mailbox_client_id or "humble_solutions"
        if res.get("payload"):
            send_payload(db, client_id=cid, user=user, kind="approval", payload=res["payload"], item_ref=parts[1])
        db.commit()
        return {"ok": True, "communities": True, "answer": res.get("answer", "")}
    if len(parts) != 4:
        return {"ok": False, "rejected": True, "reason": "Unsigned button data is not accepted."}
    return handle_update(db, payload)
