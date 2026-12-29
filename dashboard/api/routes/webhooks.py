"""Conversion Hub webhook endpoints (Cal.com BOOKING_CREATED -> CRM + Pre-Call Audit)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from core.crm.webhooks import process_calcom_booking, verify_calcom_signature
from core.db.connection import get_db

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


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
