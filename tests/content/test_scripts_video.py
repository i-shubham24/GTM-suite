"""Scripts (hooks, beats, fact check block) and video render honesty."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from ct_helpers import CID, OTHER, topic
from sqlalchemy.orm import Session

from core.db.models import ContentRenderJob
from pillar2_content.media import MediaBuildResult, MediaStep, select_adapters
from pillar2_content.studio import scripts as scr
from pillar2_content.studio import video as vid


def test_script_has_three_hooks_timed_beats_and_passes_fact_check(db: Session) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], channel="youtube", prefer_real=False)
    s = scr.script_dict(d)
    assert len(s["hooks"]) == 3 and len(s["hook_scores"]) == 3
    assert [b["start"] for b in s["beats"]] == [0, 3, 15, 35, 45]
    assert s["fact_check"]["passed"] is True and s["status"] == "ready"
    assert "\u2014" not in s["script_text"]


def test_unverified_claim_blocks_script_and_render(db: Session, tmp_path: Path) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    scr.update_script(db, CID, d.id, hooks=["Guaranteed results in a week, risk-free."], prefer_real=False)
    s = scr.script_dict(d)
    assert s["status"] == "blocked" and "Unverified claim" in s["blocked_reason"]
    job = vid.make_video(db, CID, d.id, mode="ai_voice", adapters=select_adapters(force_practice=True), work_dir=tmp_path / "w")
    r = vid.render_dict(job)
    assert r["status"] == "blocked" and r["rendered"] is False and r["publishable"] is False
    # a human edit that removes the claim unblocks it
    scr.update_script(db, CID, d.id, hooks=["Most teams fix the symptom, not the cause."], prefer_real=False)
    assert scr.script_dict(d)["status"] == "ready"


def test_practice_render_is_never_publishable(db: Session, tmp_path: Path) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    job = vid.make_video(db, CID, d.id, mode="ai_voice", adapters=select_adapters(force_practice=True), work_dir=tmp_path / "w")
    r = vid.render_dict(job)
    assert job.status == "practice_not_rendered" == r["status"]
    assert r["rendered"] is False and r["publishable"] is False and r["video_path"] is None
    blockers = " ".join(r["publish_blockers"])
    assert "silent practice track" in blockers and "estimated" in blockers
    assert {s["name"] for s in r["steps"]} >= {"voice", "captions", "render"}


def test_stored_result_is_never_upgraded(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    fake = MediaBuildResult(status="rendered", mode="ai_voice", channel="youtube", format_type="short_video", rendered=True, publishable=False,
                            publish_blockers=["Captions are estimated from the script, not transcribed."], steps=[MediaStep(name="captions", mode="estimated")], video_path="/x.mp4")
    monkeypatch.setattr(vid, "build_video", lambda *a, **k: fake)
    r = vid.render_dict(vid.make_video(db, CID, d.id))
    assert r["rendered"] is True and r["publishable"] is False and r["publish_blockers"]


def test_camera_track_needs_this_clients_upload(db: Session, tmp_path: Path) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    with pytest.raises(ValueError):
        vid.save_upload(CID, "notes.txt", io.BytesIO(b"x"))
    up = vid.save_upload(CID, "raw clip.mp4", io.BytesIO(b"\x00" * 2048))
    assert Path(up["path"]).is_file() and up["bytes"] == 2048
    other = vid.save_upload(OTHER, "theirs.mp4", io.BytesIO(b"\x00" * 10))
    with pytest.raises(PermissionError):
        vid.make_video(db, CID, d.id, mode="camera", camera_clip_path=other["path"])
    blocked = vid.make_video(db, CID, d.id, mode="camera", camera_clip_path=None)
    assert blocked.status == "blocked"
    assert db.query(ContentRenderJob).filter_by(entity_id=OTHER).count() == 0
