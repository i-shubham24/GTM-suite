"""Pillar 2 (Content & Social Media Engine) API routes."""

from __future__ import annotations

import re
import statistics
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.browser import InternalBrowserCrawler
from core.config import get_settings
from core.db.connection import get_db
from core.db.models import (
    ContentCompetitor,
    ContentOutlier,
    ContentQuestion,
    ContentRenderJob,
    ContentScheduleItem,
    ContentStyleSample,
    ContentTrend,
)
from dashboard.api.auth import require_auth
from pillar2_content.competitor_decoder import CompetitorDecoder, CompetitorVideoSample
from pillar2_content.interfaces import ContentDraftSpec, TrendTopic, VideoRenderConfig
from pillar2_content.researcher import ContentResearcher
from pillar2_content.script_studio import ScriptStudio
from pillar2_content.video_producer import VideoProducer

router = APIRouter(prefix="/api/pillar2", tags=["pillar2"])


class ResearchRunRequest(BaseModel):
    entity_id: str = "humble_solutions"
    target_channel: str = "youtube"
    seed_signals: list[str] = Field(default_factory=list)
    limit: int = Field(default=6, ge=1, le=20)


class CompetitorDecodeRequest(BaseModel):
    entity_id: str = "humble_solutions"
    handles: list[str] = Field(default_factory=lambda: ["@agency_growth_lab"])
    samples: list[CompetitorVideoSample] | None = None


class ScriptGenerateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    topic: TrendTopic
    queue_for_approval: bool = True
    format_override: str | None = None
    style_notes: str = ""


class VideoPlanRequest(BaseModel):
    draft: ContentDraftSpec
    config: VideoRenderConfig = Field(default_factory=VideoRenderConfig)
    title: str = ""


class CompetitorCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    platform: str = "youtube"
    profile_handle: str
    profile_url: str = ""
    median_views_24h: int = Field(default=5000, ge=1)
    notes: str = ""


class StyleSampleCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    channel: str = "linkedin"
    title: str = "Founder Voice Sample"
    sample_text: str


class ScheduleCreateRequest(BaseModel):
    entity_id: str = "humble_solutions"
    approval_id: int | None = None
    channel: str = "youtube"
    format_type: str = "short_video"
    title: str
    scheduled_for: str = "2026-12-30T10:00"
    script_body: str = ""
    hook: str = ""


class ScheduleMetricsPatchRequest(BaseModel):
    status: str | None = None
    views_48h: int | None = Field(default=None, ge=0)
    clicks_48h: int | None = Field(default=None, ge=0)
    leads_7d: int | None = Field(default=None, ge=0)


@router.get("/trends")
def list_trends(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentTrend).order_by(ContentTrend.created_at.desc()).limit(30)
    if entity_id:
        stmt = stmt.where(ContentTrend.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "channel": r.channel,
            "topic": r.topic,
            "score": r.outlier_score,
            "metadata": r.metadata_json,
        }
        for r in rows
    ]


@router.get("/questions")
def list_questions(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentQuestion).order_by(ContentQuestion.demand_score.desc()).limit(30)
    if entity_id:
        stmt = stmt.where(ContentQuestion.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "source_platform": r.source_platform,
            "question_text": r.question_text,
            "demand_score": r.demand_score,
        }
        for r in rows
    ]


@router.post("/research/run")
def run_content_research(
    payload: ResearchRunRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    researcher = ContentResearcher(db)
    topics = researcher.discover_trends(
        entity_id=payload.entity_id,
        limit=payload.limit,
        target_channel=payload.target_channel,
        seed_signals=payload.seed_signals,
    )
    return {"discovered": len(topics), "topics": [t.model_dump() for t in topics]}


@router.post("/competitors/decode")
def decode_competitors(
    payload: CompetitorDecodeRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    decoder = CompetitorDecoder(db)
    outliers = decoder.scan_outliers(
        handles=payload.handles,
        samples=payload.samples,
        entity_id=payload.entity_id,
    )
    return [o.model_dump() for o in outliers]


@router.post("/scripts/generate")
def generate_script(
    payload: ScriptGenerateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    spec = ScriptStudio(db).generate_script(
        entity_id=payload.entity_id,
        topic=payload.topic,
        queue_for_approval=payload.queue_for_approval,
        format_override=payload.format_override,
        style_notes=payload.style_notes,
    )
    return spec.model_dump()


@router.post("/questions/import")
def import_qa_questions(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    imported = ContentResearcher(db).import_pillar3_questions(entity_id=entity_id)
    return {"imported": imported}


@router.delete("/trends/{trend_id}")
def delete_trend(trend_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(ContentTrend, trend_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Trend not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": trend_id}


@router.get("/competitors")
def list_competitors(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentCompetitor).order_by(ContentCompetitor.id.desc())
    if entity_id:
        stmt = stmt.where(ContentCompetitor.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "platform": r.platform,
            "profile_handle": r.profile_handle,
            "profile_url": r.profile_url,
            "median_views_24h": r.median_views_24h,
            "notes": r.notes,
        }
        for r in rows
    ]


@router.post("/competitors", status_code=201)
def create_competitor(payload: CompetitorCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = ContentCompetitor(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "platform": row.platform,
        "profile_handle": row.profile_handle,
        "profile_url": row.profile_url,
        "median_views_24h": row.median_views_24h,
        "notes": row.notes,
    }


@router.delete("/competitors/{comp_id}")
def delete_competitor(comp_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(ContentCompetitor, comp_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Competitor not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": comp_id}


@router.post("/competitors/{comp_id}/crawl")
def crawl_competitor_profile(comp_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(ContentCompetitor, comp_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Competitor not found.")
    if not row.profile_url:
        raise HTTPException(status_code=400, detail="Competitor has no profile URL.")
    try:
        crawled = InternalBrowserCrawler().fetch_public_page(row.profile_url, prefer_chromium=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Competitor crawl failed: {exc}") from exc
    return {
        "id": row.id,
        "profile_handle": row.profile_handle,
        "url": crawled.url,
        "title": crawled.title,
        "excerpt": crawled.text[:1200],
        "engine": crawled.engine,
        "load_ms": crawled.load_ms,
        "gated": crawled.gated,
        "gate_reason": crawled.gate_reason,
    }


@router.post("/competitors/{comp_id}/pull-rss")
def pull_competitor_rss(comp_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    """Pull latest public videos from a YouTube channel RSS feed and flag viral outliers."""
    row = db.get(ContentCompetitor, comp_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Competitor not found.")

    url = (row.profile_url or "").strip()
    if not url and row.profile_handle:
        handle = row.profile_handle.lstrip("@").strip()
        url = f"https://www.youtube.com/@{handle}"
    if not url:
        raise HTTPException(status_code=400, detail="Competitor has no YouTube channel URL or handle.")

    channel_id = ""
    match_cid = re.search(r"channel_id=([A-Za-z0-9_-]{12,})|/channel/([A-Za-z0-9_-]{12,})", url)
    if match_cid:
        channel_id = match_cid.group(1) or match_cid.group(2)
    else:
        try:
            html_resp = httpx.get(url, timeout=10.0, follow_redirects=True, headers={"User-Agent": "GTMSuiteRSS/0.1"})
            cid_match = re.search(r'"externalId":"(UC[A-Za-z0-9_-]{18,})"|channel_id=(UC[A-Za-z0-9_-]{18,})', html_resp.text)
            if cid_match:
                channel_id = cid_match.group(1) or cid_match.group(2)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Could not resolve YouTube channel ID: {exc}") from exc

    if not channel_id:
        raise HTTPException(status_code=422, detail="Could not resolve YouTube channel ID from URL; paste /channel/UC... URL.")

    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    rss_resp = httpx.get(feed_url, timeout=10.0, headers={"User-Agent": "GTMSuiteRSS/0.1"})
    rss_resp.raise_for_status()
    root = ET.fromstring(rss_resp.text)
    ns = {"atom": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/"}

    entries = root.findall("atom:entry", ns)[:15]
    raw_videos: list[dict] = []
    for entry in entries:
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        v_url = str(link_el.attrib.get("href", "")) if link_el is not None else ""
        stats = entry.find(".//media:statistics", ns)
        views = int(stats.attrib.get("views", "0")) if stats is not None else 0
        raw_videos.append({"title": title, "url": v_url, "views": views})

    non_zero_views = [v["views"] for v in raw_videos if v["views"] > 0]
    if non_zero_views:
        baseline = max(1, int(statistics.median(non_zero_views)))
        row.median_views_24h = baseline
    else:
        baseline = max(1, row.median_views_24h or 1)

    pulled: list[dict] = []
    outliers_saved = 0
    for vid in raw_videos:
        views = vid["views"]
        mult = round(views / baseline, 2) if non_zero_views else 0.0
        if non_zero_views and mult >= 2.5 and vid["title"]:
            db.add(
                ContentOutlier(
                    entity_id=row.entity_id,
                    profile_handle=row.profile_handle,
                    platform="youtube",
                    video_title=vid["title"][:500],
                    video_url=vid["url"],
                    views_24h=views,
                    outlier_multiplier=mult,
                    hook_pattern="Live YouTube RSS Outlier",
                    format_notes=f"Pulled live via {feed_url} (median={baseline})",
                )
            )
            outliers_saved += 1
        pulled.append({"title": vid["title"], "url": vid["url"], "views": views, "multiplier": mult})

    db.commit()

    return {
        "channel_id": channel_id,
        "feed_url": feed_url,
        "channel_median_views": baseline,
        "videos_pulled": len(pulled),
        "outliers_saved": outliers_saved,
        "videos": pulled,
    }


@router.get("/outliers")
def list_outliers(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentOutlier).order_by(ContentOutlier.created_at.desc()).limit(30)
    if entity_id:
        stmt = stmt.where(ContentOutlier.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "profile_handle": r.profile_handle,
            "platform": r.platform,
            "video_title": r.video_title,
            "video_url": r.video_url,
            "views_24h": r.views_24h,
            "outlier_multiplier": r.outlier_multiplier,
            "hook_pattern": r.hook_pattern,
            "format_notes": r.format_notes,
        }
        for r in rows
    ]


@router.get("/style-samples")
def list_style_samples(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentStyleSample).order_by(ContentStyleSample.created_at.desc()).limit(20)
    if entity_id:
        stmt = stmt.where(ContentStyleSample.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {"id": r.id, "channel": r.channel, "title": r.title, "sample_text": r.sample_text}
        for r in rows
    ]


@router.post("/style-samples", status_code=201)
def create_style_sample(payload: StyleSampleCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = ContentStyleSample(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "channel": row.channel, "title": row.title, "sample_text": row.sample_text}


@router.delete("/style-samples/{sample_id}")
def delete_style_sample(sample_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(ContentStyleSample, sample_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Style sample not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": sample_id}


@router.get("/video/jobs")
def list_video_jobs(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentRenderJob).order_by(ContentRenderJob.created_at.desc()).limit(20)
    if entity_id:
        stmt = stmt.where(ContentRenderJob.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "channel": r.channel,
            "title": r.title,
            "render_mode": r.render_mode,
            "manifest_path": r.manifest_path,
            "plan": r.plan_json,
            "status": r.status,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/video/plan")
def create_video_plan(
    payload: VideoPlanRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    producer = VideoProducer()
    manifest = producer.render(payload.draft, payload.config)
    plan = producer.build_render_plan(payload.draft, payload.config, f"{payload.draft.channel}_output.mp4")
    postiz_payload = producer.build_postiz_payload(payload.draft)

    job = ContentRenderJob(
        entity_id=payload.draft.entity_id,
        channel=payload.draft.channel,
        title=payload.title or f"{payload.draft.channel.title()} Camera Render",
        render_mode=payload.config.mode,
        manifest_path=manifest,
        plan_json=plan,
        status="ready_manifest",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "job_id": job.id,
        "manifest_path": manifest,
        "plan": plan,
        "postiz_payload": postiz_payload,
    }


@router.post("/video/render-real")
def render_real_video_assets(
    payload: VideoPlanRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Generate timed .srt captions + voice script immediately and run edge-tts/ffmpeg if installed."""
    producer = VideoProducer()
    assets = producer.render_subtitles_and_assets(payload.draft, payload.config)
    postiz_payload = producer.build_postiz_payload(payload.draft)

    job = ContentRenderJob(
        entity_id=payload.draft.entity_id,
        channel=payload.draft.channel,
        title=payload.title or f"{payload.draft.channel.title()} Camera Render",
        render_mode=payload.config.mode,
        manifest_path=assets["manifest_path"],
        plan_json=assets["plan"],
        status="mp4_rendered" if assets["executed_local_media"] else "srt_ready",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "job_id": job.id,
        "status": job.status,
        "srt_download_url": f"/api/pillar2/renders/{assets['srt_filename']}",
        "voiceover_download_url": f"/api/pillar2/renders/{assets['voiceover_filename']}",
        "mp4_download_url": f"/api/pillar2/renders/{assets['mp4_filename']}" if assets["mp4_filename"] else None,
        "executed_local_media": assets["executed_local_media"],
        "note": assets["note"],
        "postiz_payload": postiz_payload,
    }


@router.get("/renders/{filename}")
def download_render_artifact(filename: str, _user: str = Depends(require_auth)) -> FileResponse:
    """Serve safely scoped SRT/MP4/TXT files generated inside data/renders."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    renders_dir = (get_settings().data_dir / "renders").resolve()
    target = (renders_dir / filename).resolve()
    if target.parent != renders_dir or not target.exists():
        raise HTTPException(status_code=404, detail="Render artifact not found.")
    return FileResponse(path=target, filename=filename)


@router.get("/schedule")
def list_schedule(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = select(ContentScheduleItem).order_by(ContentScheduleItem.id.desc()).limit(40)
    if entity_id:
        stmt = stmt.where(ContentScheduleItem.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "approval_id": r.approval_id,
            "channel": r.channel,
            "format_type": r.format_type,
            "title": r.title,
            "scheduled_for": r.scheduled_for,
            "status": r.status,
            "views_48h": r.views_48h,
            "clicks_48h": r.clicks_48h,
            "leads_7d": r.leads_7d,
            "postiz_payload": r.postiz_payload_json,
        }
        for r in rows
    ]


@router.post("/schedule", status_code=201)
def create_schedule_item(payload: ScheduleCreateRequest, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    postiz = {
        "channel": payload.channel,
        "format_type": payload.format_type,
        "content": payload.script_body,
        "hook": payload.hook,
        "schedule_at": payload.scheduled_for,
    }
    row = ContentScheduleItem(
        entity_id=payload.entity_id,
        approval_id=payload.approval_id,
        channel=payload.channel,
        format_type=payload.format_type,
        title=payload.title,
        scheduled_for=payload.scheduled_for,
        status="scheduled",
        postiz_payload_json=postiz,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "approval_id": row.approval_id,
        "channel": row.channel,
        "format_type": row.format_type,
        "title": row.title,
        "scheduled_for": row.scheduled_for,
        "status": row.status,
        "views_48h": row.views_48h,
        "clicks_48h": row.clicks_48h,
        "leads_7d": row.leads_7d,
        "postiz_payload": row.postiz_payload_json,
    }


@router.patch("/schedule/{item_id}")
def update_schedule_metrics(
    item_id: int,
    payload: ScheduleMetricsPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    row = db.get(ContentScheduleItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule item not found.")
    if payload.status is not None:
        row.status = payload.status
    if payload.views_48h is not None:
        row.views_48h = payload.views_48h
    if payload.clicks_48h is not None:
        row.clicks_48h = payload.clicks_48h
    if payload.leads_7d is not None:
        row.leads_7d = payload.leads_7d
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "status": row.status,
        "views_48h": row.views_48h,
        "clicks_48h": row.clicks_48h,
        "leads_7d": row.leads_7d,
    }


@router.post("/schedule/{item_id}/publish")
def dispatch_schedule_item(item_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    """Push scheduled slot via Connector.send() (Postiz), marking sent ONLY when Postiz confirms."""
    from core.connectors.factory import resolve_connector

    row = db.get(ContentScheduleItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule item not found.")

    from core.workflow.accuracy import SendingStopped, assert_send_allowed

    try:
        assert_send_allowed(db, row.entity_id, "content_competitor_watch")
    except SendingStopped as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    conn = resolve_connector(db, row.entity_id, "postiz")
    res = conn.send(client_id=row.entity_id, payload=row.postiz_payload_json or {})
    if res.confirmed and res.send_mode == "api":
        row.status = "sent"
        dispatched_remote = True
        detail = res.detail
    else:
        row.status = "handed_off"
        dispatched_remote = False
        detail = res.detail or "Postiz not in real mode: marked handed_off for manual posting."

    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "dispatched_remote": dispatched_remote, "detail": detail}


@router.delete("/schedule/{item_id}")
def delete_schedule_item(item_id: int, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    row = db.get(ContentScheduleItem, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule item not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": item_id}
