"""Pillar 2 Dual-Mode Video Producer (Local TTS+Whisper+FFmpeg & ElevenLabs/HeyGen + Postiz)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.config import get_settings
from pillar2_content.interfaces import ContentDraftSpec, VideoRenderConfig, VideoRendererInterface


def _format_srt_ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_srt_from_script(script_body: str, hook: str = "") -> str:
    """Split a script into readable ~3.5-second timed .srt subtitle cues."""
    combined = f"{hook.strip()}. {script_body.strip()}" if hook.strip() else script_body.strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", combined) if s.strip()]
    if not sentences:
        sentences = ["Quick growth tip from our team."]
    cues: list[str] = []
    cur = 0.0
    for idx, line in enumerate(sentences[:24], start=1):
        word_count = max(3, len(line.split()))
        dur = max(2.2, min(5.5, word_count * 0.42))
        cues.append(f"{idx}\n{_format_srt_ts(cur)} --> {_format_srt_ts(cur + dur)}\n{line}\n")
        cur += dur
    return "\n".join(cues)


class VideoProducer(VideoRendererInterface):
    """Builds deterministic render manifests/commands and real SRT/media outputs when tools exist."""

    def render(self, draft: ContentDraftSpec, config: VideoRenderConfig) -> str:
        settings = get_settings()
        renders_dir = settings.data_dir / "renders"
        renders_dir.mkdir(parents=True, exist_ok=True)

        slug = hashlib.sha256(f"{draft.channel}:{draft.script_body[:120]}".encode("utf-8")).hexdigest()[:12]
        out_mp4 = renders_dir / f"{draft.channel}_{slug}.mp4"
        manifest_path = renders_dir / f"{draft.channel}_{slug}_job.json"

        job = self.build_render_plan(draft, config, str(out_mp4))
        manifest_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
        return str(manifest_path)

    def render_subtitles_and_assets(self, draft: ContentDraftSpec, config: VideoRenderConfig) -> dict[str, Any]:
        """Always generate real .srt captions + voice script, and execute edge-tts/ffmpeg if installed."""
        settings = get_settings()
        renders_dir = settings.data_dir / "renders"
        renders_dir.mkdir(parents=True, exist_ok=True)

        slug = f"{draft.channel}_{hashlib.sha256(f'{draft.channel}:{draft.script_body[:120]}'.encode('utf-8')).hexdigest()[:12]}"
        srt_path = renders_dir / f"{slug}.srt"
        txt_path = renders_dir / f"{slug}_voiceover.txt"
        mp3_path = renders_dir / f"{slug}.mp3"
        mp4_path = renders_dir / f"{slug}.mp4"
        manifest_path = renders_dir / f"{slug}_job.json"

        hook = draft.hooks[0] if draft.hooks else ""
        srt_text = build_srt_from_script(draft.script_body, hook=hook)
        srt_path.write_text(srt_text, encoding="utf-8")
        txt_path.write_text(f"{hook}\n\n{draft.script_body}".strip(), encoding="utf-8")

        executed_media = False
        has_mp4 = False
        execution_note = "Generated timed .srt captions and voiceover script ready for editing."

        edge_tts_bin = shutil.which("edge-tts")
        ffmpeg_bin = shutil.which("ffmpeg")
        if config.mode == "local_ffmpeg" and edge_tts_bin and ffmpeg_bin:
            try:
                subprocess.run(
                    [edge_tts_bin, "--text", txt_path.read_text(encoding="utf-8")[:1500], "--write-media", str(mp3_path)],
                    check=True,
                    timeout=35,
                    capture_output=True,
                )
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=#141416:s=1080x1920:r=30",
                        "-i",
                        str(mp3_path),
                        "-c:v",
                        "libx264",
                        "-c:a",
                        "aac",
                        "-shortest",
                        str(mp4_path),
                    ],
                    check=True,
                    timeout=45,
                    capture_output=True,
                )
                executed_media = mp4_path.exists()
                has_mp4 = mp4_path.exists()
                execution_note = "Rendered local voiceover MP3 + 1080x1920 vertical MP4 + timed SRT captions."
            except Exception as exc:  # noqa: BLE001
                execution_note = f"Generated timed .srt + voice script (local media tool fallback: {str(exc)[:60]})."
        elif config.mode == "local_ffmpeg":
            execution_note = "Generated timed .srt captions + voiceover script (install edge-tts and ffmpeg to auto-encode MP4)."

        plan = self.build_render_plan(draft, config, str(mp4_path))
        plan["srt_file"] = srt_path.name
        plan["voiceover_file"] = txt_path.name
        plan["executed_local_media"] = executed_media
        manifest_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

        return {
            "manifest_path": str(manifest_path),
            "srt_filename": srt_path.name,
            "voiceover_filename": txt_path.name,
            "mp4_filename": mp4_path.name if has_mp4 else None,
            "executed_local_media": executed_media,
            "note": execution_note,
            "plan": plan,
        }

    def build_render_plan(self, draft: ContentDraftSpec, config: VideoRenderConfig, output_mp4: str) -> dict[str, Any]:
        if config.mode == "local_ffmpeg":
            return {
                "mode": "local_ffmpeg",
                "tts_step": f"{config.tts_provider} --text-file script.txt --write-media voice.mp3",
                "whisper_step": "faster-whisper voice.mp3 --model base --output_format srt"
                if config.captions_enabled
                else "skipped",
                "ffmpeg_step": (
                    f'ffmpeg -y -i broll_loop.mp4 -i voice.mp3 -vf "subtitles=voice.srt" '
                    f"-c:v libx264 -c:a aac -shortest {output_mp4}"
                ),
                "output_target": output_mp4,
            }
        return {
            "mode": "api_avatar",
            "elevenlabs_voice_step": {"provider": config.tts_provider or "elevenlabs", "text": draft.script_body},
            "avatar_step": {"provider": config.avatar_provider or "heygen", "aspect_ratio": "9:16"},
            "output_target": output_mp4,
        }

    @staticmethod
    def build_postiz_payload(draft: ContentDraftSpec, schedule_iso: str = "") -> dict[str, Any]:
        """Format approved Pillar 2 draft for Postiz / social scheduler ingestion."""
        return {
            "channel": draft.channel,
            "format_type": draft.format_type,
            "content": draft.script_body,
            "hook": draft.hooks[0] if draft.hooks else "",
            "schedule_at": schedule_iso or "queue_next_slot",
        }
