"""Shared fixtures for the media toolkit tests. No test here may touch the network."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

MEDIA_ENV = [
    "ELEVENLABS_API_KEY",
    "ELEVENLABS_VOICE_ID",
    "ELEVENLABS_MODEL_ID",
    "PIPER_MODEL",
    "EDGE_TTS_VOICE",
    "WHISPER_MODEL",
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "AUTO_EDITOR_BIN",
    "VIDEO_SERVICE_URL",
    "VIDEO_SERVICE_TOKEN",
    "MEDIA_FORCE_PRACTICE",
]


@pytest.fixture(autouse=True)
def media_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Clean env, a temp media root, and a hard block on real HTTP calls."""
    for name in MEDIA_ENV:
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "media_root"
    root.mkdir()
    monkeypatch.setenv("MEDIA_WORK_DIR", str(root))

    def _blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Real network call attempted in a media test")

    monkeypatch.setattr(httpx, "get", _blocked)
    monkeypatch.setattr(httpx, "post", _blocked)
    monkeypatch.setattr(httpx, "request", _blocked)
    return root


@pytest.fixture()
def no_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend no media binaries are installed (piper, edge-tts, auto-editor, ffprobe)."""
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
