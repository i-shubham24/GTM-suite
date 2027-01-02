"""Freelance platforms routes (Sprint 4). Prefix /api/jobs. Every route is client-scoped.

Submitting proposals and editing platform profiles is never automated: the API prepares copy-ready text and
records the person's proposal URL as a manual Send.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import DraftRecord, EntityRecord, FindRecord, InboxItemRecord, OpportunityRecord
from core.models.scope import scoped_select
from dashboard.api.auth import require_auth
from pillars.jobs.jobs_flow import metrics as met
from pillars.jobs.jobs_flow import platforms as plat
from pillars.jobs.jobs_flow import profiles as prof
from pillars.jobs.jobs_flow import proposals as prop
from pillars.jobs.jobs_flow import sources as src
from pillars.jobs.jobs_flow import team_tasks as tt
from pillars.jobs.jobs_flow.common import PILLAR, get_settings, iso, platform_label, save_settings
from pillars.jobs.jobs_flow.scoring import BAND_LABELS

JOB_BOARD_PLATFORMS: tuple[str, ...] = ("job_board", "remotive", "hn", "jobspy")

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

T = TypeVar("T")


def client_scope(
    client_id: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> str:
    cid = (client_id or entity_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Pick a client first (client_id is required).")
    if db.get(EntityRecord, cid) is None:
        raise HTTPException(status_code=404, detail=f"Client '{cid}' not found.")
    return cid


def _run(db: Session, fn: Callable[[], T], *, commit: bool = True) -> T:
    try:
        out = fn()
        if commit:
            db.commit()
        return out
    except KeyError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _job_dict(db: Session, find: FindRecord, opp: OpportunityRecord | None, item: InboxItemRecord | None) -> dict[str, Any]:
    raw = find.raw_json or {}
    sm = raw.get("score") or {}
    band = raw.get("budget_band", "unknown")
    return {
        "find_id": find.id, "opportunity_id": opp.id if opp else None, "inbox_id": item.id if item else None,
        "title": find.title, "snippet": (find.body or "")[:600], "url": find.url, "platform": find.platform,
        "platform_label": raw.get("platform_label") or platform_label(find.platform), "source": raw.get("source", ""),
        "budget_label": raw.get("budget_label", ""), "budget_band": band, "budget_band_label": BAND_LABELS.get(band, band),
        "client_region": raw.get("client_region", ""), "client_payment_verified": raw.get("client_payment_verified"),
        "client_hires": raw.get("client_hires"), "posted_at": raw.get("posted_at"), "found_at": iso(find.created_at),
        "score": opp.score if opp else None, "status": opp.status if opp else "found", "reasons": list(opp.reasons_json or []) if opp else [],
        "red_flags": sm.get("red_flags", []), "matched_service": opp.matched_service if opp else "", "tier": opp.tier if opp else None,
        "confidence": sm.get("confidence"), "trap": sm.get("trap", ""), "origin": find.origin,
        "ai_mode": (item.ai_mode if item else sm.get("ai_mode", "none")) or "none", "send_mode": item.send_mode if item else "not_sent",
        "has_draft": item is not None, "parse_warnings": raw.get("parse_warnings", []),
    }


def _proposal_dict(db: Session, item: InboxItemRecord) -> dict[str, Any]:
    opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
    find = db.get(FindRecord, opp.find_id) if opp else None
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    checks = (draft.checks_passed_json if draft else {}) or {}
    text = (item.edited_text or "").strip() or item.draft_text
    res = item.publish_result_json or {}
    raw = (find.raw_json or {}) if find else {}
    return {
        "inbox_id": item.id, "opportunity_id": item.opportunity_id, "title": item.title, "job_url": find.url if find else "",
        "platform": item.platform, "platform_label": platform_label(item.platform), "budget_label": raw.get("budget_label", ""),
        "client_region": raw.get("client_region", ""), "score": opp.score if opp else item.intent_score, "status": opp.status if opp else item.decision,
        "decision": item.decision, "proposal_text": text, "draft_text": item.draft_text, "edited": bool((item.edited_text or "").strip()),
        "word_count": len(text.split()), "word_limit": prop.MAX_WORDS, "violations": item.violations_json or [],
        "validator_warnings": checks.get("validator_warnings", []), "ai_warnings": checks.get("warnings", []),
        "confidence": float(item.confidence or 0.0), "case_study_id": item.matched_case_study_id, "case_study_title": checks.get("case_study_title", ""),
        "versions": len((draft.versions_json if draft else []) or []), "automation_level": item.automation_level or "L2",
        "origin": item.origin, "ai_mode": item.ai_mode, "send_mode": item.send_mode, "copied_at": res.get("copied_at"),
        "proposal_url": res.get("proposal_url", ""), "submitted_by": res.get("submitted_by", ""), "submitted_at": res.get("submitted_at"),
        "created_at": iso(item.created_at),
    }


# ---------------------------------------------------------------- overview + settings


class SettingsIn(BaseModel):
    min_score: int | None = None
    freelancer_queries: list[str] | str | None = None
    max_drafts_per_run: int | None = None
    target_regions: list[str] | str | None = None
    sources: dict[str, bool] | None = None
    upwork_queries: list[str] | str | None = None
    job_board_contract_only: bool | None = None
    job_board_limit: int | None = None


@router.get("/overview")
def overview(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return met.overview(db, cid)


@router.get("/metrics")
def metrics_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return met.win_rate_metrics(db, cid)


@router.get("/platforms")
def platforms_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Every Pillar 1 platform with its live status, what it can and cannot do, and the next setup steps."""
    return _run(db, lambda: plat.platforms_overview(db, cid))


@router.get("/settings")
def get_settings_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return get_settings(db, cid)


@router.put("/settings")
def put_settings(payload: SettingsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: save_settings(db, cid, payload.model_dump(exclude_none=True)))


# ---------------------------------------------------------------- find + check


class ScanIn(BaseModel):
    include_freelancer: bool = True
    include_job_boards: bool = True
    sources: list[str] | None = None  # keys of sources.SCAN_SOURCES; None = every switched-on source


class AlertsIn(BaseModel):
    messages: list[dict[str, Any]] = Field(default_factory=list)
    raw_emls: list[str] = Field(default_factory=list)


@router.post("/scan")
def scan(payload: ScanIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or ScanIn()
    return _run(db, lambda: src.run_job_scan(
        db, cid, include_freelancer=p.include_freelancer, include_job_boards=p.include_job_boards, sources=p.sources,
    ))


@router.post("/alerts/ingest")
def ingest_alerts(payload: AlertsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Manual hook: paste Gmail message dicts or raw .eml email texts."""
    items: list[Any] = list(payload.messages)
    items.extend(raw for raw in payload.raw_emls if raw and raw.strip())
    return _run(db, lambda: src.ingest_alert_messages(db, cid, items, trigger="api"))


@router.post("/alerts/pull-gmail")
def pull_gmail_alerts(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Drain any buffered Upwork/Fiverr job alerts already read by the Gmail ingest job."""
    return _run(db, lambda: src.ingest_pending_gmail_alerts(db, cid, trigger="api"))


@router.post("/alerts/practice")
def practice_alerts(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: src.ingest_practice_alerts(db, cid))


@router.get("/runs")
def runs(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"runs": src.latest_runs(db, cid)}


@router.get("/list")
def jobs_list(
    min_score: int | None = Query(default=None),
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
    origin: str | None = Query(default=None),
    limit: int = Query(default=200, le=500),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    stmt = scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)
    if platform and platform != "all":
        # "Job board" covers every board feed (Remotive, HN Who's Hiring, JobSpy), not one platform value.
        plats = JOB_BOARD_PLATFORMS if platform == "job_board" else (platform,)
        stmt = stmt.where(FindRecord.platform.in_(plats))
    if origin and origin != "all":
        stmt = stmt.where(FindRecord.origin == origin)
    finds = db.scalars(stmt.order_by(FindRecord.id.desc()).limit(limit)).all()
    out: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for f in finds:
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        st = opp.status if opp else "found"
        counts[st] = counts.get(st, 0) + 1
        if min_score is not None and (opp is None or opp.score < min_score):
            continue
        if status and status != "all" and st != status:
            continue
        item = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)).first() if opp else None
        out.append(_job_dict(db, f, opp, item))
    out.sort(key=lambda j: (-(j["score"] or 0), -(j["find_id"])))
    return {"jobs": out, "counts": counts, "total": len(finds)}


class DraftIn(BaseModel):
    note: str = ""
    force: bool = False


@router.post("/list/{opportunity_id}/draft")
def draft_job(opportunity_id: int, payload: DraftIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DraftIn()
    item = _run(db, lambda: prop.draft_proposal(db, cid, opportunity_id, note=p.note, force=p.force))
    return _proposal_dict(db, item)


# ---------------------------------------------------------------- proposals


class EditIn(BaseModel):
    text: str


class SkipIn(BaseModel):
    reason: str = "Not worth a bid"


class SubmittedIn(BaseModel):
    proposal_url: str
    final_text: str = ""


class StatusIn(BaseModel):
    status: str
    won_value: float = 0.0
    note: str = ""


@router.get("/proposals")
def proposals(state: str = Query(default="open"), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    items = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR).order_by(InboxItemRecord.id.desc()).limit(300)).all()
    groups = {"open": ("pending", "approved", "handed_off"), "submitted": ("sent",), "skipped": ("rejected",)}
    allowed = groups.get(state)
    rows = [_proposal_dict(db, i) for i in items if allowed is None or i.decision in allowed]
    return {"proposals": rows}


@router.put("/proposals/{inbox_id}")
def edit_proposal(inbox_id: int, payload: EditIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: prop.save_edit(db, cid, inbox_id, payload.text, editor=user or "operator"))
    return _proposal_dict(db, item)


@router.get("/proposals/{inbox_id}/copy")
def copy_proposal(inbox_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prop.copy_payload(db, cid, inbox_id, copied_by=user or "operator"))


@router.post("/proposals/{inbox_id}/approve")
def approve(inbox_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: prop.approve_proposal(db, cid, inbox_id, by=user or "operator"))
    return _proposal_dict(db, item)


@router.post("/proposals/{inbox_id}/skip")
def skip(inbox_id: int, payload: SkipIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: prop.skip_proposal(db, cid, inbox_id, reason=(payload or SkipIn()).reason, by=user or "operator"))
    return _proposal_dict(db, item)


@router.post("/proposals/{inbox_id}/submitted")
def submitted(inbox_id: int, payload: SubmittedIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prop.mark_submitted(db, cid, inbox_id, payload.proposal_url, submitted_by=user or "operator", final_text=payload.final_text))


# ---------------------------------------------------------------- tracking


@router.get("/tracking")
def tracking(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"proposals": prop.tracker_list(db, cid), "win_rates": prop.win_rates(db, cid)}


@router.post("/tracking/{opportunity_id}/status")
def tracking_status(opportunity_id: int, payload: StatusIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prop.update_status(db, cid, opportunity_id, payload.status, by=user or "operator", won_value=payload.won_value, note=payload.note))


# ---------------------------------------------------------------- profiles + tasks


class ProfileDraftIn(BaseModel):
    note: str = ""


class ProfileEditIn(BaseModel):
    fields: dict[str, Any]


class TaskDoneIn(BaseModel):
    checklist_done: list[str] | None = None


@router.get("/profiles")
def profiles(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"profiles": prof.list_profiles(db, cid), "health_tasks": tt.list_tasks(db, cid, pillar=PILLAR, kind="listing_health", open_only=False)[:30]}


@router.post("/profiles/{platform}/draft")
def profile_draft(platform: str, payload: ProfileDraftIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prof.draft_profile(db, cid, platform, note=(payload or ProfileDraftIn()).note))


@router.put("/profiles/{platform}")
def profile_edit(platform: str, payload: ProfileEditIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    if platform not in prof.PLATFORM_SPECS:
        raise HTTPException(status_code=404, detail=f"Unknown platform '{platform}'")
    return _run(db, lambda: prof.edit_profile(db, cid, platform, payload.fields, by=user or "operator"))


@router.post("/profiles/{platform}/approve")
def profile_approve(platform: str, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prof.approve_profile(db, cid, platform, by=user or "operator"))


@router.post("/profiles/{platform}/pasted")
def profile_pasted(platform: str, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prof.mark_pasted(db, cid, platform, by=user or "operator"))


@router.post("/profiles/health-tasks")
def health_tasks(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: prof.create_monthly_health_tasks(db, cid))


@router.get("/tasks")
def tasks(open_only: bool = Query(default=True), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"tasks": tt.list_tasks(db, cid, pillar=PILLAR, open_only=open_only)}


@router.post("/tasks/{task_id}/done")
def task_done(task_id: int, payload: TaskDoneIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: tt.complete_task(db, cid, task_id, by=user or "operator", checklist_done=(payload or TaskDoneIn()).checklist_done))
