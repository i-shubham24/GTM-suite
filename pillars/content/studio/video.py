"""Video: camera track (uploaded raw clip) and AI voice track, via ``pillars.content.media.build_video``.

The full ``MediaBuildResult`` is stored in ``content_render_jobs.plan_json["result"]`` and the row's
status is exactly the result status (rendered | practice_not_rendered | render_failed | blocked).
Nothing here ever upgrades a result: ``publishable`` and ``publish_blockers`` come from the toolkit.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy.orm import Session

from core.db.models import ContentRenderJob
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.content.interfaces import ContentDraftSpec
from pillars.content.media import MediaAdapters, MediaBuildResult, build_video
from pillars.content.media._util import media_root
from pillars.content.studio.common import iso, platform_label
from pillars.content.studio.scripts import get_script, script_dict

ALLOWED_CLIP_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
MAX_CLIP_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
SPEC_CHANNELS = {"youtube", "tiktok", "instagram", "linkedin", "x"}


def uploads_dir(client_id: str) -> Path:
    d = media_root() / "uploads" / re.sub(r"[^a-z0-9_]", "_", client_id.lower())
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_upload(client_id: str, filename: str, stream: BinaryIO | Any, *, chunk: int = 1024 * 1024) -> dict[str, Any]:
    """Save a raw camera clip under the media root (so the render server can read it)."""
    cid = require_client_id(client_id)
    name = Path(filename or "clip.mp4").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_CLIP_EXT:
        raise ValueError(f"Upload a video file ({', '.join(sorted(ALLOWED_CLIP_EXT))}).")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name).stem)[:80] or "clip"
    dest = uploads_dir(cid) / f"{safe}{ext}"
    n = 1
    while dest.exists():
        dest = uploads_dir(cid) / f"{safe}_{n}{ext}"
        n += 1
    size = 0
    with dest.open("wb") as fh:
        while True:
            data = stream.read(chunk)
            if not data:
                break
            size += len(data)
            if size > MAX_CLIP_BYTES:
                fh.close()
                dest.unlink(missing_ok=True)
                raise ValueError("The clip is larger than 2 GB.")
            fh.write(data)
    if size == 0:
        dest.unlink(missing_ok=True)
        raise ValueError("The uploaded file is empty.")
    return {"path": str(dest), "name": dest.name, "bytes": size}


def _clip_allowed(client_id: str, path: str) -> bool:
    try:
        Path(path).resolve().relative_to(uploads_dir(client_id).resolve())
        return True
    except ValueError:
        return False


def make_video(
    db: Session,
    client_id: str,
    draft_id: int,
    *,
    mode: str = "ai_voice",
    camera_clip_path: str | None = None,
    composition: str | None = None,
    broll_query: str | None = None,
    music_path: str | None = None,
    adapters: MediaAdapters | None = None,
    force_practice: bool = False,
    work_dir: str | Path | None = None,
) -> ContentRenderJob:
    cid = require_client_id(client_id)
    if mode not in ("camera", "ai_voice"):
        raise ValueError("Pick camera or ai_voice.")
    d = get_script(db, cid, draft_id)
    s = script_dict(d)
    if mode == "camera" and camera_clip_path and not _clip_allowed(cid, camera_clip_path):
        raise PermissionError("Use a clip uploaded for this client.")
    channel = s["channel"] if s["channel"] in SPEC_CHANNELS else "instagram"
    spec = ContentDraftSpec(
        entity_id=cid, channel=channel, format_type=s["format_type"], hooks=s["hooks"], script_body=s["script_text"],
        fact_check_passed=bool(s["fact_check"].get("passed", False)),
    )
    kwargs: dict[str, Any] = {
        "mode": mode,
        "camera_clip_path": camera_clip_path,
        "adapters": adapters,
        "force_practice": force_practice,
        "work_dir": work_dir,
    }
    if composition:
        kwargs["composition"] = composition
    if broll_query:
        kwargs["broll_query"] = broll_query
    if music_path:
        kwargs["music_path"] = music_path
    result: MediaBuildResult = build_video(spec, **kwargs)  # type: ignore[arg-type]
    job = ContentRenderJob(
        entity_id=cid, channel=s["channel"], title=(s["hooks"][0] if s["hooks"] else s["topic"])[:256], render_mode=mode,
        manifest_path=(result.props_path or "")[:512], status=result.status,
        plan_json={"draft_id": d.id, "topic_id": s["topic_id"], "camera_clip_path": camera_clip_path or "", "result": result.model_dump(mode="json")},
    )
    db.add(job)
    db.flush()
    return job


def render_dict(j: ContentRenderJob) -> dict[str, Any]:
    plan = j.plan_json or {}
    r = plan.get("result") or {}
    return {
        "id": j.id,
        "draft_id": plan.get("draft_id"),
        "topic_id": plan.get("topic_id"),
        "channel": j.channel,
        "channel_label": platform_label(j.channel),
        "title": j.title,
        "mode": j.render_mode,
        "status": j.status,
        "rendered": bool(r.get("rendered", False)),
        "publishable": bool(r.get("publishable", False)),
        "publish_blockers": list(r.get("publish_blockers") or []),
        "blocked_reason": r.get("blocked_reason", ""),
        "warnings": list(r.get("warnings") or []),
        "steps": [{"name": s.get("name"), "mode": s.get("mode"), "provider": s.get("provider", ""), "executed": bool(s.get("executed")), "detail": s.get("detail", ""), "error": s.get("error", ""), "fallback_from": s.get("fallback_from", "")} for s in r.get("steps") or []],
        "video_path": r.get("video_path"),
        "props_path": r.get("props_path"),
        "props": r.get("props") or {},
        "composition": r.get("composition", ""),
        "duration_sec": (r.get("render") or {}).get("duration_sec"),
        "thumbnail_path": ((r.get("thumbnail") or {}).get("png_path")),
        "created_at": iso(j.created_at),
    }


def list_renders(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    return [render_dict(j) for j in db.scalars(scoped_select(ContentRenderJob, cid).order_by(ContentRenderJob.id.desc()).limit(limit)).all()]


def get_render(db: Session, client_id: str, job_id: int) -> ContentRenderJob:
    j = verify_client_record(db, ContentRenderJob, job_id, require_client_id(client_id))
    if j is None:
        raise KeyError("Video build not found.")
    return j
