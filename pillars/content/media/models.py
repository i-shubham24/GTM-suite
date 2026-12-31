"""Result models shared by the Content media adapters and the video pipeline.

Every step reports how it ran, in plain words:

* ``real``      a paid or external API call ran and returned output (ElevenLabs, Pexels, render server)
* ``local``     a real tool ran on this machine (Piper, faster-whisper, auto-editor, Pillow)
* ``estimated`` output computed from the script, not measured (caption timings from word counts)
* ``practice``  a stand-in ran so the flow can be seen end to end; output is not publishable
* ``skipped``   the step did not apply or could not run, with the reason in ``detail``
* ``failed``    the step was tried and raised an error, kept in ``error``
* ``blocked``   a rule stopped the step (for example the fact check did not pass)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

StepMode = Literal["real", "local", "estimated", "practice", "skipped", "failed", "blocked"]
VideoMode = Literal["camera", "ai_voice"]
CompositionId = Literal["Vertical916", "Square11", "Landscape169"]
BuildStatus = Literal["rendered", "practice_not_rendered", "render_failed", "blocked"]

PUBLISHABLE_MODES: frozenset[str] = frozenset({"real", "local"})


class MediaStep(BaseModel):
    """One line in the build report."""

    name: str
    mode: StepMode
    provider: str = ""
    executed: bool = False
    detail: str = ""
    output_path: str | None = None
    error: str = ""
    fallback_from: str = ""


class CaptionWord(BaseModel):
    word: str
    start: float
    end: float


class VoiceResult(BaseModel):
    audio_path: str
    duration_sec: float
    duration_measured: bool = False
    provider: str
    mode: StepMode
    executed: bool
    text: str
    detail: str = ""
    # Word timings returned by the TTS provider itself (ElevenLabs "with-timestamps").
    alignment_words: list[CaptionWord] = Field(default_factory=list)


class CaptionResult(BaseModel):
    words: list[CaptionWord] = Field(default_factory=list)
    srt: str = ""
    provider: str
    mode: StepMode
    executed: bool
    duration_sec: float = 0.0
    detail: str = ""


class BRollAsset(BaseModel):
    """One stock clip. ``origin='sample'`` entries are placeholders and are never rendered."""

    src: str
    provider: str
    origin: Literal["live", "sample"] = "sample"
    external_id: str = ""
    page_url: str = ""
    preview_image: str = ""
    width: int = 0
    height: int = 0
    duration_sec: float = 0.0
    attribution: str = ""
    query: str = ""


class BRollSearchResult(BaseModel):
    provider: str
    mode: StepMode
    query: str
    assets: list[BRollAsset] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    detail: str = ""


class AutoCutResult(BaseModel):
    input_path: str
    output_path: str
    executed: bool
    mode: StepMode
    provider: str
    detail: str = ""
    command: list[str] = Field(default_factory=list)
    duration_before_sec: float | None = None
    duration_after_sec: float | None = None


class FaceCropHint(BaseModel):
    """Where a face cut-out should sit, as fractions of the thumbnail (0..1)."""

    anchor: Literal["left", "right", "center"] = "right"
    box: tuple[float, float, float, float] = (0.56, 0.08, 0.40, 0.84)  # x, y, w, h
    note: str = "Use a clear, front-facing frame from the camera clip. Leave the left side for the title."


class ThumbnailSpec(BaseModel):
    title: str
    subtitle: str = ""
    width: int = 1280
    height: int = 720
    canvas: str = "#eef2ff"
    ink: str = "#111827"
    accent: str = "#8ea9f8"
    coral: str = "#e17066"
    black: str = "#0d0e12"
    layout: Literal["text_left_face_right", "text_center"] = "text_left_face_right"
    face_crop: FaceCropHint = Field(default_factory=FaceCropHint)
    source_frame_path: str | None = None
    logo_path: str | None = None


class ThumbnailResult(BaseModel):
    spec: ThumbnailSpec
    png_path: str | None = None
    rendered: bool = False
    mode: StepMode = "skipped"
    provider: str = ""
    detail: str = ""


class RenderResult(BaseModel):
    status: Literal["rendered", "practice_not_rendered", "failed"]
    mode: StepMode
    provider: str
    composition: str
    out_file: str | None = None
    output_verified: bool = False
    duration_sec: float | None = None
    props_path: str | None = None
    detail: str = ""
    error: str = ""


# ---------------------------------------------------------------------------
# Render props: mirrors video_service/src/types.ts (camelCase on the wire).
# ---------------------------------------------------------------------------


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ScriptSegmentProps(_CamelModel):
    text: str
    start: float
    end: float


class BRollClipProps(_CamelModel):
    src: str
    start: float
    end: float
    origin: str = "live"


class CameraClipProps(_CamelModel):
    src: str
    trim_start_sec: float | None = None
    trim_end_sec: float | None = None


class MusicProps(_CamelModel):
    src: str
    volume: float = Field(default=0.12, ge=0.0, le=1.0)


class BrandColors(_CamelModel):
    canvas: str = "#eef2ff"
    ink: str = "#111827"
    accent: str = "#8ea9f8"
    coral: str = "#e17066"
    black: str = "#0d0e12"


class VideoProps(_CamelModel):
    hook_text: str = ""
    segments: list[ScriptSegmentProps] = Field(default_factory=list)
    captions: list[CaptionWord] = Field(default_factory=list)
    voiceover_src: str | None = None
    broll: list[BRollClipProps] = Field(default_factory=list)
    camera_clip: CameraClipProps | None = None
    music: MusicProps | None = None
    brand: BrandColors = Field(default_factory=BrandColors)
    logo_src: str | None = None
    platform: str = "tiktok"
    duration_sec: float | None = None
    hook_duration_sec: float = 3.0

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True, mode="json")


class MediaBuildResult(BaseModel):
    """What ``build_video`` did. Read ``status`` and ``steps``; never assume a video exists."""

    status: BuildStatus
    mode: VideoMode
    channel: str
    format_type: str
    blocked_reason: str = ""
    composition: str = ""
    work_dir: str = ""
    steps: list[MediaStep] = Field(default_factory=list)
    props: dict[str, Any] = Field(default_factory=dict)
    props_path: str | None = None
    video_path: str | None = None
    rendered: bool = False
    publishable: bool = False
    publish_blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    voice: VoiceResult | None = None
    captions: CaptionResult | None = None
    broll: BRollSearchResult | None = None
    autocut: AutoCutResult | None = None
    render: RenderResult | None = None
    thumbnail: ThumbnailResult | None = None

    def step(self, name: str) -> MediaStep | None:
        return next((s for s in self.steps if s.name == name), None)
