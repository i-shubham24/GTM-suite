from __future__ import annotations

from pathlib import Path

import pytest

from pillar2_content.interfaces import ContentDraftSpec
from pillar2_content.media._util import write_silent_wav
from pillar2_content.media.autocut import PracticeCutter
from pillar2_content.media.broll import BRollFinder, PracticeBRoll
from pillar2_content.media.captions import EstimatedCaptions
from pillar2_content.media.models import (
    BRollAsset,
    BRollSearchResult,
    CaptionResult,
    CaptionWord,
    RenderResult,
    VoiceResult,
)
from pillar2_content.media.pipeline import (
    MediaAdapters,
    build_video,
    segments_from_words,
    spoken_text,
)
from pillar2_content.media.render_client import PracticeRenderClient
from pillar2_content.media.voice import PracticeVoice

SCRIPT = "Ask for a live project you can click. Ask who writes the code day to day."


def draft(**kw) -> ContentDraftSpec:
    base = {
        "channel": "tiktok",
        "format_type": "short_video",
        "hooks": ["Three checks before you hire a dev agency \u2014 fast"],
        "script_body": SCRIPT,
    }
    base.update(kw)
    return ContentDraftSpec(**base)


class Boom:
    """Adapter that fails the test if any method is used."""

    service = "boom"
    mode = "real"

    def __getattr__(self, name):
        raise AssertionError(f"adapter used: {name}")


def boom_adapters() -> MediaAdapters:
    return MediaAdapters(voice=Boom(), captions=Boom(), broll=Boom(), autocut=Boom(), renderer=Boom())


def practice_adapters() -> MediaAdapters:
    return MediaAdapters(voice=PracticeVoice(), captions=EstimatedCaptions(), broll=BRollFinder([PracticeBRoll()]),
                         autocut=PracticeCutter(), renderer=PracticeRenderClient("test"))


class FakeRealVoice:
    service = "elevenlabs"
    mode = "real"

    def synthesize(self, text, out_dir, stem="voice"):
        path = write_silent_wav(Path(out_dir) / "voice.wav", 6.0)
        words = [CaptionWord(word=w, start=i * 0.4, end=i * 0.4 + 0.3) for i, w in enumerate(text.split())]
        return VoiceResult(audio_path=str(path), duration_sec=6.0, duration_measured=True, provider="elevenlabs",
                           mode="real", executed=True, text=text, alignment_words=words)


class FailingVoice:
    service = "elevenlabs"
    mode = "real"

    def synthesize(self, text, out_dir, stem="voice"):
        raise RuntimeError("quota exceeded")


class FakeLiveBRoll:
    service = "pexels"
    mode = "real"

    def search(self, query, count=4, orientation="portrait"):
        self.query, self.orientation = query, orientation
        return BRollSearchResult(provider="pexels", mode="real", query=query, detail="ok", assets=[
            BRollAsset(src="https://v.pexels.com/a.mp4", provider="pexels", origin="live"),
            BRollAsset(src="https://v.pexels.com/b.mp4", provider="pexels", origin="live"),
        ])


class FakeRenderer:
    service = "remotion_render"
    mode = "real"

    def __init__(self, verified: bool = True, raise_exc: bool = False) -> None:
        self.verified, self.raise_exc, self.calls = verified, raise_exc, []

    def render(self, composition, props, out_file, props_path):
        if self.raise_exc:
            raise RuntimeError("server crashed")
        self.calls.append((composition, props.to_payload(), out_file))
        out = Path(props_path).parent / out_file
        if self.verified:
            out.write_bytes(b"mp4")
        return RenderResult(status="rendered", mode="real", provider=self.service, composition=composition,
                            out_file=str(out), output_verified=self.verified, duration_sec=6.3,
                            props_path=str(props_path), detail="Rendered by the Remotion server.")


class FakeLocalCaptions:
    service = "faster_whisper"
    mode = "local"

    def transcribe(self, media_path, script_text, duration_sec):
        self.media_path = media_path
        words = [CaptionWord(word="Hello", start=0.1, end=0.5), CaptionWord(word="there.", start=0.6, end=1.0)]
        return CaptionResult(words=words, srt="x", provider="faster_whisper", mode="local", executed=True,
                             duration_sec=duration_sec, detail="Transcribed.")


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------


def test_fact_check_failure_blocks_render_and_touches_nothing(tmp_path: Path) -> None:
    wd = tmp_path / "wd"
    res = build_video(draft(fact_check_passed=False), "ai_voice", adapters=boom_adapters(), work_dir=wd)
    assert res.status == "blocked"
    assert "Fact check did not pass" in res.blocked_reason
    assert res.rendered is False and res.video_path is None and res.publishable is False
    assert [s.mode for s in res.steps] == ["blocked"]
    assert not wd.exists()


@pytest.mark.parametrize(
    ("kwargs", "mode", "expected"),
    [
        ({"format_type": "text_post"}, "ai_voice", "not a video"),
        ({"script_body": "   "}, "ai_voice", "script is empty"),
        ({}, "camera", "needs a recorded clip"),
    ],
)
def test_other_gates(kwargs: dict, mode: str, expected: str) -> None:
    res = build_video(draft(**kwargs), mode, adapters=boom_adapters())
    assert res.status == "blocked" and expected in res.blocked_reason


def test_camera_clip_must_exist(tmp_path: Path) -> None:
    res = build_video(draft(), "camera", camera_clip_path=tmp_path / "missing.mp4", adapters=boom_adapters())
    assert res.status == "blocked" and "not found" in res.blocked_reason


# ---------------------------------------------------------------------------
# AI voice track
# ---------------------------------------------------------------------------


def test_ai_voice_all_practice_is_honest(tmp_path: Path) -> None:
    res = build_video(draft(), "ai_voice", adapters=practice_adapters(), work_dir=tmp_path / "wd")
    assert res.status == "practice_not_rendered"
    assert res.rendered is False and res.video_path is None and res.publishable is False
    modes = {s.name: s.mode for s in res.steps}
    assert modes == {"voice": "practice", "autocut": "skipped", "captions": "estimated", "broll": "practice",
                     "render": "practice", "thumbnail": modes["thumbnail"]}
    assert all(not s.executed for s in res.steps if s.name != "thumbnail")
    assert "No video was rendered." in res.publish_blockers
    assert "Voiceover is a silent practice track." in res.publish_blockers
    # Sample b-roll never reaches the render props.
    assert res.props["broll"] == []
    assert "sample placeholder" in res.step("broll").detail
    # Generated copy has no em dashes.
    assert "\u2014" not in res.props["hookText"]
    assert res.props["hookText"] == "Three checks before you hire a dev agency, fast"
    assert Path(res.props_path).exists()
    assert res.props["voiceoverSrc"].endswith("_practice.wav")
    assert res.props["durationSec"] == pytest.approx(res.voice.duration_sec + 0.3)


def test_ai_voice_force_practice_uses_stand_ins(tmp_path: Path) -> None:
    res = build_video(draft(), "ai_voice", force_practice=True, work_dir=tmp_path / "wd")
    assert res.status == "practice_not_rendered"
    assert res.step("render").provider == "practice_render"


def test_ai_voice_with_real_adapters_is_publishable(tmp_path: Path) -> None:
    renderer = FakeRenderer()
    broll = FakeLiveBRoll()
    ad = MediaAdapters(voice=FakeRealVoice(), captions=EstimatedCaptions(), broll=broll, autocut=PracticeCutter(),
                       renderer=renderer, draw_thumbnail=False)
    res = build_video(draft(channel="linkedin"), "ai_voice", adapters=ad, work_dir=tmp_path / "wd")
    assert res.status == "rendered" and res.rendered is True
    assert res.publishable is True, res.publish_blockers
    assert res.video_path and Path(res.video_path).exists()
    assert res.composition == "Square11" and broll.orientation == "square"
    assert res.captions.provider == "elevenlabs_alignment" and res.captions.mode == "real"
    comp, payload, out_file = renderer.calls[0]
    assert comp == "Square11" and out_file.endswith("_Square11.mp4")
    assert {c["src"] for c in payload["broll"]} == {"https://v.pexels.com/a.mp4", "https://v.pexels.com/b.mp4"}
    assert payload["platform"] == "linkedin"
    assert len(payload["segments"]) == 3  # hook sentence + 2 script sentences
    assert res.step("thumbnail").mode == "skipped"


def test_voice_failure_falls_back_to_practice_and_says_so(tmp_path: Path) -> None:
    ad = practice_adapters()
    ad.voice = FailingVoice()
    res = build_video(draft(), "ai_voice", adapters=ad, work_dir=tmp_path / "wd")
    step = res.step("voice")
    assert step.mode == "practice" and step.fallback_from == "elevenlabs"
    assert "quota exceeded" in step.error
    assert res.publishable is False


def test_render_exception_is_render_failed(tmp_path: Path) -> None:
    ad = practice_adapters()
    ad.renderer = FakeRenderer(raise_exc=True)
    res = build_video(draft(), "ai_voice", adapters=ad, work_dir=tmp_path / "wd")
    assert res.status == "render_failed" and res.rendered is False and res.video_path is None
    assert "server crashed" in res.step("render").error


def test_unverified_render_has_no_video_path(tmp_path: Path) -> None:
    ad = practice_adapters()
    ad.voice = FakeRealVoice()
    ad.renderer = FakeRenderer(verified=False)
    res = build_video(draft(), "ai_voice", adapters=ad, work_dir=tmp_path / "wd")
    assert res.rendered is True and res.video_path is None
    assert any("not found on this machine" in b for b in res.publish_blockers)


def test_missing_music_and_logo_are_warnings(tmp_path: Path) -> None:
    res = build_video(draft(), "ai_voice", adapters=practice_adapters(), work_dir=tmp_path / "wd",
                      music_path=str(tmp_path / "nope.mp3"), logo_path=str(tmp_path / "nope.png"))
    assert any("Music file not found" in w for w in res.warnings)
    assert any("Logo file not found" in w for w in res.warnings)
    assert res.props["music"] is None and res.props["logoSrc"] is None


def test_music_url_passes_through(tmp_path: Path) -> None:
    res = build_video(draft(), "ai_voice", adapters=practice_adapters(), work_dir=tmp_path / "wd",
                      music_path="https://cdn.example.com/calm.mp3", music_volume=0.2)
    assert res.props["music"] == {"src": "https://cdn.example.com/calm.mp3", "volume": 0.2}


# ---------------------------------------------------------------------------
# Camera track
# ---------------------------------------------------------------------------


def test_camera_track_practice_cut_and_local_captions(tmp_path: Path, media_sandbox: Path, no_tools: None) -> None:
    clip = tmp_path / "upload" / "raw.mp4"
    clip.parent.mkdir()
    clip.write_bytes(b"raw video")
    captions = FakeLocalCaptions()
    ad = practice_adapters()
    ad.captions = captions
    res = build_video(draft(), "camera", camera_clip_path=clip, adapters=ad)
    modes = {s.name: s.mode for s in res.steps}
    assert modes["autocut"] == "practice" and modes["voice"] == "skipped" and modes["broll"] == "skipped"
    assert modes["captions"] == "local"
    # The clip outside the media root is copied in so the render server may read it.
    cam_src = Path(res.props["cameraClip"]["src"])
    assert cam_src.parent == Path(res.work_dir) and cam_src.read_bytes() == b"raw video"
    assert Path(res.work_dir).is_relative_to(media_sandbox)
    assert captions.media_path == cam_src
    assert res.props["voiceoverSrc"] is None and res.props["broll"] == []
    assert any("not auto cut" in w for w in res.warnings)
    assert res.props["durationSec"] is None  # length unknown without ffprobe; the template uses captions


def test_camera_track_with_estimated_captions_is_not_publishable(tmp_path: Path, no_tools: None) -> None:
    clip = tmp_path / "raw.mp4"
    clip.write_bytes(b"raw")
    ad = practice_adapters()
    ad.voice = Boom()  # camera track must never call the voice adapter
    ad.broll = Boom()
    res = build_video(draft(), "camera", camera_clip_path=clip, adapters=ad, work_dir=tmp_path / "wd")
    assert res.step("captions").mode == "estimated"
    assert any("Captions are estimated" in b for b in res.publish_blockers)


def test_camera_autocut_failure_falls_back(tmp_path: Path, no_tools: None) -> None:
    class FailingCut:
        service = "auto_editor"

        def cut(self, input_path, out_dir):
            raise RuntimeError("ffmpeg missing")

    clip = tmp_path / "raw.mp4"
    clip.write_bytes(b"raw")
    ad = practice_adapters()
    ad.autocut = FailingCut()
    res = build_video(draft(), "camera", camera_clip_path=clip, adapters=ad, work_dir=tmp_path / "wd")
    step = res.step("autocut")
    assert step.mode == "practice" and step.fallback_from == "auto_editor" and "ffmpeg missing" in step.error


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def test_spoken_text_adds_hook_once() -> None:
    assert spoken_text("Big hook", "Body here.") == "Big hook. Body here."
    assert spoken_text("Big hook!", "Body here.") == "Big hook! Body here."
    assert spoken_text("Big hook", "Big hook. Body.") == "Big hook. Body."
    assert spoken_text("", "Body.") == "Body."


def test_segments_from_words_are_contiguous() -> None:
    words = [CaptionWord(word="One", start=0, end=0.3), CaptionWord(word="two.", start=0.4, end=0.8),
             CaptionWord(word="Three", start=1.2, end=1.5), CaptionWord(word="four", start=1.6, end=2.0)]
    segs = segments_from_words(words, 3.0)
    assert [(s.text, s.start, s.end) for s in segs] == [("One two.", 0, 1.2), ("Three four", 1.2, 3.0)]
    fallback = segments_from_words([], 4.0, fallback_text="Just text")
    assert [(s.text, s.start, s.end) for s in fallback] == [("Just text", 0.0, 4.0)]
