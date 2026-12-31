"""Voiceover adapters: ElevenLabs (API), Piper (local), edge-tts (CLI), and a practice stand-in.

Selection order in ``select_voice_adapter``:

1. ElevenLabs when ``ELEVENLABS_API_KEY`` and ``ELEVENLABS_VOICE_ID`` are set.
2. Piper when the ``piper`` binary is on PATH and ``PIPER_MODEL`` points to an existing model file.
3. edge-tts when the ``edge-tts`` binary is on PATH (uses Microsoft online voices, no key).
4. Practice: a silent WAV as long as the script would take to read aloud.
"""

from __future__ import annotations

import base64
import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import ClassVar

import httpx

from core.connectors.base import ConnectorHealth
from pillars.content.media._util import (
    HEALTH_TIMEOUT,
    TTS_TIMEOUT,
    env,
    estimate_speech_seconds,
    force_practice_from_env,
    make_health,
    probe_duration,
    wav_duration,
    write_silent_wav,
)
from pillars.content.media.models import CaptionWord, StepMode, VoiceResult

ELEVENLABS_BASE_URL = "https://api.elevenlabs.io"


class VoiceAdapter(ABC):
    service: str = "voice"
    display_name: str = "Voice"
    category: str = "video"
    mode: StepMode = "practice"

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Configuration health (no paid call)."""

    @abstractmethod
    def synthesize(self, text: str, out_dir: Path, stem: str = "voice") -> VoiceResult:
        """Turn text into an audio file inside ``out_dir``."""


def alignment_to_words(alignment: dict) -> list[CaptionWord]:
    """Group ElevenLabs character timings into words."""
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    words: list[CaptionWord] = []
    buf: list[str] = []
    w_start: float | None = None
    w_end = 0.0
    for i, ch in enumerate(chars):
        if i >= len(starts) or i >= len(ends):
            break
        if ch.isspace():
            if buf and w_start is not None:
                words.append(CaptionWord(word="".join(buf), start=round(w_start, 3), end=round(w_end, 3)))
            buf, w_start = [], None
            continue
        if w_start is None:
            w_start = float(starts[i])
        buf.append(ch)
        w_end = float(ends[i])
    if buf and w_start is not None:
        words.append(CaptionWord(word="".join(buf), start=round(w_start, 3), end=round(w_end, 3)))
    return words


class ElevenLabsVoice(VoiceAdapter):
    service = "elevenlabs"
    display_name = "ElevenLabs Voice"
    mode: StepMode = "real"
    env_vars: ClassVar[list[str]] = ["ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"]

    def __init__(
        self,
        api_key: str | None = None,
        voice_id: str | None = None,
        model_id: str | None = None,
        base_url: str = ELEVENLABS_BASE_URL,
    ) -> None:
        self.api_key = env("ELEVENLABS_API_KEY", api_key)
        self.voice_id = env("ELEVENLABS_VOICE_ID", voice_id)
        self.model_id = env("ELEVENLABS_MODEL_ID", model_id) or "eleven_multilingual_v2"
        self.base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"xi-api-key": self.api_key, "accept": "application/json"}

    def health(self) -> ConnectorHealth:
        ok = bool(self.api_key and self.voice_id)
        return make_health(
            service=self.service,
            display_name=self.display_name,
            mode="real",
            healthy=ok,
            status="configured" if ok else "missing_key",
            detail="Key and voice id set. Run a live check before trusting it." if ok
            else "Set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID.",
            env_vars=self.env_vars,
        )

    def live_check(self) -> ConnectorHealth:
        """One cheap GET that proves the key and voice id both work."""
        base = self.health()
        if not base.healthy:
            return base
        try:
            resp = httpx.get(
                f"{self.base_url}/v1/voices/{self.voice_id}", headers=self._headers(), timeout=HEALTH_TIMEOUT
            )
            ok = resp.status_code == 200
            detail = "Live check passed." if ok else f"Live check failed with HTTP {resp.status_code}."
        except httpx.HTTPError as exc:
            ok, detail = False, f"Live check failed: {type(exc).__name__}."
        return base.model_copy(update={"healthy": ok, "status": "healthy" if ok else "error", "detail": detail})

    def synthesize(self, text: str, out_dir: Path, stem: str = "voice") -> VoiceResult:
        if not (self.api_key and self.voice_id):
            raise RuntimeError("ElevenLabs is not configured (missing key or voice id).")
        out_dir.mkdir(parents=True, exist_ok=True)
        resp = httpx.post(
            f"{self.base_url}/v1/text-to-speech/{self.voice_id}/with-timestamps",
            params={"output_format": "mp3_44100_128"},
            headers={**self._headers(), "content-type": "application/json"},
            json={"text": text, "model_id": self.model_id},
            timeout=TTS_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        audio_b64 = data.get("audio_base64") or ""
        if not audio_b64:
            raise RuntimeError("ElevenLabs returned no audio.")
        path = out_dir / f"{stem}.mp3"
        path.write_bytes(base64.b64decode(audio_b64))
        words = alignment_to_words(data.get("alignment") or {})
        measured = probe_duration(path)
        if measured is not None:
            duration, is_measured = measured, True
        elif words:
            duration, is_measured = words[-1].end, True
        else:
            duration, is_measured = estimate_speech_seconds(text), False
        return VoiceResult(
            audio_path=str(path),
            duration_sec=round(duration, 3),
            duration_measured=is_measured,
            provider=self.service,
            mode="real",
            executed=True,
            text=text,
            detail=f"ElevenLabs voice {self.voice_id[:6]}..., model {self.model_id}.",
            alignment_words=words,
        )


class PiperVoice(VoiceAdapter):
    service = "piper"
    display_name = "Piper (local voice)"
    mode: StepMode = "local"

    def __init__(self, binary: str | None = None, model_path: str | None = None, timeout_sec: int = 120) -> None:
        self.binary = binary or shutil.which("piper") or ""
        self.model_path = env("PIPER_MODEL", model_path)
        self.timeout_sec = timeout_sec

    @classmethod
    def available(cls) -> bool:
        model = env("PIPER_MODEL")
        return bool(shutil.which("piper") and model and Path(model).exists())

    def health(self) -> ConnectorHealth:
        ok = bool(self.binary and self.model_path and Path(self.model_path).exists())
        return make_health(
            service=self.service,
            display_name=self.display_name,
            mode="real",
            healthy=ok,
            status="healthy" if ok else "missing_binary",
            detail="Piper binary and model found." if ok else "Install piper and set PIPER_MODEL to a .onnx voice.",
            env_vars=["PIPER_MODEL"],
        )

    def synthesize(self, text: str, out_dir: Path, stem: str = "voice") -> VoiceResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stem}.wav"
        cmd = [self.binary, "--model", self.model_path, "--output_file", str(path)]
        proc = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=self.timeout_sec, check=False)
        if proc.returncode != 0 or not path.exists():
            raise RuntimeError(f"piper exited with code {proc.returncode}: {(proc.stderr or '')[:200]}")
        measured = wav_duration(path)
        return VoiceResult(
            audio_path=str(path),
            duration_sec=measured if measured is not None else estimate_speech_seconds(text),
            duration_measured=measured is not None,
            provider=self.service,
            mode="local",
            executed=True,
            text=text,
            detail=f"Piper model {Path(self.model_path).name}.",
        )


class EdgeTTSVoice(VoiceAdapter):
    service = "edge_tts"
    display_name = "edge-tts (Microsoft online voices)"
    mode: StepMode = "real"

    def __init__(self, binary: str | None = None, voice: str | None = None, timeout_sec: int = 90) -> None:
        self.binary = binary or shutil.which("edge-tts") or ""
        self.voice = env("EDGE_TTS_VOICE", voice) or "en-US-AriaNeural"
        self.timeout_sec = timeout_sec

    @classmethod
    def available(cls) -> bool:
        return bool(shutil.which("edge-tts"))

    def health(self) -> ConnectorHealth:
        ok = bool(self.binary)
        return make_health(
            service=self.service,
            display_name=self.display_name,
            mode="real",
            healthy=ok,
            status="healthy" if ok else "missing_binary",
            detail=f"edge-tts found, voice {self.voice}." if ok else "Install edge-tts (pip install edge-tts).",
            env_vars=[],
        )

    def synthesize(self, text: str, out_dir: Path, stem: str = "voice") -> VoiceResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        text_file = out_dir / f"{stem}.txt"
        text_file.write_text(text, encoding="utf-8")
        path = out_dir / f"{stem}.mp3"
        cmd = [self.binary, "--voice", self.voice, "--file", str(text_file), "--write-media", str(path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_sec, check=False)
        if proc.returncode != 0 or not path.exists():
            raise RuntimeError(f"edge-tts exited with code {proc.returncode}: {(proc.stderr or '')[:200]}")
        measured = probe_duration(path)
        return VoiceResult(
            audio_path=str(path),
            duration_sec=measured if measured is not None else estimate_speech_seconds(text),
            duration_measured=measured is not None,
            provider=self.service,
            mode="real",
            executed=True,
            text=text,
            detail=f"edge-tts voice {self.voice}." + ("" if measured is not None else " Length estimated (no ffprobe)."),
        )


class PracticeVoice(VoiceAdapter):
    service = "practice_voice"
    display_name = "Practice voice (silent track)"
    mode: StepMode = "practice"

    def health(self) -> ConnectorHealth:
        return make_health(
            service=self.service,
            display_name=self.display_name,
            mode="practice",
            healthy=True,
            status="practice",
            detail="Writes a silent WAV the length of the script. Not publishable.",
        )

    def synthesize(self, text: str, out_dir: Path, stem: str = "voice") -> VoiceResult:
        duration = estimate_speech_seconds(text)
        path = write_silent_wav(out_dir / f"{stem}_practice.wav", duration)
        return VoiceResult(
            audio_path=str(path),
            duration_sec=duration,
            duration_measured=True,  # the silent file is exactly this long
            provider=self.service,
            mode="practice",
            executed=False,
            text=text,
            detail="Practice: silent track sized to the script at 150 words per minute. No voice was generated.",
        )


def select_voice_adapter(
    *,
    force_practice: bool = False,
    api_key: str | None = None,
    voice_id: str | None = None,
) -> VoiceAdapter:
    if force_practice or force_practice_from_env():
        return PracticeVoice()
    if env("ELEVENLABS_API_KEY", api_key) and env("ELEVENLABS_VOICE_ID", voice_id):
        return ElevenLabsVoice(api_key=api_key, voice_id=voice_id)
    if PiperVoice.available():
        return PiperVoice()
    if EdgeTTSVoice.available():
        return EdgeTTSVoice()
    return PracticeVoice()
