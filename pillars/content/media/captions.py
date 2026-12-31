"""Word-level captions.

Selection order in ``select_caption_engine``:

1. WhisperX when ``import whisperx`` works (best word alignment).
2. faster-whisper when ``import faster_whisper`` works.
3. Estimated: word timings spread over the audio length by word size and punctuation.
   Deterministic, never claims to be a transcription.

``captions_from_alignment`` turns TTS provider word timings (ElevenLabs) into a caption result.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from core.connectors.base import ConnectorHealth
from pillars.content.media._util import (
    env,
    force_practice_from_env,
    make_health,
    words_of,
)
from pillars.content.media.models import CaptionResult, CaptionWord, StepMode

SENTENCE_END = re.compile(r"[.!?]['\")\]]*$")
CLAUSE_END = re.compile(r"[,;:]['\")\]]*$")


# ---------------------------------------------------------------------------
# SRT
# ---------------------------------------------------------------------------


def format_srt_timestamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def words_to_srt(words: list[CaptionWord], max_words: int = 7, max_seconds: float = 3.5) -> str:
    """Group words into readable cues: break on sentence end, word count or cue length."""
    cues: list[list[CaptionWord]] = []
    current: list[CaptionWord] = []
    for w in words:
        if current and (len(current) >= max_words or w.end - current[0].start > max_seconds):
            cues.append(current)
            current = []
        current.append(w)
        if SENTENCE_END.search(w.word):
            cues.append(current)
            current = []
    if current:
        cues.append(current)
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        text = " ".join(w.word for w in cue)
        blocks.append(f"{idx}\n{format_srt_timestamp(cue[0].start)} --> {format_srt_timestamp(cue[-1].end)}\n{text}\n")
    return "\n".join(blocks)


# ---------------------------------------------------------------------------
# Estimated timings (deterministic)
# ---------------------------------------------------------------------------


def _word_weight(word: str) -> float:
    core = re.sub(r"[^\w]", "", word)
    weight = len(core) + 2.0
    if SENTENCE_END.search(word):
        weight += 4.0
    elif CLAUSE_END.search(word):
        weight += 2.0
    return weight


def estimate_word_timings(text: str, duration_sec: float, offset_sec: float = 0.0) -> list[CaptionWord]:
    """Spread words over ``duration_sec``. Longer words and pauses after punctuation get more time."""
    tokens = words_of(text)
    if not tokens or duration_sec <= 0:
        return []
    weights = [_word_weight(t) for t in tokens]
    total = sum(weights)
    out: list[CaptionWord] = []
    cursor = 0.0
    for token, weight in zip(tokens, weights):
        slot = duration_sec * weight / total
        # Speech happens in the first part of a slot; the rest is the pause.
        speak = slot * (0.6 if SENTENCE_END.search(token) else 0.8 if CLAUSE_END.search(token) else 0.92)
        start = offset_sec + cursor
        out.append(CaptionWord(word=token, start=round(start, 3), end=round(start + speak, 3)))
        cursor += slot
    return out


# ---------------------------------------------------------------------------
# Engines
# ---------------------------------------------------------------------------


class CaptionEngine(ABC):
    service: str = "captions"
    display_name: str = "Captions"
    category: str = "video"
    mode: StepMode = "estimated"

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Whether the engine can run here."""

    @abstractmethod
    def transcribe(self, media_path: Path | str | None, script_text: str, duration_sec: float) -> CaptionResult:
        """Return word timings for the media (or the script when no real transcription is possible)."""


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _result(words: list[CaptionWord], provider: str, mode: StepMode, executed: bool, duration: float, detail: str) -> CaptionResult:
    return CaptionResult(
        words=words,
        srt=words_to_srt(words),
        provider=provider,
        mode=mode,
        executed=executed,
        duration_sec=round(duration, 3),
        detail=detail,
    )


class FasterWhisperCaptions(CaptionEngine):
    service = "faster_whisper"
    display_name = "faster-whisper (local)"
    mode: StepMode = "local"

    def __init__(self, model_size: str | None = None, device: str = "cpu", compute_type: str = "int8") -> None:
        self.model_size = env("WHISPER_MODEL", model_size) or "base"
        self.device = device
        self.compute_type = compute_type

    @classmethod
    def available(cls) -> bool:
        return _module_available("faster_whisper")

    def health(self) -> ConnectorHealth:
        ok = self.available()
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="healthy" if ok else "missing_package",
            detail=f"faster-whisper model {self.model_size}." if ok else "pip install faster-whisper",
        )

    def transcribe(self, media_path: Path | str | None, script_text: str, duration_sec: float) -> CaptionResult:
        if not media_path:
            raise ValueError("faster-whisper needs an audio or video file.")
        module: Any = importlib.import_module("faster_whisper")
        model = module.WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        segments, _info = model.transcribe(str(media_path), word_timestamps=True)
        words: list[CaptionWord] = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                text = str(w.word).strip()
                if text and w.start is not None and w.end is not None:
                    words.append(CaptionWord(word=text, start=round(float(w.start), 3), end=round(float(w.end), 3)))
        duration = words[-1].end if words else duration_sec
        return _result(words, self.service, "local", True, max(duration, duration_sec),
                       f"Transcribed with faster-whisper ({self.model_size}), {len(words)} words.")


class WhisperXCaptions(CaptionEngine):
    service = "whisperx"
    display_name = "WhisperX (local)"
    mode: StepMode = "local"

    def __init__(self, model_size: str | None = None, device: str = "cpu", compute_type: str = "int8") -> None:
        self.model_size = env("WHISPER_MODEL", model_size) or "base"
        self.device = device
        self.compute_type = compute_type

    @classmethod
    def available(cls) -> bool:
        return _module_available("whisperx")

    def health(self) -> ConnectorHealth:
        ok = self.available()
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="healthy" if ok else "missing_package",
            detail=f"WhisperX model {self.model_size}." if ok else "pip install whisperx",
        )

    def transcribe(self, media_path: Path | str | None, script_text: str, duration_sec: float) -> CaptionResult:
        if not media_path:
            raise ValueError("WhisperX needs an audio or video file.")
        wx: Any = importlib.import_module("whisperx")
        audio = wx.load_audio(str(media_path))
        model = wx.load_model(self.model_size, self.device, compute_type=self.compute_type)
        first = model.transcribe(audio, batch_size=8)
        align_model, metadata = wx.load_align_model(language_code=first.get("language", "en"), device=self.device)
        aligned = wx.align(first["segments"], align_model, metadata, audio, self.device)
        words: list[CaptionWord] = []
        for w in aligned.get("word_segments", []):
            text = str(w.get("word", "")).strip()
            if text and w.get("start") is not None and w.get("end") is not None:
                words.append(CaptionWord(word=text, start=round(float(w["start"]), 3), end=round(float(w["end"]), 3)))
        duration = words[-1].end if words else duration_sec
        return _result(words, self.service, "local", True, max(duration, duration_sec),
                       f"Transcribed and aligned with WhisperX ({self.model_size}), {len(words)} words.")


class EstimatedCaptions(CaptionEngine):
    service = "estimated_captions"
    display_name = "Estimated captions (from script)"
    mode: StepMode = "estimated"

    def health(self) -> ConnectorHealth:
        return make_health(
            service=self.service, display_name=self.display_name, mode="practice", healthy=True,
            status="practice",
            detail="Timings estimated from the script and audio length. Check sync before posting.",
        )

    def transcribe(self, media_path: Path | str | None, script_text: str, duration_sec: float) -> CaptionResult:
        words = estimate_word_timings(script_text, duration_sec)
        return _result(words, self.service, "estimated", False, duration_sec,
                       "Estimated from the script text and audio length. Not a transcription.")


def captions_from_alignment(words: list[CaptionWord], provider: str, duration_sec: float) -> CaptionResult:
    """Use word timings that came with the voice (for example ElevenLabs with-timestamps)."""
    return _result(list(words), f"{provider}_alignment", "real", True, duration_sec,
                   f"Word timings returned by {provider} with the voice audio, {len(words)} words.")


def select_caption_engine(*, force_practice: bool = False) -> CaptionEngine:
    if force_practice or force_practice_from_env():
        return EstimatedCaptions()
    if WhisperXCaptions.available():
        return WhisperXCaptions()
    if FasterWhisperCaptions.available():
        return FasterWhisperCaptions()
    return EstimatedCaptions()
