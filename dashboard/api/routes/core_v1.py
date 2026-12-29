"""Phase 1 Core API routes: Connections, Today Tasks, Activity/Runs, Roles, and QR generator."""

from __future__ import annotations

import io
from typing import Any

import segno
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from core.connectors.registry import (
    check_connection_health,
    is_practice_mode_active,
    list_client_connections,
    toggle_connection_mode,
)
from core.db.connection import get_db
from core.db.models import ApprovalItem, OutboundLead, RunRecord, UserAccount
from core.jobs.runner import DEFAULT_WORKFLOW_SCHEDULE, UnifiedJobRunner
from core.models.scope import require_client_id, scoped_select
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api", tags=["core_v1"])


class ConnectionToggleIn(BaseModel):
    entity_id: str = "humble_solutions"
    service: str
    mode: str  # real | practice
    api_key: str = ""
    extra_config: dict[str, str] = Field(default_factory=dict)


class ConnectionCheckIn(BaseModel):
    entity_id: str = "humble_solutions"
    service: str


class WorkflowRunIn(BaseModel):
    entity_id: str = "humble_solutions"
    workflow: str
    limit: int = Field(default=10, ge=1, le=50)
    query: str = ""


class UserCreateIn(BaseModel):
    email: str
    name: str
    role: str = "operator"  # founder | operator | sales | content | partner
    client_id: str | None = None


@router.get("/connections", dependencies=[Depends(require_auth)])
def get_connections(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    items = list_client_connections(db, cid)
    banner = is_practice_mode_active(db, cid)
    return {"entity_id": cid, "banner": banner, "items": items}


@router.post("/connections/toggle", dependencies=[Depends(require_auth)])
def post_toggle_connection(payload: ConnectionToggleIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg: dict[str, Any] = dict(payload.extra_config or {})
    if payload.api_key.strip():
        cfg["api_key"] = payload.api_key.strip()
        # Map known single-key env names too so evaluate_health picks them up cleanly
        for entry in list_client_connections(db, payload.entity_id):
            if entry["service"] == payload.service and entry["requires_env_vars"]:
                cfg[entry["requires_env_vars"][0]] = payload.api_key.strip()
    try:
        res = toggle_connection_mode(
            db,
            client_id=payload.entity_id,
            service=payload.service,
            mode=payload.mode,
            config_updates=cfg,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return res


@router.post("/connections/check", dependencies=[Depends(require_auth)])
def post_check_connection(payload: ConnectionCheckIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        health = check_connection_health(db, client_id=payload.entity_id, service=payload.service)
        return health.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/activity", dependencies=[Depends(require_auth)])
def get_activity_log(
    entity_id: str = Query(default="humble_solutions"),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    runs = db.scalars(
        scoped_select(RunRecord, cid).order_by(desc(RunRecord.id)).limit(limit)
    ).all()
    return {
        "entity_id": cid,
        "schedule": DEFAULT_WORKFLOW_SCHEDULE,
        "runs": [
            {
                "id": r.id,
                "workflow": r.workflow,
                "trigger": r.trigger,
                "status": r.status,
                "summary": r.summary,
                "counts": r.counts_json,
                "warnings": r.warnings_json,
                "duration_ms": r.duration_ms,
                "started_at": r.started_at.isoformat() if r.started_at else None,
            }
            for r in runs
        ],
    }


@router.post("/runs/trigger", dependencies=[Depends(require_auth)])
def trigger_workflow_run(payload: WorkflowRunIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        runner = UnifiedJobRunner(db, payload.entity_id)
        run = runner.run_workflow(
            payload.workflow,
            trigger="button",
            limit=payload.limit,
            query=payload.query,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": run.id,
        "client_id": run.client_id,
        "workflow": run.workflow,
        "status": run.status,
        "summary": run.summary,
        "counts": run.counts_json,
        "warnings": run.warnings_json,
        "duration_ms": run.duration_ms,
    }


@router.get("/today", dependencies=[Depends(require_auth)])
def get_today_tasks(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Build up to 15 plain-English Today tasks strictly scoped to the selected client."""
    cid = require_client_id(entity_id)
    tasks: list[dict[str, Any]] = []

    pending_approvals = db.scalars(
        scoped_select(ApprovalItem, cid, ApprovalItem.status == "pending")
        .order_by(desc(ApprovalItem.intent_score), desc(ApprovalItem.id))
        .limit(8)
    ).all()
    for item in pending_approvals:
        tab = "inbox"
        tasks.append({
            "id": f"approval-{item.id}",
            "title": f"Review & Approve ({item.platform}): {item.title[:80]}",
            "pillar": item.pillar,
            "origin": item.origin,
            "score": item.intent_score,
            "action_label": "Open Inbox",
            "target_tab": tab,
        })

    if len(tasks) < 15:
        leads = db.scalars(
            scoped_select(OutboundLead, cid, OutboundLead.status.in_(("new", "qualified", "drafted")))
            .order_by(desc(OutboundLead.icp_score), desc(OutboundLead.id))
            .limit(15 - len(tasks))
        ).all()
        for lead in leads:
            is_gem = lead.track == "gem_portal"
            tasks.append({
                "id": f"lead-{lead.id}",
                "title": f"{'Review tender' if is_gem else 'Check lead'}: {lead.company_name}",
                "pillar": "tenders" if is_gem else "outbound",
                "origin": lead.origin,
                "score": lead.icp_score,
                "action_label": "Open Govt Tenders" if is_gem else "Open Outbound",
                "target_tab": "gem_portal" if is_gem else "outbound",
            })

    if not tasks:
        tasks.append({
            "id": "starter-scan",
            "title": "Run Find + Check across Jobs or Communities to fill today's Inbox",
            "pillar": "shared",
            "origin": "manual",
            "score": 8,
            "action_label": "Open Settings -> Connections",
            "target_tab": "clients_handles",
        })

    return {"entity_id": cid, "count": len(tasks[:15]), "tasks": tasks[:15]}


@router.get("/users", dependencies=[Depends(require_auth)])
def list_users(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(UserAccount).order_by(UserAccount.id)).all()
    return {
        "items": [
            {
                "id": u.id,
                "email": u.email,
                "name": u.name,
                "role": u.role,
                "client_id": u.client_id,
                "active": u.active,
            }
            for u in rows
        ]
    }


@router.post("/users", dependencies=[Depends(require_auth)])
def create_user(payload: UserCreateIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    if payload.role not in ("founder", "operator", "sales", "content", "partner"):
        raise HTTPException(status_code=400, detail="Invalid role")
    u = UserAccount(
        email=payload.email.strip().lower(),
        name=payload.name.strip(),
        role=payload.role,
        client_id=payload.client_id,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "client_id": u.client_id}


@router.get("/tools/qr")
def generate_qr_svg(url: str = Query(..., min_length=3, max_length=2048)) -> Response:
    """Return an ISO-18004 SVG QR code for Offline & Visiting Card campaigns."""
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=6, border=2, xmldecl=False)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")
