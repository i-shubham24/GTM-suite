from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from media_fakes import FakeResponse, Recorder

from pillar2_content.media.models import CaptionWord, VideoProps
from pillar2_content.media.render_client import (
    PracticeRenderClient,
    RenderClient,
    composition_for,
    select_render_client,
)


def _props() -> VideoProps:
    return VideoProps(hook_text="Hook", captions=[CaptionWord(word="Hi", start=0, end=0.3)], voiceover_src="/m/v.wav")


def test_composition_for_channels() -> None:
    assert composition_for("tiktok", "short_video") == "Vertical916"
    assert composition_for("instagram", "short_video") == "Vertical916"
    assert composition_for("youtube", "short_video") == "Vertical916"
    assert composition_for("youtube", "long_video") == "Landscape169"
    assert composition_for("linkedin", "short_video") == "Square11"
    assert composition_for("x", "short_video") == "Landscape169"


def test_props_payload_is_camel_case() -> None:
    payload = _props().to_payload()
    assert payload["hookText"] == "Hook"
    assert payload["voiceoverSrc"] == "/m/v.wav"
    assert payload["hookDurationSec"] == 3.0
    assert payload["brand"] == {"canvas": "#eef2ff", "ink": "#111827", "accent": "#8ea9f8",
                                "coral": "#e17066", "black": "#0d0e12"}
    assert "hook_text" not in payload


def test_health_ok_and_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "get", Recorder(FakeResponse(200, {"ok": True})))
    assert RenderClient(base_url="http://svc:1").health().healthy is True
    monkeypatch.setattr(httpx, "get", Recorder(httpx.ConnectError("refused")))
    h = RenderClient(base_url="http://svc:1").health()
    assert h.healthy is False and "not reachable" in h.detail


def test_render_success_verifies_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    video = tmp_path / "out.mp4"
    video.write_bytes(b"\x00mp4")
    rec = Recorder(FakeResponse(200, {"outFile": str(video), "durationSec": 12.5}))
    monkeypatch.setattr(httpx, "post", rec)
    res = RenderClient(base_url="http://svc:1", token="tok").render("Vertical916", _props(), "out.mp4", tmp_path / "p.json")
    assert res.status == "rendered" and res.mode == "real"
    assert res.output_verified is True and res.duration_sec == 12.5
    body = rec.calls[0]["json"]
    assert body["composition"] == "Vertical916" and body["outFile"] == "out.mp4"
    assert body["props"]["hookText"] == "Hook"
    assert rec.calls[0]["headers"]["Authorization"] == "Bearer tok"
    assert rec.calls[0]["timeout"].connect <= 5
    assert json.loads((tmp_path / "p.json").read_text())["hookText"] == "Hook"


def test_render_reported_but_file_missing_is_not_verified(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(httpx, "post", Recorder(FakeResponse(200, {"outFile": str(tmp_path / "gone.mp4"), "durationSec": 3})))
    res = RenderClient(base_url="http://svc:1").render("Square11", _props(), "gone.mp4", tmp_path / "p.json")
    assert res.status == "rendered" and res.output_verified is False
    assert "not verified" in res.detail


def test_render_server_error_is_failed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(httpx, "post", Recorder(FakeResponse(400, {"error": "Media path is outside MEDIA_ROOT"})))
    res = RenderClient(base_url="http://svc:1").render("Square11", _props(), "x.mp4", tmp_path / "p.json")
    assert res.status == "failed" and res.out_file is None
    assert "MEDIA_ROOT" in res.error and "No video was made" in res.detail


def test_render_connection_error_is_failed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(httpx, "post", Recorder(httpx.ReadTimeout("slow")))
    res = RenderClient(base_url="http://svc:1").render("Square11", _props(), "x.mp4", tmp_path / "p.json")
    assert res.status == "failed" and "ReadTimeout" in res.error


def test_render_rejects_unknown_composition(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        RenderClient(base_url="http://svc:1").render("Wide", _props(), "x.mp4", tmp_path / "p.json")


def test_practice_render_writes_props_only(tmp_path: Path) -> None:
    res = PracticeRenderClient("Server is off.").render("Vertical916", _props(), "x.mp4", tmp_path / "p.json")
    assert res.status == "practice_not_rendered" and res.mode == "practice"
    assert res.out_file is None and res.output_verified is False
    assert (tmp_path / "p.json").exists()
    assert "no video was rendered" in res.detail and "Server is off." in res.detail


def test_select_render_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "get", Recorder(httpx.ConnectError("refused")))
    client = select_render_client()
    assert isinstance(client, PracticeRenderClient) and "not reachable" in client.reason
    monkeypatch.setattr(httpx, "get", Recorder(FakeResponse(200, {"ok": True})))
    assert isinstance(select_render_client(), RenderClient)
    assert isinstance(select_render_client(force_practice=True), PracticeRenderClient)
