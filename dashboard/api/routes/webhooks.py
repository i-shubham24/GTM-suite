"""Inbound webhooks: Cal.com bookings, Outbound Reply Sorter, and Telegram mobile approvals."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.approvals.service import approve_item, reject_item
from core.crm.webhooks import process_calcom_booking, verify_calcom_signature
from core.db.connection import get_db
from core.db.models import CRMDeal, SuppressionEntry
from core.models.scope import scoped_select
from core.workflow.inbox_service import to_ui_item_dict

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

    result = process_calcom_booking(db, payload)
    deal = result.get("deal")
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
    """Handle Telegram inline Approve/Reject callback payloads cleanly."""
    payload = await request.json()
    cb = payload.get("callback_query") or {}
    data = str(cb.get("data") or payload.get("data") or "").strip()
    if ":" not in data:
        return {"ok": True, "ignored": True}
    action, id_str = data.split(":", 1)
    try:
        approval_id = int(id_str)
    except ValueError:
        return {"ok": True, "ignored": True}

    if action == "approve":
        item = approve_item(db, approval_id, publish_now=False, reviewed_by="telegram_mobile")
        return {"ok": True, "approval_id": item.id, "status": to_ui_item_dict(item)["status"]}
    if action == "reject":
        item = reject_item(db, approval_id, reason="Rejected via Telegram", reviewed_by="telegram_mobile")
        return {"ok": True, "approval_id": item.id, "status": to_ui_item_dict(item)["status"]}
    return {"ok": True, "ignored": True}
