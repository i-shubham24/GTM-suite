from __future__ import annotations

import base64
import shutil
import subprocess
import wave
from pathlib import Path

import httpx
import pytest
from media_fakes import FakeResponse, Recorder

from pillar2_content.media import voice as voice_mod
from pillar2_content.media.voice import (
    EdgeTTSVoice,
    ElevenLabsVoice,
    PiperVoice,
    PracticeVoice,
    alignment_to_words,
    select_voice_adapter,
)

TEXT = "Ask for a live project you can click. Ask who writes the code."


def test_practice_voice_writes_silent_wav_of_estimated_length(tmp_path: Path) -> None:
    res = PracticeVoice().synthesize(TEXT, tmp_path)
    assert res.mode == "practice" and res.executed is False
    with wave.open(res.audio_path, "rb") as wav:
        seconds = wav.getnframes() / wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    assert seconds == pytest.approx(res.duration_sec, abs=0.01)
    assert res.duration_sec == pytest.approx(len(TEXT.split()) / 2.5, abs=0.01)
    assert set(frames) == {0}
    assert "No voice was generated" in res.detail


def test_select_voice_defaults_to_practice_without_keys_or_tools(no_tools: None) -> None:
    assert isinstance(select_voice_adapter(), PracticeVoice)


def test_select_voice_prefers_elevenlabs_when_key_and_voice_set(monkeypatch: pytest.MonkeyPatch, no_tools: None) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice123")
    assert isinstance(select_voice_adapter(), ElevenLabsVoice)
    assert isinstance(select_voice_adapter(force_practice=True), PracticeVoice)
    monkeypatch.setenv("MEDIA_FORCE_PRACTICE", "1")
    assert isinstance(select_voice_adapter(), PracticeVoice)


def test_select_voice_needs_voice_id_too(monkeypatch: pytest.MonkeyPatch, no_tools: None) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    assert isinstance(select_voice_adapter(), PracticeVoice)


def test_select_voice_uses_piper_then_edge_tts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"x")
    monkeypatch.setenv("PIPER_MODEL", str(model))
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: f"/bin/{name}" if name in {"piper", "edge-tts"} else None)
    assert isinstance(select_voice_adapter(), PiperVoice)
    monkeypatch.delenv("PIPER_MODEL")
    assert isinstance(select_voice_adapter(), EdgeTTSVoice)


def test_alignment_to_words_groups_characters() -> None:
    text = "Hi you."
    alignment = {
        "characters": list(text),
        "character_start_times_seconds": [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
        "character_end_times_seconds": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
    }
    words = alignment_to_words(alignment)
    assert [(w.word, w.start, w.end) for w in words] == [("Hi", 0.0, 0.2), ("you.", 0.3, 0.7)]


def test_elevenlabs_synthesize_writes_audio_and_alignment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, no_tools: None
) -> None:
    text = "Hi you."
    payload = {
        "audio_base64": base64.b64encode(b"ID3fake-mp3").decode(),
        "alignment": {
            "characters": list(text),
            "character_start_times_seconds": [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
            "character_end_times_seconds": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
        },
    }
    rec = Recorder(FakeResponse(200, payload))
    monkeypatch.setattr(httpx, "post", rec)
    res = ElevenLabsVoice(api_key="secret-key", voice_id="voice123").synthesize(text, tmp_path)

    assert Path(res.audio_path).read_bytes() == b"ID3fake-mp3"
    assert res.mode == "real" and res.executed is True
    assert res.duration_sec == pytest.approx(0.7)
    assert res.duration_measured is True
    assert [w.word for w in res.alignment_words] == ["Hi", "you."]
    call = rec.calls[0]
    assert call["url"].endswith("/v1/text-to-speech/voice123/with-timestamps")
    assert call["headers"]["xi-api-key"] == "secret-key"
    assert call["json"]["text"] == text
    assert call["timeout"].read <= 60
    assert "secret-key" not in res.detail


def test_elevenlabs_http_error_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(httpx, "post", Recorder(FakeResponse(401, {"detail": "bad key"})))
    with pytest.raises(httpx.HTTPStatusError):
        ElevenLabsVoice(api_key="k", voice_id="v").synthesize("hello", tmp_path)


def test_elevenlabs_health_and_live_check(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ElevenLabsVoice().health().healthy is False
    adapter = ElevenLabsVoice(api_key="k", voice_id="v")
    assert adapter.health().status == "configured"
    monkeypatch.setattr(httpx, "get", Recorder(FakeResponse(200, {"voice_id": "v"})))
    assert adapter.live_check().status == "healthy"
    monkeypatch.setattr(httpx, "get", Recorder(httpx.ConnectError("down")))
    live = adapter.live_check()
    assert live.healthy is False and live.status == "error"


def test_piper_runs_binary_and_measures_wav(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    seen: dict = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["input"] = cmd, kwargs.get("input")
        out = Path(cmd[cmd.index("--output_file") + 1])
        voice_mod.write_silent_wav(out, 2.0)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    res = PiperVoice(binary="/bin/piper", model_path=str(model)).synthesize("hello there", tmp_path)
    assert res.mode == "local" and res.executed
    assert res.duration_sec == pytest.approx(2.0)
    assert seen["input"] == "hello there"
    assert seen["cmd"][:3] == ["/bin/piper", "--model", str(model)]


def test_edge_tts_failure_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", "network down"))
    with pytest.raises(RuntimeError, match="edge-tts exited"):
        EdgeTTSVoice(binary="/bin/edge-tts").synthesize("hello", tmp_path)
