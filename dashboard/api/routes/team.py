"""Sprint 2 team backbone API: teammates, personal Today lists, Telegram log, Gmail / Calendar jobs, deal timeline."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.crm.activity import deal_timeline
from core.db.connection import get_db
from core.models.scope import require_client_id
from core.team.service import (
    ROLE_LABELS,
    TEAM_ROLES,
    list_teammates,
    seed_practice_team,
    teammate_dict,
    upsert_teammate,
)
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/team", tags=["team"], dependencies=[Depends(require_auth)])


class TeammateIn(BaseModel):
    name: str | None = None
    email: str | None = None
    team_role: str | None = None
    client_id: str | None = None
    active: bool | None = None
    telegram_chat_id: str | None = None
    telegram_user_id: str | None = None
    gmail_address: str | None = None
    gmail_query: str | None = None
    gmail_label: str | None = None
    gmail_token_file: str | None = None
    mailbox_client_id: str | None = None
    timezone: str | None = None
    backup_user_id: int | None = None


@router.get("/members")
def get_members(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    return {
        "entity_id": cid,
        "roles": [{"value": r, "label": ROLE_LABELS[r]} for r in TEAM_ROLES],
        "items": [teammate_dict(u) for u in list_teammates(db, cid, include_inactive=True)],
    }


@router.post("/members", status_code=201)
def post_member(payload: TeammateIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        row = upsert_teammate(db, **payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return teammate_dict(row)


@router.patch("/members/{user_id}")
def patch_member(user_id: int, payload: TeammateIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        row = upsert_teammate(db, user_id=user_id, **payload.model_dump(exclude_none=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return teammate_dict(row)


@router.post("/seed-practice")
def post_seed_practice(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = seed_practice_team(db)
    db.commit()
    return {"items": [teammate_dict(u) for u in rows]}


@router.get("/today")
def get_personal_today(
    entity_id: str = Query(default="humble_solutions"),
    user_id: int | None = Query(default=None),
    role: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from core.team.today import personal_today

    try:
        return personal_today(db, entity_id, user_id=user_id, role=role or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/telegram-log")
def get_telegram_log(
    entity_id: str = Query(default="humble_solutions"), limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)
) -> dict[str, Any]:
    from core.team.telegram import list_telegram_log

    return {"entity_id": entity_id, "items": list_telegram_log(db, entity_id, limit=limit)}


@router.post("/gmail-ingest/run")
def post_gmail_ingest(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.team.jobs import run_gmail_ingest

    res = run_gmail_ingest(db, entity_id, trigger="button")
    return {"entity_id": entity_id, "summary": res["summary"], "totals": res["totals"]}


@router.post("/calendar-sync/run")
def post_calendar_sync(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.team.jobs import sync_calendar

    return sync_calendar(db, entity_id, trigger="button")


@router.post("/digests/run")
def post_digests(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.team.telegram import send_morning_digests

    rows = send_morning_digests(db, entity_id, hour=0, minute=0)
    db.commit()
    return {"entity_id": entity_id, "sent": len(rows)}


@router.post("/practice-deals")
def post_practice_deals(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.team.jobs import seed_practice_deals

    rows = seed_practice_deals(db, entity_id)
    return {"entity_id": entity_id, "deals": len(rows)}


@router.get("/deals/{deal_id}/activity")
def get_deal_activity(deal_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return {"deal_id": deal_id, "items": deal_timeline(db, entity_id, deal_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
