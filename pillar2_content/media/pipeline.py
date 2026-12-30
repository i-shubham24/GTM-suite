"""Video build pipeline for the Content pillar.

``build_video(draft, mode)`` runs the steps for one approved script and returns a
``MediaBuildResult`` that says, step by step, what really ran:

* camera:   auto cut -> captions -> render props -> render (+ thumbnail)
* ai_voice: voice -> captions -> b-roll -> render props -> render (+ thumbnail)

Rules:

* A draft whose fact check did not pass is never rendered (status ``blocked``).
* A step that falls back to a stand-in says so (``mode="practice"`` + ``fallback_from`` + ``error``).
* ``rendered`` is true only when the render server confirmed the job; ``video_path`` is set only
  when the MP4 is visible on this machine. ``publishable`` lists every reason it is not.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from pillar2_content.interfaces import ContentDraftSpec
from pillar2_content.media._util import (
    estimate_speech_seconds,
    media_root,
    plain_text,
    probe_duration,
    short_error,
    slug_for,
)
from pillar2_content.media.autocut import AutoCutter, PracticeCutter, select_autocutter
from pillar2_content.media.broll import (
    BRollFinder,
    Orientation,
    keywords_from_text,
    plan_broll_timeline,
    select_broll_finder,
)
from pillar2_content.media.captions import (
    SENTENCE_END,
    CaptionEngine,
    EstimatedCaptions,
    captions_from_alignment,
    select_caption_engine,
)
from pillar2_content.media.models import (
    PUBLISHABLE_MODES,
    AutoCutResult,
    BrandColors,
    BRollClipProps,
    BRollSearchResult,
    CameraClipProps,
    CaptionResult,
    CaptionWord,
    CompositionId,
    MediaBuildResult,
    MediaStep,
    MusicProps,
    RenderResult,
    ScriptSegmentProps,
    ThumbnailResult,
    VideoMode,
    VideoProps,
    VoiceResult,
)
from pillar2_content.media.render_client import (
    Renderer,
    composition_for,
    select_render_client,
)
from pillar2_content.media.thumbnail import build_thumbnail_spec, render_thumbnail
from pillar2_content.media.voice import (
    PracticeVoice,
    VoiceAdapter,
    select_voice_adapter,
)

VIDEO_FORMATS = {"short_video", "long_video"}


@dataclass
class MediaAdapters:
    """The adapters a build uses. Inject your own in tests or from the connector registry."""

    voice: VoiceAdapter
    captions: CaptionEngine
    broll: BRollFinder
    autocut: AutoCutter
    renderer: Renderer
    draw_thumbnail: bool = True


def select_adapters(*, force_practice: bool = False) -> MediaAdapters:
    """Pick real adapters where keys or tools exist, practice stand-ins elsewhere."""
    return MediaAdapters(
        voice=select_voice_adapter(force_practice=force_practice),
        captions=select_caption_engine(force_practice=force_practice),
        broll=select_broll_finder(force_practice=force_practice),
        autocut=select_autocutter(force_practice=force_practice),
        renderer=select_render_client(force_practice=force_practice),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def spoken_text(hook: str, script: str) -> str:
    """What the AI voice reads: the hook, then the script (hook not repeated if the script starts with it)."""
    hook, script = hook.strip(), script.strip()
    if not hook or script.lower().startswith(hook.lower().rstrip(".!?")):
        return script
    joiner = " " if re.search(r"[.!?]$", hook) else ". "
    return f"{hook}{joiner}{script}"


def segments_from_words(words: list[CaptionWord], total_sec: float, fallback_text: str = "") -> list[ScriptSegmentProps]:
    """Sentence-level segments from word timings. Each segment runs until the next one starts."""
    segments: list[ScriptSegmentProps] = []
    current: list[CaptionWord] = []
    for w in words:
        current.append(w)
        if SENTENCE_END.search(w.word):
            segments.append(ScriptSegmentProps(text=" ".join(x.word for x in current), start=current[0].start, end=current[-1].end))
            current = []
    if current:
        segments.append(ScriptSegmentProps(text=" ".join(x.word for x in current), start=current[0].start, end=current[-1].end))
    if not segments and fallback_text.strip():
        return [ScriptSegmentProps(text=fallback_text.strip(), start=0.0, end=round(max(total_sec, 1.0), 3))]
    for i in range(len(segments) - 1):
        segments[i].end = segments[i + 1].start
    if segments:
        segments[-1].end = round(max(segments[-1].end, total_sec), 3)
    return segments


def _is_url(value: str) -> bool:
    return bool(re.match(r"^(https?:|data:)", value or "", re.IGNORECASE))


def _stage_local(path: str | Path, work_dir: Path, root: Path) -> Path:
    """Copy a local file into the work folder unless it already sits under the media root."""
    src = Path(path).resolve()
    try:
        src.relative_to(root.resolve())
        return src
    except ValueError:
        dest = work_dir / src.name
        if dest.resolve() != src:
            shutil.copy2(src, dest)
        return dest


def _orientation(composition: str) -> Orientation:
    return "portrait" if composition == "Vertical916" else "square" if composition == "Square11" else "landscape"


def _blocked(draft: ContentDraftSpec, mode: VideoMode, reason: str) -> MediaBuildResult:
    return MediaBuildResult(
        status="blocked",
        mode=mode,
        channel=draft.channel,
        format_type=draft.format_type,
        blocked_reason=reason,
        steps=[MediaStep(name="gate", mode="blocked", detail=reason)],
        publish_blockers=[reason],
    )


def check_gate(draft: ContentDraftSpec, mode: VideoMode, camera_clip_path: str | Path | None) -> str:
    """Return a plain reason the build must not start, or an empty string."""
    if not draft.fact_check_passed:
        return "Fact check did not pass. Fix or remove the flagged claims, then try again."
    if draft.format_type not in VIDEO_FORMATS:
        return f"This draft is a {draft.format_type.replace('_', ' ')}, not a video."
    if not plain_text(draft.script_body):
        return "The script is empty."
    if mode == "camera":
        if not camera_clip_path:
            return "Camera track needs a recorded clip. Upload one first."
        if not Path(camera_clip_path).is_file():
            return "The camera clip file was not found."
    return ""


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def build_video(
    draft: ContentDraftSpec,
    mode: VideoMode = "ai_voice",
    *,
    camera_clip_path: str | Path | None = None,
    adapters: MediaAdapters | None = None,
    force_practice: bool = False,
    work_dir: str | Path | None = None,
    composition: CompositionId | None = None,
    platform: str | None = None,
    brand: BrandColors | None = None,
    music_path: str | None = None,
    music_volume: float = 0.12,
    logo_path: str | None = None,
    broll_count: int = 4,
    broll_query: str | None = None,
    thumbnail_frame_path: str | None = None,
    hook_duration_sec: float = 3.0,
) -> MediaBuildResult:
    reason = check_gate(draft, mode, camera_clip_path)
    if reason:
        return _blocked(draft, mode, reason)

    ad = adapters or select_adapters(force_practice=force_practice)
    root = media_root()
    slug = slug_for(draft.entity_id, draft.channel, mode, draft.script_body[:400])
    wd = Path(work_dir) if work_dir else root / f"{draft.channel}_{slug}"
    wd.mkdir(parents=True, exist_ok=True)

    hook = plain_text(draft.hooks[0]) if draft.hooks else ""
    script = plain_text(draft.script_body)
    comp: CompositionId = composition or composition_for(draft.channel, draft.format_type)
    brand_colors = brand or BrandColors()
    steps: list[MediaStep] = []
    warnings: list[str] = []

    voice: VoiceResult | None = None
    autocut: AutoCutResult | None = None
    broll_res: BRollSearchResult | None = None
    broll_clips: list[BRollClipProps] = []
    camera_props: CameraClipProps | None = None
    voiceover_src: str | None = None

    # -- media source -----------------------------------------------------
    if mode == "camera":
        clip = _stage_local(str(camera_clip_path), wd, root)  # presence checked by the gate
        try:
            autocut = ad.autocut.cut(clip, wd)
            steps.append(MediaStep(name="autocut", mode=autocut.mode, provider=autocut.provider,
                                   executed=autocut.executed, detail=autocut.detail, output_path=autocut.output_path))
        except Exception as exc:  # noqa: BLE001 - any tool failure falls back to passthrough
            autocut = PracticeCutter().cut(clip, wd)
            steps.append(MediaStep(name="autocut", mode="practice", provider=autocut.provider, executed=False,
                                   detail="Auto cut failed, so the clip was used uncut.", output_path=autocut.output_path,
                                   error=short_error(exc), fallback_from=ad.autocut.service))
        if not autocut.executed:
            warnings.append("Clip was not auto cut. Silences are still in the video.")
        media_path = Path(autocut.output_path)
        media_duration = autocut.duration_after_sec or probe_duration(media_path)
        duration_known = media_duration is not None
        if media_duration is None:
            media_duration = estimate_speech_seconds(script)
            warnings.append("Clip length could not be measured (no ffprobe). Using an estimate from the script.")
        camera_props = CameraClipProps(src=str(media_path))
        steps.append(MediaStep(name="voice", mode="skipped", detail="Camera track uses the recorded voice."))
        captions = _run_captions(ad.captions, media_path, script, media_duration, steps)
    else:
        text = spoken_text(hook, script)
        try:
            voice = ad.voice.synthesize(text, wd)
            steps.append(MediaStep(name="voice", mode=voice.mode, provider=voice.provider, executed=voice.executed,
                                   detail=voice.detail, output_path=voice.audio_path))
        except Exception as exc:  # noqa: BLE001
            voice = PracticeVoice().synthesize(text, wd)
            steps.append(MediaStep(name="voice", mode="practice", provider=voice.provider, executed=False,
                                   detail="Voice generation failed, so a silent practice track was used.",
                                   output_path=voice.audio_path, error=short_error(exc), fallback_from=ad.voice.service))
        media_path = Path(voice.audio_path)
        media_duration = voice.duration_sec
        duration_known = voice.duration_measured
        voiceover_src = str(media_path)
        steps.append(MediaStep(name="autocut", mode="skipped", detail="AI voice track has no camera clip to cut."))
        if voice.alignment_words:
            captions = captions_from_alignment(voice.alignment_words, voice.provider, media_duration)
            steps.append(MediaStep(name="captions", mode=captions.mode, provider=captions.provider, executed=True,
                                   detail=captions.detail))
        elif voice.mode == "practice":
            captions = EstimatedCaptions().transcribe(None, text, media_duration)
            steps.append(MediaStep(name="captions", mode="estimated", provider=captions.provider, executed=False,
                                   detail="Voice is a silent practice track, so caption timings were estimated from the script."))
        else:
            captions = _run_captions(ad.captions, media_path, text, media_duration, steps)

    segments = segments_from_words(captions.words, media_duration, fallback_text=script)

    # -- b-roll (AI voice only) --------------------------------------------
    if mode == "ai_voice":
        query = broll_query or " ".join(keywords_from_text(f"{hook} {script}", 3)) or draft.channel
        try:
            broll_res = ad.broll.search(query, broll_count, _orientation(comp))
        except Exception as exc:  # noqa: BLE001
            broll_res = BRollSearchResult(provider=ad.broll.service, mode="failed", query=query, warnings=[short_error(exc)],
                                          detail="B-roll search failed.")
        broll_clips = plan_broll_timeline(broll_res.assets, segments)
        samples = sum(1 for a in broll_res.assets if a.origin == "sample")
        detail = broll_res.detail
        if samples:
            detail += f" {samples} sample placeholder(s) left out of the render."
        if not broll_clips:
            detail += " The video uses the plain card layout instead of footage."
        steps.append(MediaStep(
            name="broll",
            mode=broll_res.mode if broll_res.mode in {"real", "failed"} else "practice",
            provider=broll_res.provider,
            executed=broll_res.mode == "real",
            detail=detail.strip(),
            error="; ".join(broll_res.warnings) if broll_res.mode == "failed" else "",
        ))
        warnings.extend(broll_res.warnings)
    else:
        steps.append(MediaStep(name="broll", mode="skipped", detail="Camera track uses the recorded footage."))

    # -- extras: music and logo ----------------------------------------------
    music_props: MusicProps | None = None
    if music_path:
        if _is_url(music_path):
            music_props = MusicProps(src=music_path, volume=music_volume)
        elif Path(music_path).is_file():
            music_props = MusicProps(src=str(_stage_local(music_path, wd, root)), volume=music_volume)
        else:
            warnings.append("Music file not found, so the video has no background music.")
    logo_src: str | None = None
    if logo_path:
        if _is_url(logo_path):
            logo_src = logo_path
        elif Path(logo_path).is_file():
            logo_src = str(_stage_local(logo_path, wd, root))
        else:
            warnings.append("Logo file not found, so no logo was added.")

    # -- props + render -------------------------------------------------------
    props = VideoProps(
        hook_text=hook,
        segments=segments,
        captions=captions.words,
        voiceover_src=voiceover_src,
        broll=broll_clips,
        camera_clip=camera_props,
        music=music_props,
        brand=brand_colors,
        logo_src=logo_src,
        platform=platform or draft.channel,
        duration_sec=round(media_duration + 0.3, 3) if duration_known else None,
        hook_duration_sec=hook_duration_sec,
    )
    props_path = wd / "render_props.json"
    out_file = f"{draft.channel}_{slug}_{comp}.mp4"
    try:
        render = ad.renderer.render(comp, props, out_file, props_path)
    except Exception as exc:  # noqa: BLE001
        render = RenderResult(status="failed", mode="failed", provider=ad.renderer.service, composition=comp,
                              props_path=str(props_path) if props_path.exists() else None, error=short_error(exc),
                              detail="Render call raised an error. No video was made.")
    steps.append(MediaStep(name="render", mode=render.mode, provider=render.provider,
                           executed=render.status == "rendered", detail=render.detail,
                           output_path=render.out_file, error=render.error))

    # -- thumbnail ------------------------------------------------------------
    thumb: ThumbnailResult | None = None
    if ad.draw_thumbnail:
        spec = build_thumbnail_spec(hook=hook, channel=draft.channel, format_type=draft.format_type, brand=brand_colors,
                                    source_frame_path=thumbnail_frame_path, logo_path=logo_src, script_fallback=script)
        try:
            thumb = render_thumbnail(spec, wd / "thumbnail.png")
        except Exception as exc:  # noqa: BLE001
            thumb = ThumbnailResult(spec=spec, rendered=False, mode="failed", provider="pillow",
                                    detail=f"Thumbnail drawing failed: {short_error(exc)}")
        steps.append(MediaStep(name="thumbnail", mode=thumb.mode, provider=thumb.provider, executed=thumb.rendered,
                               detail=thumb.detail, output_path=thumb.png_path))
    else:
        steps.append(MediaStep(name="thumbnail", mode="skipped", detail="Thumbnail turned off for this build."))

    # -- verdict --------------------------------------------------------------
    rendered = render.status == "rendered"
    blockers: list[str] = []
    if not rendered:
        blockers.append("No video was rendered.")
    elif not render.output_verified:
        blockers.append("The render server reported a video, but the file was not found on this machine.")
    if voice is not None and voice.mode not in PUBLISHABLE_MODES:
        blockers.append("Voiceover is a silent practice track.")
    if captions.mode not in PUBLISHABLE_MODES:
        blockers.append("Captions are estimated from the script, not transcribed. Check sync or install faster-whisper.")
    status = "rendered" if rendered else "practice_not_rendered" if render.status == "practice_not_rendered" else "render_failed"

    return MediaBuildResult(
        status=status,
        mode=mode,
        channel=draft.channel,
        format_type=draft.format_type,
        composition=comp,
        work_dir=str(wd),
        steps=steps,
        props=props.to_payload(),
        props_path=render.props_path,
        video_path=render.out_file if rendered and render.output_verified else None,
        rendered=rendered,
        publishable=not blockers,
        publish_blockers=blockers,
        warnings=warnings,
        voice=voice,
        captions=captions,
        broll=broll_res,
        autocut=autocut,
        render=render,
        thumbnail=thumb,
    )


def _run_captions(
    engine: CaptionEngine, media_path: Path, script: str, duration: float, steps: list[MediaStep]
) -> CaptionResult:
    try:
        result = engine.transcribe(media_path, script, duration)
        if engine.mode in PUBLISHABLE_MODES and not result.words:
            raise RuntimeError("Transcription returned no words.")
        steps.append(MediaStep(name="captions", mode=result.mode, provider=result.provider, executed=result.executed,
                               detail=result.detail))
        return result
    except Exception as exc:  # noqa: BLE001
        result = EstimatedCaptions().transcribe(None, script, duration)
        steps.append(MediaStep(name="captions", mode="estimated", provider=result.provider, executed=False,
                               detail="Transcription failed, so caption timings were estimated from the script.",
                               error=short_error(exc), fallback_from=engine.service))
        return result
