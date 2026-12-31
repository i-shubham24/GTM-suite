from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from pillars.content.media import thumbnail as thumb_mod
from pillars.content.media.autocut import (
    AutoEditorCutter,
    PracticeCutter,
    select_autocutter,
)
from pillars.content.media.thumbnail import (
    build_thumbnail_spec,
    render_thumbnail,
    thumbnail_title,
)

# ---------------------------------------------------------------------------
# auto cut
# ---------------------------------------------------------------------------


def test_select_autocutter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    assert isinstance(select_autocutter(), PracticeCutter)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: "/bin/auto-editor" if name == "auto-editor" else None)
    assert isinstance(select_autocutter(), AutoEditorCutter)
    assert isinstance(select_autocutter(force_practice=True), PracticeCutter)


def test_auto_editor_cut_runs_command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_tools: None) -> None:
    clip = tmp_path / "raw.mp4"
    clip.write_bytes(b"raw")
    seen: dict = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["timeout"] = cmd, kwargs.get("timeout")
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"cut")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    res = AutoEditorCutter(binary="/bin/auto-editor").cut(clip, tmp_path / "out")
    assert res.executed is True and res.mode == "local"
    assert Path(res.output_path).read_bytes() == b"cut"
    assert seen["cmd"][0] == "/bin/auto-editor" and seen["cmd"][1] == str(clip)
    assert "--no-open" in seen["cmd"] and "audio:threshold=4%" in seen["cmd"]
    assert seen["timeout"] and seen["timeout"] > 0


def test_auto_editor_failure_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    clip = tmp_path / "raw.mp4"
    clip.write_bytes(b"raw")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 2, "", "bad file"))
    with pytest.raises(RuntimeError, match="auto-editor exited"):
        AutoEditorCutter(binary="/bin/auto-editor").cut(clip, tmp_path)


def test_auto_editor_missing_clip(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        AutoEditorCutter(binary="/bin/auto-editor").cut(tmp_path / "nope.mp4", tmp_path)


def test_practice_cut_is_passthrough(tmp_path: Path, no_tools: None) -> None:
    clip = tmp_path / "raw.mp4"
    clip.write_bytes(b"raw")
    res = PracticeCutter().cut(clip, tmp_path)
    assert res.executed is False and res.mode == "practice"
    assert res.output_path == str(clip)


# ---------------------------------------------------------------------------
# thumbnail
# ---------------------------------------------------------------------------


def test_thumbnail_title_is_short_and_plain() -> None:
    title = thumbnail_title("Stop wasting money \u2014 three checks before you hire any dev agency for your shop")
    assert "\u2014" not in title and "\u2013" not in title
    assert len(title.split()) <= 9
    assert thumbnail_title("Hire well.") == "Hire well"
    assert thumbnail_title("", "") == "Watch this"


def test_thumbnail_spec_sizes() -> None:
    assert (build_thumbnail_spec(hook="x", channel="youtube", format_type="long_video").width, ) == (1280,)
    vertical = build_thumbnail_spec(hook="x", channel="tiktok", format_type="short_video")
    assert (vertical.width, vertical.height, vertical.layout) == (1080, 1920, "text_center")
    li = build_thumbnail_spec(hook="x", channel="linkedin", format_type="short_video")
    assert (li.width, li.height, li.layout) == (1280, 720, "text_left_face_right")


def test_render_thumbnail_without_pillow_returns_spec_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(thumb_mod, "pillow_available", lambda: False)
    spec = build_thumbnail_spec(hook="Hire well", channel="youtube", format_type="long_video")
    res = render_thumbnail(spec, tmp_path / "t.png")
    assert res.rendered is False and res.png_path is None and res.mode == "skipped"
    assert not (tmp_path / "t.png").exists()
    assert res.spec.title == "Hire well"


def test_render_thumbnail_with_pillow(tmp_path: Path) -> None:
    image = pytest.importorskip("PIL.Image")
    frame = tmp_path / "frame.png"
    image.new("RGB", (640, 360), (200, 100, 50)).save(frame)
    spec = build_thumbnail_spec(hook="Three checks before you hire", channel="youtube", format_type="long_video",
                                source_frame_path=str(frame))
    res = render_thumbnail(spec, tmp_path / "thumb.png")
    assert res.rendered is True and res.mode == "local"
    assert "camera frame" in res.detail
    with image.open(res.png_path) as img:
        assert img.size == (1280, 720)
