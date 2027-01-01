"""Content machine routes (Sprints 7-8). Prefix /api/content. Every route is client-scoped.

Nothing here posts without a human approval. A post is ``sent`` only when Postiz confirms it with a
live URL. Not registered in main.py by this module; see the wiring notes in the sprint report.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import EntityRecord
from dashboard.api.auth import require_auth
from pillars.content.studio import competitors as comp
from pillars.content.studio import composer as cmp
from pillars.content.studio import overview as ov
from pillars.content.studio import planner as pln
from pillars.content.studio import posts as pst
from pillars.content.studio import results as res
from pillars.content.studio import scripts as scr
from pillars.content.studio import telegram as tg
from pillars.content.studio import topics as top
from pillars.content.studio import video as vid

router = APIRouter(prefix="/api/content", tags=["content"])
T = TypeVar("T")


def client_scope(client_id: str | None = Query(default=None), entity_id: str | None = Query(default=None), db: Session = Depends(get_db)) -> str:
    cid = (client_id or entity_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Pick a client first (client_id is required).")
    if db.get(EntityRecord, cid) is None:
        raise HTTPException(status_code=404, detail=f"Client '{cid}' not found.")
    return cid


def _run[T](db: Session, fn: Callable[[], T], *, commit: bool = True) -> T:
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
        # Keep held / issue notes written before the error (no partial sends happen before a ValueError).
        db.commit()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


Scope = Depends(client_scope)
DB = Depends(get_db)
Auth = Depends(require_auth)


# ---------------------------------------------------------------- overview


@router.get("/overview")
def get_overview(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return ov.overview(db, cid)


# ---------------------------------------------------------------- topics


class RankIn(BaseModel):
    limit: int = Field(default=10, ge=1, le=30)


class PickIn(BaseModel):
    topic_ids: list[int] = Field(default_factory=list)
    auto_top: int = Field(default=0, ge=0, le=10)


class TopicIn(BaseModel):
    title: str
    channel: str = "youtube"
    note: str = ""
    score: float = Field(default=7.0, ge=0.0, le=10.0)


class TrendingTopicsIn(BaseModel):
    niche: str = ""
    limit: int = Field(default=6, ge=1, le=12)


class WeeklyPlanIn(BaseModel):
    focus: str = ""
    platforms: list[str] = Field(default_factory=list)


@router.get("/topics")
def get_topics(week: str | None = None, status: str | None = None, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"week": top.week_label(), "topics": top.list_topics(db, cid, week=week, status=status)}


@router.post("/topics")
def post_topic(body: TopicIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: top.add_topic(db, cid, body.title, channel=body.channel, note=body.note, score=body.score))


@router.post("/topics/rank")
def post_rank(body: RankIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: top.rank_topics(db, cid, limit=body.limit))


@router.post("/topics/trending")
def post_trending_topics(body: TrendingTopicsIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: top.discover_trending_topics(db, cid, niche=body.niche, limit=body.limit))


@router.get("/weekly-plan")
def get_weekly_plan(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return pln.get_weekly_plan(db, cid)


@router.post("/weekly-plan")
def post_weekly_plan(body: WeeklyPlanIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: pln.generate_weekly_plan(db, cid, focus=body.focus, platforms=body.platforms or None))


@router.post("/topics/pick")
def post_pick(body: PickIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    if body.auto_top:
        return {"picked": _run(db, lambda: top.auto_pick_top(db, cid, body.auto_top))}
    return {"picked": _run(db, lambda: top.pick_topics(db, cid, body.topic_ids))}


@router.post("/topics/{topic_id}/skip")
def post_skip_topic(topic_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: top.skip_topic(db, cid, topic_id))


# ---------------------------------------------------------------- competitors


class CompetitorIn(BaseModel):
    platform: str = "youtube"
    profile_handle: str = ""
    profile_url: str = ""
    notes: str = ""


class PasteIn(BaseModel):
    text: str = ""
    rows: list[dict[str, Any]] = Field(default_factory=list)


class WatchIn(BaseModel):
    use_rss: bool = False


class SuggestCompetitorsIn(BaseModel):
    platform: str = "youtube"
    topic: str = ""
    limit: int = 8


@router.get("/competitors")
def get_competitors(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"competitors": comp.list_competitors(db, cid), "outliers": comp.list_outliers(db, cid)}


@router.post("/competitors/suggest")
def post_suggest_competitors(body: SuggestCompetitorsIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(
        db,
        lambda: comp.suggest_competitors(db, cid, platform=body.platform, topic=body.topic, limit=max(1, min(15, body.limit))),
    )


@router.post("/competitors")
def post_competitor(body: CompetitorIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: comp.competitor_dict(comp.add_competitor(db, cid, body.model_dump())))


@router.post("/competitors/practice")
def post_practice_competitors(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"added": _run(db, lambda: comp.add_practice_competitors(db, cid))}


@router.delete("/competitors/{competitor_id}")
def delete_competitor(competitor_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"deleted": _run(db, lambda: comp.delete_competitor(db, cid, competitor_id))}


@router.post("/competitors/{competitor_id}/videos")
def post_manual_videos(competitor_id: int, body: PasteIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    rows = body.rows or comp.parse_pasted_videos(body.text)
    if not rows:
        raise HTTPException(status_code=400, detail="Paste one video per line: link, views, title.")
    return _run(db, lambda: comp.add_manual_videos(db, cid, competitor_id, rows))


@router.post("/competitors/watch")
def post_watch(body: WatchIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: comp.run_competitor_watch(db, cid, use_rss=body.use_rss))


# ---------------------------------------------------------------- scripts


class ScriptIn(BaseModel):
    topic_id: int
    channel: str = "youtube"
    format_type: str | None = None
    note: str = ""


class ScriptEditIn(BaseModel):
    hooks: list[str] | None = None
    beats: list[dict[str, Any]] | None = None


@router.get("/scripts")
def get_scripts(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"scripts": scr.list_scripts(db, cid)}


@router.post("/scripts")
def post_script(body: ScriptIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: scr.script_dict(scr.write_script(db, cid, body.topic_id, channel=body.channel, format_type=body.format_type, note=body.note)))


@router.put("/scripts/{draft_id}")
def put_script(draft_id: int, body: ScriptEditIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: scr.script_dict(scr.update_script(db, cid, draft_id, hooks=body.hooks, beats=body.beats)))


# ---------------------------------------------------------------- videos


class VideoIn(BaseModel):
    draft_id: int
    mode: str = "ai_voice"
    camera_clip_path: str | None = None
    composition: str | None = None
    broll_query: str | None = None
    music_path: str | None = None


@router.get("/videos")
def get_videos(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"videos": vid.list_renders(db, cid), "media_modes": ov.media_modes()}


@router.get("/video-service/health")
def get_video_service_health(_u: str = Auth) -> dict[str, Any]:
    from pillars.content.media.render_client import RenderClient

    h = RenderClient().health()
    return {"healthy": h.healthy, "mode": h.mode, "status": h.status, "detail": h.detail}


@router.get("/videos/{job_id}/props")
def get_video_props(job_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    job = _run(db, lambda: vid.get_render(db, cid, job_id), commit=False)
    return vid.render_dict(job)


@router.get("/videos/{job_id}/file")
def get_video_file(job_id: int, kind: str = Query(default="video"), cid: str = Scope, db: Session = DB, _u: str = Auth) -> FileResponse:
    import os
    from pillars.content.media._util import media_root

    job = _run(db, lambda: vid.get_render(db, cid, job_id), commit=False)
    info = vid.render_dict(job)
    raw_path = info.get("thumbnail_path") if kind == "thumbnail" else info.get("video_path")
    if not raw_path:
        raise HTTPException(status_code=404, detail="No rendered file is available for this build yet.")
    target = Path(str(raw_path)).resolve()
    allowed_roots = [media_root().resolve()]
    render_out = os.environ.get("RENDER_OUT_DIR", "").strip()
    if render_out:
        allowed_roots.append(Path(render_out).resolve())
    allowed_roots.append((Path.cwd() / "data" / "renders" / "video").resolve())
    if not any(target == root or root in target.parents for root in allowed_roots):
        raise HTTPException(status_code=403, detail="File path is outside allowed media directories.")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Rendered file not found on disk.")
    media_type = "image/png" if kind == "thumbnail" else "video/mp4"
    return FileResponse(str(target), media_type=media_type, filename=target.name)


@router.post("/videos/upload")
async def post_upload(request: Request, filename: str = Query(...), cid: str = Scope, _u: str = Auth) -> dict[str, Any]:
    """Raw body upload of a camera clip (``Content-Type: application/octet-stream``)."""
    import io
    import tempfile

    spool = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)  # noqa: SIM115
    async for chunk in request.stream():
        spool.write(chunk)
    spool.seek(0)
    try:
        return vid.save_upload(cid, filename, spool if hasattr(spool, "read") else io.BytesIO(b""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        spool.close()


@router.post("/videos")
def post_video(body: VideoIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(
        db,
        lambda: vid.render_dict(
            vid.make_video(
                db,
                cid,
                body.draft_id,
                mode=body.mode,
                camera_clip_path=body.camera_clip_path,
                composition=body.composition,
                broll_query=body.broll_query,
                music_path=body.music_path,
            )
        ),
    )


# ---------------------------------------------------------------- written posts


class PostIn(BaseModel):
    kind: str
    topic_id: int | None = None
    script_id: int | None = None
    blocks: list[str] | None = None


class PostEditIn(BaseModel):
    blocks: list[str]


@router.get("/posts")
def get_posts(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"posts": pst.list_posts(db, cid)}


@router.post("/posts")
def post_post(body: PostIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: pst.post_dict(pst.build_written_post(db, cid, kind=body.kind, topic_id=body.topic_id, script_id=body.script_id, blocks=body.blocks)))


@router.put("/posts/{draft_id}")
def put_post(draft_id: int, body: PostEditIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: pst.post_dict(pst.update_post(db, cid, draft_id, body.blocks)))


# ---------------------------------------------------------------- composer


class AccountIn(BaseModel):
    platform: str
    handle: str
    label: str = ""


class ComposeIn(BaseModel):
    title: str = ""
    account_ids: list[int] = Field(default_factory=list)
    text: str = ""
    variants: dict[str, str] = Field(default_factory=dict)
    thread: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    repeat: str = "none"
    scheduled_for: str = ""
    media: dict[str, Any] = Field(default_factory=dict)
    source_draft_id: int | None = None


class ReasonIn(BaseModel):
    reason: str = ""


class LiveUrlIn(BaseModel):
    account_id: int
    live_url: str
    source: str = "manual"


@router.get("/accounts")
def get_accounts(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"accounts": cmp.list_accounts(db, cid)}


@router.post("/accounts")
def post_account(body: AccountIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.account_dict(cmp.add_account(db, cid, body.model_dump())))


@router.post("/composer/check")
def post_check(body: ComposeIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return cmp.validate(db, cid, cmp.normalize(body.model_dump()), require_date=bool(body.scheduled_for))


@router.post("/composer/drafts")
def post_draft(body: ComposeIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.schedule_dict(cmp.save_draft(db, cid, body.model_dump()), db))


@router.put("/composer/drafts/{schedule_id}")
def put_draft(schedule_id: int, body: ComposeIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.schedule_dict(cmp.save_draft(db, cid, body.model_dump(), schedule_id=schedule_id), db))


@router.post("/schedule/{schedule_id}/request-approval")
def post_request_approval(schedule_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    out = _run(db, lambda: cmp.schedule_post(db, cid, schedule_id))
    out.pop("telegram_payload", None)
    return out


@router.post("/schedule/{schedule_id}/approve")
def post_approve(schedule_id: int, cid: str = Scope, db: Session = DB, user: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.approve_and_publish(db, cid, schedule_id, by=user or "operator"))


@router.post("/schedule/{schedule_id}/reject")
def post_reject(schedule_id: int, body: ReasonIn, cid: str = Scope, db: Session = DB, user: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.reject(db, cid, schedule_id, body.reason, by=user or "operator"))


@router.post("/schedule/{schedule_id}/fix")
def post_fix(schedule_id: int, body: ReasonIn, cid: str = Scope, db: Session = DB, user: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.send_back_with_note(db, cid, schedule_id, body.reason, by=user or "operator"))


@router.post("/schedule/{schedule_id}/live-url")
def post_live_url(schedule_id: int, body: LiveUrlIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.confirm_live_url(db, cid, schedule_id, body.account_id, body.live_url, source=body.source))


@router.get("/schedule")
def get_schedule(start: str | None = None, end: str | None = None, status: str | None = None, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return {"items": cmp.list_schedule(db, cid, start=start, end=end, status=status)}


@router.get("/schedule/{schedule_id}")
def get_schedule_item(schedule_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: cmp.get_schedule(db, cid, schedule_id), commit=False)


@router.get("/schedule/{schedule_id}/telegram-preview")
def get_telegram_preview(schedule_id: int, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    item = _run(db, lambda: cmp.get_schedule(db, cid, schedule_id), commit=False)
    from core.db.models import ContentScheduleItem, InboxItemRecord

    row = db.get(ContentScheduleItem, schedule_id)
    payload = ((row.postiz_payload_json or {}).get("telegram") or {}).get("payload") if row else None
    if payload is None and row is not None:
        compose = (row.postiz_payload_json or {}).get("compose") or {}
        check = cmp.validate(db, cid, compose, require_date=False)
        inbox = db.get(InboxItemRecord, row.approval_id) if row.approval_id else InboxItemRecord(client_id=cid, pillar="content", confidence=0.8)
        payload = tg.approval_message(db, cid, row, inbox, check)["payload"]
        return {"schedule_id": item["id"], "payload": payload, "sent": False, "note": "Live preview of the approval card. Press Schedule to send it."}
    return {"schedule_id": item["id"], "payload": payload, "sent": False, "note": "Preview of the approval card."}


# ---------------------------------------------------------------- results & pause rules


@router.post("/results/run")
def post_results(cid: str = Scope, db: Session = DB, _u: str = Auth, force: bool = Query(default=False)) -> dict[str, Any]:
    return _run(db, lambda: res.run_results_reader(db, cid, force=force))


@router.get("/results")
def get_results(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return res.results_overview(db, cid)


@router.get("/pause-rules")
def get_pause_rules(cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    return ov.pause_rules_status(db, cid)


@router.post("/pause-rules/resume")
def post_resume_pause_rules(body: ReasonIn, cid: str = Scope, db: Session = DB, user: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: ov.resume_pause_rules(db, cid, reason=body.reason, by=user or "operator"))


@router.post("/pause-rules/reviews/{inbox_id}/acknowledge")
def post_acknowledge_review(inbox_id: int, cid: str = Scope, db: Session = DB, user: str = Auth) -> dict[str, Any]:
    return _run(db, lambda: ov.acknowledge_review(db, cid, inbox_id, by=user or "operator"))


# ---------------------------------------------------------------- telegram callback (for the bot webhook)


class CallbackIn(BaseModel):
    data: str
    chat_id: str | None = None
    reply_text: str | None = None
    reply_to_text: str | None = None


@router.post("/telegram/callback")
def post_telegram_callback(body: CallbackIn, cid: str = Scope, db: Session = DB, _u: str = Auth) -> dict[str, Any]:
    if body.reply_to_text is not None:
        return _run(db, lambda: tg.handle_text_reply(db, body.reply_text or "", body.reply_to_text or "", client_id=cid))
    return _run(db, lambda: tg.handle_callback(db, body.data, chat_id=body.chat_id, client_id=cid))
