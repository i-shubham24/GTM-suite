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

from core.ai.runner import HelperRunner
from core.connectors.registry import (
    check_connection_health,
    is_practice_mode_active,
    list_client_connections,
    toggle_connection_mode,
)
from core.db.connection import get_db
from core.db.models import RunRecord, UserAccount
from core.jobs.runner import DEFAULT_WORKFLOW_SCHEDULE, UnifiedJobRunner
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import evaluate_lead_gates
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
        db.commit()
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
    from core.workflow.accuracy import list_alerts

    return {
        "entity_id": cid,
        "alerts": list_alerts(db, cid, limit=15),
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
    """Build up to 15 plain-English Today tasks identically to UnifiedJobRunner.daily_planner."""
    runner = UnifiedJobRunner(db, entity_id)
    tasks = runner.build_today_tasks(max_items=15)
    return {"entity_id": runner.client_id, "count": len(tasks), "tasks": tasks}


class InboundCaptureIn(BaseModel):
    entity_id: str = "humble_solutions"
    contact_name: str = ""
    contact_email: str = ""
    company_name: str = ""
    requested_service: str = ""
    inquiry_type: str = "demo"
    body: str


@router.post("/inbound/capture", dependencies=[Depends(require_auth)])
def capture_inbound_lead(payload: InboundCaptureIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Section 5.7 Inbound Desk: 3 Lead Gates -> safe <120w first reply -> Inbox / Telegram alert."""
    cid = require_client_id(payload.entity_id)
    runner = HelperRunner(db, cid)
    scored, _, _ = runner.run_with_meta(
        "lead_checker_threads",
        {"title": payload.requested_service or payload.company_name, "body": payload.body},
        prefer_real=True,
    )
    score = int(scored["score"])
    gate = evaluate_lead_gates(
        db,
        client_id=cid,
        title=payload.company_name or payload.contact_name,
        body=payload.body,
        score=score,
        email=payload.contact_email,
        company_name=payload.company_name,
        inquiry_type=payload.inquiry_type,
        requested_service=payload.requested_service,
    )
    engine = WorkflowEngine(db, cid)
    ext_id = f"inb-{abs(hash((cid, payload.contact_email, payload.body[:80]))) % 10_000_000}"
    find, _ = engine.ingest_find(
        pillar="inbound",
        platform="website_form",
        external_id=ext_id,
        title=f"Inbound: {payload.company_name or payload.contact_name or payload.contact_email}",
        body=payload.body,
        origin="manual",
    )
    opp = engine.score_find(
        find,
        score=max(score, 7) if not gate.ai_block_reason else score,
        reasons=list(scored.get("reasons", [])) + ([gate.dedup_audit_note] if gate.dedup_audit_note else []),
        matched_service=payload.requested_service or scored.get("matched_service", ""),
        tier=gate.tier,
        tier_signals=gate.tier_signals,
        assigned_owner=gate.kept_owner,
    )
    if opp.status == "skipped":
        # Inbound traps still enter human Inbox flagged for clarifying check
        opp.status = "qualified"

    if not gate.may_ai_speak:
        reply_text = f"[HUMAN HANDOFF REQUIRED] {gate.ai_block_reason}\nOriginal message: {payload.body[:300]}"
        ai_mode = "none"
        confidence, conf_reasons, writer_handoff = 0.0, [f"Human only: {gate.ai_block_reason}"], True
    else:
        written, ai_mode, _ = runner.run_with_meta(
            "inbound_replier",
            {**payload.model_dump(), "score": score},
            prefer_real=True,
        )
        reply_text = str(written["reply_text"])
        confidence = float(written.get("confidence", 0.5) or 0.0)
        conf_reasons = list(written.get("confidence_reasons", []))
        writer_handoff = bool(written.get("handoff_to_human"))

    draft = engine.save_draft(
        opp,
        kind="reply",
        text=reply_text,
        ai_mode=ai_mode,
        checks_passed={
            "confidence": confidence,
            "confidence_reasons": conf_reasons,
            "source_text": f"{payload.company_name}\n{payload.requested_service}\n{payload.body}"[:4000],
        },
    )
    inbox = engine.push_to_inbox(
        opp,
        draft,
        assignee=gate.kept_owner,
        priority=9 if gate.tier == 1 else 6,
        channel_label=payload.contact_email or "Inbound Form",
        safety_flags=[f"tier_{gate.tier}", "human_only" if (not gate.may_ai_speak or writer_handoff) else "inbound_fast_reply"],
        workflow_name="inbound_desk",
        human_only=not gate.may_ai_speak or writer_handoff,
    )
    db.commit()
    return {
        "inbox_id": inbox.id,
        "tier": gate.tier,
        "owner": gate.kept_owner,
        "may_ai_speak": gate.may_ai_speak,
        "ai_block_reason": gate.ai_block_reason,
        "automation_level": inbox.automation_level,
        "violations": inbox.violations_json or [],
        "dedup_matched": gate.dedup_matched,
        "reply_text": reply_text,
    }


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
