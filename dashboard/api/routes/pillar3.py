"""Pillar 3 (Q/A & Community Agent) control endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.browser import InternalBrowserCrawler
from core.config import get_settings
from core.db.connection import get_db
from core.db.models import (
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    QACommunityDirectory,
    QASetting,
    QASource,
    QAWatchlist,
    RunRecord,
    SubstackDigest,
)
from core.workflow.inbox_service import get_platform_safety_snapshot, to_ui_item_dict
from dashboard.api.auth import require_auth
from dashboard.api.schemas import (
    DigestGenerateRequest,
    DraftRegenerateRequest,
    FollowUpGenerateRequest,
    ManualCaptureRequest,
    PromoteOpportunityRequest,
    QADirectoryCreateRequest,
    QAOutcomeCreateRequest,
    QASettingPatchRequest,
    QASourceCreateRequest,
    QASourceOut,
    QASourcePatchRequest,
    QAWatchlistCreateRequest,
    ScanRequest,
    TriageDryRunRequest,
    UrlFetchRequest,
)
from pillars.communities.digest import generate_weekly_digest
from pillars.communities.live_finder import InAppLiveFinder, build_newbie_strategy_plan
from pillars.communities.pipeline import Pillar3Pipeline

router = APIRouter(prefix="/api/pillar3", tags=["pillar3"])


@router.get("/sources", response_model=list[QASourceOut])
def list_sources(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[QASource]:
    stmt = select(QASource).order_by(QASource.platform, QASource.id)
    if entity_id:
        stmt = stmt.where(QASource.entity_id == entity_id)
    return list(db.scalars(stmt).all())


@router.post("/sources", response_model=QASourceOut, status_code=201)
def create_source(
    payload: QASourceCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> QASource:
    source = QASource(**payload.model_dump())
    db.add(source)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Source with this platform and key already exists.") from exc
    db.refresh(source)
    return source


@router.patch("/sources/{source_id}", response_model=QASourceOut)
def update_source(
    source_id: int,
    payload: QASourcePatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> QASource:
    source = db.get(QASource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    if payload.enabled is not None:
        source.enabled = payload.enabled
    if payload.display_name is not None:
        source.display_name = payload.display_name
    if payload.config_json is not None:
        source.config_json = payload.config_json
    db.commit()
    db.refresh(source)
    return source


@router.delete("/sources/{source_id}")
def delete_source(
    source_id: int,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    source = db.get(QASource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    db.delete(source)
    db.commit()
    return {"deleted": True, "id": source_id}


@router.post("/scan")
def run_pillar3_scan(
    payload: ScanRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    pipeline = Pillar3Pipeline()
    run = pipeline.run_scan(
        db,
        entity_id=payload.entity_id,
        source_ids=payload.source_ids,
        include_fixtures=payload.include_fixtures,
        fixtures_only=payload.fixtures_only,
        max_drafts=payload.max_drafts,
        trigger="dashboard",
    )
    return {
        "id": run.id,
        "status": run.status,
        "ingested_count": run.ingested_count,
        "triaged_count": run.triaged_count,
        "qualified_count": run.qualified_count,
        "drafted_count": run.drafted_count,
        "summary": run.summary,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


@router.post("/capture/fetch-url")
def fetch_capture_url(payload: UrlFetchRequest, _user: str = Depends(require_auth)) -> dict:
    """Use internal headless Chromium (or HTTP fallback) to inspect a public thread URL before capture."""
    try:
        crawled = InternalBrowserCrawler().fetch_public_page(
            payload.url,
            prefer_chromium=payload.prefer_chromium,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Could not fetch URL: {exc}") from exc
    return {
        "url": crawled.url,
        "title": crawled.title,
        "body": crawled.text,
        "platform_hint": crawled.platform_hint,
        "engine": crawled.engine,
        "load_ms": crawled.load_ms,
        "detected_stack": crawled.detected_stack,
        "gated": crawled.gated,
        "gate_reason": crawled.gate_reason,
    }


@router.post("/capture")
def capture_thread(
    payload: ManualCaptureRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    result = Pillar3Pipeline().capture_manual_thread(
        db,
        entity_id=payload.entity_id,
        platform=payload.platform,
        title=payload.title,
        body=payload.body,
        url=payload.url,
        author=payload.author,
        channel_label=payload.channel_label,
    )
    opp = result["opportunity"]
    approval = result["approval"]
    return {
        "duplicate": result["duplicate"],
        "qualified": result["qualified"],
        "drafted": result["drafted"],
        "opportunity": {
            "id": opp.id,
            "intent_score": opp.score,
            "intent_category": _category_for(opp.score),
            "matched_service": opp.matched_service,
            "triage_rationale": "; ".join(opp.reasons_json or []),
            "status": opp.status,
        }
        if opp
        else None,
        "approval": to_ui_item_dict(approval) if approval else None,
    }


@router.get("/opportunities")
def list_opportunities(
    entity_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    """Communities opportunities read from the shared finds + opportunities tables."""
    stmt = (
        select(OpportunityRecord, FindRecord)
        .join(FindRecord, FindRecord.id == OpportunityRecord.find_id)
        .where(OpportunityRecord.pillar == "communities")
        .order_by(FindRecord.created_at.desc(), OpportunityRecord.id.desc())
        .limit(limit)
    )
    if entity_id:
        stmt = stmt.where(OpportunityRecord.client_id == entity_id)
    if status and status != "all":
        legacy_alias = {"new": ("found",), "filtered_out": ("skipped",), "qualified_queued": ("qualified",)}
        stmt = stmt.where(OpportunityRecord.status.in_(legacy_alias.get(status, (status,))))
    rows = db.execute(stmt).all()
    case_ids = {
        i.opportunity_id: i.matched_case_study_id
        for i in db.scalars(
            select(InboxItemRecord).where(InboxItemRecord.opportunity_id.in_([o.id for o, _ in rows] or [-1]))
        ).all()
    }
    return [
        {
            "id": o.id,
            "platform": f.platform,
            "title": f.title,
            "body": f.body,
            "url": f.url,
            "author": str((f.raw_json or {}).get("author") or "anonymous"),
            "intent_score": o.score,
            "intent_category": _category_for(o.score),
            "matched_service": o.matched_service,
            "matched_case_study_id": case_ids.get(o.id, ""),
            "triage_rationale": "; ".join(o.reasons_json or []),
            "region_match": o.region,
            "origin": f.origin,
            "status": o.status,
            "discovered_at": f.created_at,
        }
        for o, f in rows
    ]


def _category_for(score: int) -> str:
    if score >= 8:
        return "high_intent"
    if score >= 4:
        return "medium_review"
    return "low_intent"


@router.get("/radar")
def get_pillar3_radar(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Live telemetry, per-channel safety gauges, watchlists, and worker settings for Pillar 3."""
    cfg = db.get(QASetting, entity_id)
    app_settings = get_settings()
    settings_out = {
        "entity_id": entity_id,
        "min_intent_score": cfg.min_intent_score if cfg else app_settings.pillar3_min_intent_score,
        "daily_post_cap": cfg.daily_post_cap if cfg else app_settings.pillar3_daily_auto_post_limit,
        "cooldown_minutes": cfg.cooldown_minutes if cfg else app_settings.pillar3_cooldown_minutes,
        "worker_enabled": cfg.worker_enabled if cfg else True,
        "require_target_region": cfg.require_target_region if cfg else False,
        "poll_interval_minutes": app_settings.pillar3_poll_interval_minutes,
    }

    channels = [
        ("reddit", "Reddit", "Auto JSON / OAuth"),
        ("discord", "Discord", "Bot Gateway"),
        ("substack", "Substack", "RSS Listener"),
        ("linkedin", "LinkedIn", "Safe Capture"),
        ("quora", "Quora", "Safe Capture"),
        ("facebook", "FB Groups", "Safe Capture"),
    ]
    channel_telemetry = []
    for plat, label, mode_label in channels:
        src_count = db.scalar(
            select(func.count(QASource.id)).where(QASource.entity_id == entity_id, QASource.platform == plat, QASource.enabled.is_(True))
        ) or 0
        total_opps = db.scalar(
            select(func.count(FindRecord.id)).where(
                FindRecord.client_id == entity_id, FindRecord.pillar == "communities", FindRecord.platform == plat
            )
        ) or 0
        qualified_opps = db.scalar(
            select(func.count(OpportunityRecord.id))
            .join(FindRecord, FindRecord.id == OpportunityRecord.find_id)
            .where(
                OpportunityRecord.client_id == entity_id,
                OpportunityRecord.pillar == "communities",
                FindRecord.platform == plat,
                OpportunityRecord.score >= settings_out["min_intent_score"],
            )
        ) or 0
        pending_items = db.scalar(
            select(func.count(InboxItemRecord.id)).where(
                InboxItemRecord.pillar == "communities",
                InboxItemRecord.client_id == entity_id,
                InboxItemRecord.platform == plat,
                InboxItemRecord.decision == "pending",
            )
        ) or 0
        safety = get_platform_safety_snapshot(db, plat, entity_id=entity_id)
        channel_telemetry.append(
            {
                "platform": plat,
                "label": label,
                "mode_label": mode_label,
                "enabled_sources": int(src_count),
                "total_fetched": int(total_opps),
                "qualified_count": int(qualified_opps),
                "pending_drafts": int(pending_items),
                **safety,
            }
        )

    watchlists = [
        {
            "id": w.id,
            "service_line": w.service_line,
            "keyword": w.keyword,
            "platform_scope": w.platform_scope,
            "is_negative": w.is_negative,
            "enabled": w.enabled,
        }
        for w in db.scalars(select(QAWatchlist).where(QAWatchlist.entity_id == entity_id).order_by(QAWatchlist.is_negative, QAWatchlist.id)).all()
    ]
    last_run = db.scalar(
        select(RunRecord)
        .where(RunRecord.workflow == "communities_find_check", RunRecord.client_id == entity_id)
        .order_by(RunRecord.started_at.desc())
    )
    return {
        "settings": settings_out,
        "channels": channel_telemetry,
        "watchlists": watchlists,
        "last_run": {
            "id": last_run.id,
            "status": last_run.status,
            "summary": last_run.summary,
            "started_at": last_run.started_at,
        }
        if last_run
        else None,
    }


@router.patch("/settings")
def update_pillar3_settings(
    payload: QASettingPatchRequest,
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    cfg = db.get(QASetting, entity_id)
    if cfg is None:
        cfg = QASetting(entity_id=entity_id)
        db.add(cfg)
    for field in ("min_intent_score", "daily_post_cap", "cooldown_minutes", "worker_enabled", "require_target_region"):
        val = getattr(payload, field)
        if val is not None:
            setattr(cfg, field, val)
    db.commit()
    db.refresh(cfg)
    return {
        "entity_id": cfg.entity_id,
        "min_intent_score": cfg.min_intent_score,
        "daily_post_cap": cfg.daily_post_cap,
        "cooldown_minutes": cfg.cooldown_minutes,
        "worker_enabled": cfg.worker_enabled,
        "require_target_region": cfg.require_target_region,
    }


@router.get("/watchlists")
def list_watchlists(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> list[dict]:
    rows = db.scalars(select(QAWatchlist).where(QAWatchlist.entity_id == entity_id).order_by(QAWatchlist.is_negative, QAWatchlist.id)).all()
    return [
        {"id": w.id, "service_line": w.service_line, "keyword": w.keyword, "platform_scope": w.platform_scope, "is_negative": w.is_negative, "enabled": w.enabled}
        for w in rows
    ]


@router.post("/watchlists", status_code=201)
def create_watchlist(payload: QAWatchlistCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = QAWatchlist(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "service_line": row.service_line, "keyword": row.keyword, "platform_scope": row.platform_scope, "is_negative": row.is_negative, "enabled": row.enabled}


@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist(watchlist_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(QAWatchlist, watchlist_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Watchlist keyword not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": watchlist_id}


@router.get("/directories")
def list_directories(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> list[dict]:
    rows = db.scalars(select(QACommunityDirectory).where(QACommunityDirectory.entity_id == entity_id).order_by(QACommunityDirectory.platform, QACommunityDirectory.id)).all()
    return [
        {
            "id": d.id,
            "platform": d.platform,
            "name": d.name,
            "url": d.url,
            "check_cadence": d.check_cadence,
            "notes": d.notes,
            "last_checked_at": d.last_checked_at,
        }
        for d in rows
    ]


@router.post("/directories", status_code=201)
def create_directory(payload: QADirectoryCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = QACommunityDirectory(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "platform": row.platform, "name": row.name, "url": row.url, "check_cadence": row.check_cadence, "notes": row.notes, "last_checked_at": row.last_checked_at}


@router.post("/directories/{directory_id}/checked")
def mark_directory_checked(directory_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    from datetime import datetime, timezone

    row = db.get(QACommunityDirectory, directory_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Directory not found.")
    row.last_checked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "last_checked_at": row.last_checked_at}


@router.delete("/directories/{directory_id}")
def delete_directory(directory_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(QACommunityDirectory, directory_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Directory not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": directory_id}


@router.post("/sources/{source_id}/preview")
def preview_source_stream(source_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    try:
        return Pillar3Pipeline().preview_source(db, source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Preview fetch failed: {exc}") from exc


@router.post("/triage/dry-run")
def triage_dry_run(payload: TriageDryRunRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    return Pillar3Pipeline().dry_run_triage(
        db,
        entity_id=payload.entity_id,
        platform=payload.platform,
        title=payload.title,
        body=payload.body,
        channel_label=payload.channel_label,
    )


@router.post("/opportunities/{opp_id}/promote")
def promote_rejected_opportunity(
    opp_id: int,
    payload: PromoteOpportunityRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        item = Pillar3Pipeline().promote_opportunity(db, opp_id, angle=payload.angle, case_study_id=payload.case_study_id)
        return to_ui_item_dict(item)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/drafts/{approval_id}/regenerate")
def regenerate_approval_draft(
    approval_id: int,
    payload: DraftRegenerateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        item = Pillar3Pipeline().regenerate_draft(
            db,
            approval_id,
            angle=payload.angle,
            case_study_id=payload.case_study_id,
            platform_preset=payload.platform_preset,
            cta_mode=payload.cta_mode,
            tone_modifier=payload.tone_modifier,
        )
        return to_ui_item_dict(item)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/opportunities/{opp_id}/variations")
def generate_reply_variations(opp_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    try:
        return {"opportunity_id": opp_id, "variations": Pillar3Pipeline().generate_variations(db, opp_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/drafts/{approval_id}/followup")
def generate_followup_draft(
    approval_id: int,
    payload: FollowUpGenerateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        return Pillar3Pipeline().generate_followup(
            db,
            approval_id,
            op_reply_text=payload.op_reply_text,
            booking_url=payload.booking_url,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/outcomes")
def list_outcomes(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    """Communities outcomes read from the shared outcomes table (stage details kept in metadata)."""
    stmt = (
        select(OutcomeRecord)
        .join(OpportunityRecord, OpportunityRecord.id == OutcomeRecord.opportunity_id)
        .where(OpportunityRecord.pillar == "communities")
        .order_by(OutcomeRecord.recorded_at.desc())
        .limit(50)
    )
    if entity_id:
        stmt = stmt.where(OutcomeRecord.client_id == entity_id)
    return [_outcome_dict(r) for r in db.scalars(stmt).all()]


def _outcome_dict(r: OutcomeRecord) -> dict:
    meta = r.metadata_json or {}
    return {
        "id": r.id,
        "approval_id": meta.get("approval_id"),
        "opportunity_id": r.opportunity_id,
        "platform": meta.get("platform", ""),
        "outcome_stage": meta.get("outcome_stage", "posted"),
        "utm_link": meta.get("utm_link", ""),
        "notes": meta.get("notes", ""),
        "deal_id": meta.get("deal_id"),
        "logged_at": r.recorded_at,
    }


@router.post("/outcomes", status_code=201)
def create_outcome(payload: QAOutcomeCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    opp_id = payload.opportunity_id
    client_id = ""
    if payload.approval_id is not None:
        item = db.get(InboxItemRecord, payload.approval_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Inbox item not found.")
        opp_id = opp_id or item.opportunity_id
        client_id = item.client_id
    opp = db.get(OpportunityRecord, opp_id) if opp_id else None
    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    client_id = client_id or opp.client_id
    stage = payload.outcome_stage
    row = OutcomeRecord(
        client_id=client_id,
        opportunity_id=opp.id,
        replied=stage in ("op_replied", "dm_started", "call_booked", "won"),
        call_booked=stage in ("call_booked", "won"),
        metadata_json={
            "approval_id": payload.approval_id,
            "platform": payload.platform,
            "outcome_stage": stage,
            "utm_link": payload.utm_link,
            "notes": payload.notes,
            "deal_id": payload.deal_id,
        },
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _outcome_dict(row)


@router.get("/digests")
def list_digests(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(SubstackDigest).order_by(SubstackDigest.created_at.desc()).limit(20)
    if entity_id:
        stmt = stmt.where(SubstackDigest.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": d.id,
            "entity_id": d.entity_id,
            "week_label": d.week_label,
            "title": d.title,
            "source_approval_ids": d.source_approval_ids_json,
            "markdown_draft": d.markdown_draft,
            "status": d.status,
            "created_at": d.created_at,
        }
        for d in rows
    ]


@router.post("/digests/generate")
def create_digest(
    payload: DigestGenerateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    digest = generate_weekly_digest(
        db,
        entity_id=payload.entity_id,
        week_label=payload.week_label,
        limit=payload.limit,
        approval_ids=payload.approval_ids,
    )
    return {
        "id": digest.id,
        "entity_id": digest.entity_id,
        "week_label": digest.week_label,
        "title": digest.title,
        "source_approval_ids": digest.source_approval_ids_json,
        "markdown_draft": digest.markdown_draft,
        "status": digest.status,
        "created_at": digest.created_at,
    }


class AutoFindRequest(BaseModel):
    query: str = Field(min_length=2)
    entity_id: str = "humble_solutions"
    scope: str = "all"
    auto_draft: bool = True
    limit_per_source: int = Field(default=3, ge=1, le=8)


@router.post("/auto-find")
def auto_find_live_threads(
    payload: AutoFindRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Search live public Q/A sources inside the app, score buyers, and auto-draft replies."""
    return InAppLiveFinder().search_and_triage(
        db,
        query=payload.query.strip(),
        entity_id=payload.entity_id,
        scope=payload.scope,
        auto_draft=payload.auto_draft,
        limit_per_source=payload.limit_per_source,
    )


@router.get("/strategy-plan")
def get_newbie_strategy_plan(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Return plain-English daily GTM plan, recommended keywords, and content ideas."""
    return build_newbie_strategy_plan(db, entity_id=entity_id).model_dump()


@router.post("/opportunities/{opp_id}/check-replies")
def check_opportunity_thread_activity(
    opp_id: int,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Inspect a public opportunity thread URL to check live reply/comment warmth."""
    opp = db.get(OpportunityRecord, opp_id)
    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    find = db.get(FindRecord, opp.find_id)
    thread_url = find.url if find else ""
    if not thread_url:
        return {"opportunity_id": opp.id, "reachable": False, "excerpt": "", "note": "No public URL recorded for this thread."}
    try:
        crawled = InternalBrowserCrawler().fetch_public_page(thread_url, prefer_chromium=False)
        return {
            "opportunity_id": opp.id,
            "reachable": not crawled.gated,
            "gated": crawled.gated,
            "gate_reason": crawled.gate_reason,
            "title": crawled.title,
            "excerpt": crawled.text[:600],
            "note": "Thread blocked by login wall; open directly in browser to check replies."
            if crawled.gated
            else "Live thread snapshot refreshed. Review excerpt and generate a follow-up if OP replied.",
        }
    except Exception as exc:  # noqa: BLE001
        return {"opportunity_id": opp.id, "reachable": False, "excerpt": "", "note": f"Check skipped: {str(exc)[:100]}"}
