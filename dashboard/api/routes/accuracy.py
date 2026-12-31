"""Sprint 0/1 APIs: time audit, automation levels, kill switches, spot-checks, alerts, edit pairs, AI accuracy."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.models.scope import require_client_id
from core.workflow.accuracy import (
    accuracy_dashboard,
    get_controls,
    list_alerts,
    list_edit_pairs,
    list_levels,
    list_spot_checks,
    record_spot_check,
    set_level,
    set_stop_all_sending,
    set_workflow_pause,
    store_eval_results,
)
from core.workflow.tasks import TASKS, owner_label
from core.workflow.time_audit import add_time_log, list_time_logs, time_audit_summary
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api", tags=["accuracy"])


class TimeLogIn(BaseModel):
    entity_id: str = "humble_solutions"
    teammate: str = Field(min_length=1, max_length=96)
    task_key: str
    minutes: int = Field(ge=1, le=1440)
    tool_used: str = ""
    date: str | None = None
    note: str = ""


class LevelIn(BaseModel):
    entity_id: str = "humble_solutions"
    task_key: str
    level: str
    confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    note: str = ""


class StopAllIn(BaseModel):
    active: bool
    reason: str = ""


class PauseIn(BaseModel):
    entity_id: str = "humble_solutions"
    workflow: str
    paused: bool
    reason: str = ""


class SpotCheckResultIn(BaseModel):
    entity_id: str = "humble_solutions"
    result: str  # ok | error
    note: str = ""


# ---------------------------------------------------------------- Sprint 0 time audit


@router.get("/time-audit/tasks", dependencies=[Depends(require_auth)])
def get_task_list() -> dict[str, Any]:
    return {"tasks": [{"key": t["key"], "label": t["label"], "owner": owner_label(t["owner"]), "estimate_hours_per_week": t["hours_before"]} for t in TASKS]}


@router.post("/time-audit", status_code=201, dependencies=[Depends(require_auth)])
def post_time_log(payload: TimeLogIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        row = add_time_log(
            db,
            client_id=payload.entity_id,
            teammate=payload.teammate,
            task_key=payload.task_key,
            minutes=payload.minutes,
            tool_used=payload.tool_used,
            log_date=payload.date,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": row.id, "teammate": row.teammate, "task_key": row.task_key, "minutes": row.minutes, "date": row.log_date}


@router.get("/time-audit", dependencies=[Depends(require_auth)])
def get_time_logs(entity_id: str = Query(default="humble_solutions"), limit: int = Query(default=200, ge=1, le=1000), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"entity_id": require_client_id(entity_id), "items": list_time_logs(db, entity_id, limit=limit)}


@router.get("/time-audit/summary", dependencies=[Depends(require_auth)])
def get_time_summary(entity_id: str = Query(default="humble_solutions"), days: int | None = Query(default=None, ge=1, le=365), db: Session = Depends(get_db)) -> dict[str, Any]:
    return time_audit_summary(db, entity_id, days=days)


# ---------------------------------------------------------------- automation levels


@router.get("/automation-levels", dependencies=[Depends(require_auth)])
def get_levels(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"entity_id": require_client_id(entity_id), "items": list_levels(db, entity_id)}


@router.post("/automation-levels", dependencies=[Depends(require_auth)])
def post_level(payload: LevelIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        row = set_level(
            db,
            client_id=payload.entity_id,
            task_key=payload.task_key,
            level=payload.level,
            threshold=payload.confidence_threshold,
            note=payload.note,
            updated_by=user,
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"task_key": row.task_key, "level": row.level, "confidence_threshold": row.confidence_threshold}


# ---------------------------------------------------------------- kill switches


@router.get("/controls", dependencies=[Depends(require_auth)])
def get_kill_switches(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_controls(db, entity_id)


@router.post("/controls/stop-all", dependencies=[Depends(require_auth)])
def post_stop_all(payload: StopAllIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return set_stop_all_sending(db, active=payload.active, reason=payload.reason, set_by=user)


@router.post("/controls/pause-workflow", dependencies=[Depends(require_auth)])
def post_pause_workflow(payload: PauseIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        return set_workflow_pause(db, client_id=payload.entity_id, workflow=payload.workflow, paused=payload.paused, reason=payload.reason, set_by=user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------- spot-checks, alerts, edits


@router.get("/spot-checks", dependencies=[Depends(require_auth)])
def get_spot_checks(entity_id: str = Query(default="humble_solutions"), status: str = Query(default="pending"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"entity_id": require_client_id(entity_id), "items": list_spot_checks(db, entity_id, status=status)}


@router.post("/spot-checks/{check_id}", dependencies=[Depends(require_auth)])
def post_spot_check(check_id: int, payload: SpotCheckResultIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    try:
        return record_spot_check(db, client_id=payload.entity_id, check_id=check_id, result=payload.result, note=payload.note, checked_by=user)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/alerts", dependencies=[Depends(require_auth)])
def get_alerts(entity_id: str = Query(default="humble_solutions"), limit: int = Query(default=30, ge=1, le=200), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"entity_id": require_client_id(entity_id), "items": list_alerts(db, entity_id, limit=limit)}


@router.get("/edit-pairs", dependencies=[Depends(require_auth)])
def get_edit_pairs(entity_id: str = Query(default="humble_solutions"), limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"entity_id": require_client_id(entity_id), "items": list_edit_pairs(db, entity_id, limit=limit)}


# ---------------------------------------------------------------- AI accuracy view


@router.get("/accuracy", dependencies=[Depends(require_auth)])
def get_accuracy(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return accuracy_dashboard(db, entity_id)


@router.post("/accuracy/eval", dependencies=[Depends(require_auth)])
def post_run_eval(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Run every helper's hold-out set (practice unless real keys are healthy) and store the results."""
    from core.ai.eval import evaluate_all_helpers

    cid = require_client_id(entity_id)
    report = evaluate_all_helpers(db, client_id=cid, prefer_real=True)
    stored = store_eval_results(db, cid, report)
    return {"stored": stored, "all_passed": report["all_passed"], "helpers": report["helpers"]}
