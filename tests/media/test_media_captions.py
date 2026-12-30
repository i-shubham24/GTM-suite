from __future__ import annotations

import importlib.util
import itertools
import sys
import types
from pathlib import Path

import pytest

from pillar2_content.media import captions as cap
from pillar2_content.media.captions import (
    EstimatedCaptions,
    FasterWhisperCaptions,
    WhisperXCaptions,
    captions_from_alignment,
    estimate_word_timings,
    format_srt_timestamp,
    select_caption_engine,
    words_to_srt,
)
from pillar2_content.media.models import CaptionWord

SCRIPT = "Ask for a live project. Ask who writes the code, every day."


def test_estimated_timings_are_deterministic_ordered_and_inside_duration() -> None:
    a = estimate_word_timings(SCRIPT, 6.0)
    b = estimate_word_timings(SCRIPT, 6.0)
    assert a == b
    assert [w.word for w in a] == SCRIPT.split()
    for w, nxt in itertools.pairwise(a):
        assert w.start < w.end <= nxt.start
    assert a[0].start == 0.0
    assert a[-1].end <= 6.0


def test_estimated_timings_give_more_room_after_sentence_end() -> None:
    words = estimate_word_timings("cat dog. cat dog", 4.0)
    gap_after_period = words[2].start - words[1].end
    gap_normal = words[1].start - words[0].end
    assert gap_after_period > gap_normal


def test_estimated_timings_empty_inputs() -> None:
    assert estimate_word_timings("", 3.0) == []
    assert estimate_word_timings("hello", 0) == []


def test_srt_formatting_and_cue_breaks() -> None:
    assert format_srt_timestamp(3661.5) == "01:01:01,500"
    words = estimate_word_timings(SCRIPT, 6.0)
    srt = words_to_srt(words)
    blocks = srt.strip().split("\n\n")
    assert blocks[0].startswith("1\n00:00:00,000 --> ")
    assert blocks[0].endswith("Ask for a live project.")
    assert len(blocks) == 2


def test_estimated_engine_is_labelled_estimated() -> None:
    res = EstimatedCaptions().transcribe(None, SCRIPT, 6.0)
    assert res.mode == "estimated" and res.executed is False
    assert "Not a transcription" in res.detail
    assert res.srt


def test_alignment_captions_are_real() -> None:
    words = [CaptionWord(word="Hi", start=0.0, end=0.2)]
    res = captions_from_alignment(words, "elevenlabs", 0.5)
    assert res.mode == "real" and res.provider == "elevenlabs_alignment"


def _fake_find_spec(available: set[str]):
    real = importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        if name in {"whisperx", "faster_whisper"}:
            return object() if name in available else None
        return real(name, *args, **kwargs)

    return find_spec


def test_select_caption_engine_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec(set()))
    assert isinstance(select_caption_engine(), EstimatedCaptions)
    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec({"faster_whisper"}))
    assert isinstance(select_caption_engine(), FasterWhisperCaptions)
    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec({"faster_whisper", "whisperx"}))
    assert isinstance(select_caption_engine(), WhisperXCaptions)
    assert isinstance(select_caption_engine(force_practice=True), EstimatedCaptions)


def test_faster_whisper_transcribe_with_fake_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    W = types.SimpleNamespace
    seg = W(words=[W(word=" Hello", start=0.0, end=0.4), W(word=" world.", start=0.5, end=1.0), W(word=" ", start=None, end=None)])

    class FakeModel:
        def __init__(self, size, device, compute_type):
            self.size = size

        def transcribe(self, path, word_timestamps):
            assert word_timestamps is True
            return iter([seg]), W(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    res = FasterWhisperCaptions(model_size="tiny").transcribe(audio, "ignored", 0.5)
    assert [(w.word, w.start, w.end) for w in res.words] == [("Hello", 0.0, 0.4), ("world.", 0.5, 1.0)]
    assert res.mode == "local" and res.executed
    assert res.duration_sec == pytest.approx(1.0)


def test_whisperx_transcribe_with_fake_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class FakeModel:
        def transcribe(self, audio, batch_size):
            return {"segments": [{"text": "hi"}], "language": "en"}

    fake = types.SimpleNamespace(
        load_audio=lambda p: "AUDIO",
        load_model=lambda size, device, compute_type: FakeModel(),
        load_align_model=lambda language_code, device: ("ALIGN", {"lang": language_code}),
        align=lambda segs, m, meta, audio, device: {
            "word_segments": [{"word": "hi", "start": 0.1, "end": 0.3}, {"word": "x"}]
        },
    )
    monkeypatch.setitem(sys.modules, "whisperx", fake)
    res = WhisperXCaptions().transcribe(tmp_path / "a.wav", "", 0.2)
    assert [(w.word, w.start, w.end) for w in res.words] == [("hi", 0.1, 0.3)]
    assert res.provider == "whisperx"


def test_whisper_engines_need_a_file() -> None:
    with pytest.raises(ValueError):
        FasterWhisperCaptions().transcribe(None, "x", 1.0)
    with pytest.raises(ValueError):
        WhisperXCaptions().transcribe(None, "x", 1.0)


def test_module_available_handles_missing() -> None:
    assert cap._module_available("definitely_not_a_module_xyz") is False
