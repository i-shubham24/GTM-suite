"""Small shared helpers for the media adapters (no third-party imports)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

import httpx

from core.connectors.base import ConnectorHealth, ConnectorMode

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MEDIA_ROOT = REPO_ROOT / "data" / "media"

# Average speaking pace used for practice and estimated timings (150 words per minute).
WORDS_PER_SECOND = 2.5

# Short timeouts: connect fast, read a bit longer for generation endpoints.
SEARCH_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
HEALTH_TIMEOUT = httpx.Timeout(3.0, connect=2.0)
TTS_TIMEOUT = httpx.Timeout(60.0, connect=5.0)


def env(name: str, explicit: str | None = None) -> str:
    """Explicit value wins; otherwise read the environment. Never logs the value."""
    if explicit is not None and str(explicit).strip():
        return str(explicit).strip()
    return os.environ.get(name, "").strip()


def force_practice_from_env() -> bool:
    return env("MEDIA_FORCE_PRACTICE").lower() in {"1", "true", "yes", "on"}


def media_root() -> Path:
    raw = env("MEDIA_WORK_DIR")
    return Path(raw).resolve() if raw else DEFAULT_MEDIA_ROOT


def plain_text(text: str) -> str:
    """Normalise generated copy: no em or en dashes, no doubled spaces."""
    out = re.sub(r"\s*[\u2014\u2015]\s*", ", ", text or "")
    out = out.replace("\u2013", "-")
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r",\s*,", ",", out)
    return out.strip()


def words_of(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", (text or "").strip()) if w]


def estimate_speech_seconds(text: str, words_per_second: float = WORDS_PER_SECOND) -> float:
    count = len(words_of(text))
    return round(max(1.0, count / words_per_second), 3)


def slug_for(*parts: str, length: int = 12) -> str:
    joined = "|".join(p or "" for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:length]


def write_silent_wav(path: Path, duration_sec: float, sample_rate: int = 16000) -> Path:
    """Write a mono 16-bit silent WAV of the given length using only the stdlib."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = max(1, round(duration_sec * sample_rate))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        chunk = b"\x00\x00" * sample_rate
        remaining = frames
        while remaining > 0:
            n = min(remaining, sample_rate)
            wav.writeframes(chunk[: n * 2])
            remaining -= n
    return path


def wav_duration(path: Path) -> float | None:
    try:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate()
            return round(wav.getnframes() / float(rate), 3) if rate else None
    except (wave.Error, OSError, EOFError):
        return None


def probe_duration(path: Path | str) -> float | None:
    """Media length in seconds: stdlib for WAV, ffprobe for anything else if installed."""
    p = Path(path)
    if not p.exists():
        return None
    if p.suffix.lower() == ".wav":
        dur = wav_duration(p)
        if dur is not None:
            return dur
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(p)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode != 0:
            return None
        value = json.loads(proc.stdout or "{}").get("format", {}).get("duration")
        return round(float(value), 3) if value is not None else None
    except (subprocess.SubprocessError, ValueError, OSError):
        return None


def make_health(
    *,
    service: str,
    display_name: str,
    mode: ConnectorMode,
    healthy: bool,
    status: str,
    detail: str,
    env_vars: list[str] | None = None,
    category: str = "video",
) -> ConnectorHealth:
    return ConnectorHealth(
        service=service,
        display_name=display_name,
        category=category,
        mode=mode,
        healthy=healthy,
        status=status,
        detail=detail,
        requires_env_vars=list(env_vars or []),
    )


def short_error(exc: BaseException, limit: int = 300) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text[:limit]
