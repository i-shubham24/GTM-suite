"""Silence cuts for camera clips with the ``auto-editor`` CLI.

Real when the ``auto-editor`` binary is on PATH (or ``AUTO_EDITOR_BIN`` points to it).
Otherwise the practice stand-in passes the clip through untouched and reports ``executed=False``.
"""

from __future__ import annotations

import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path

from core.connectors.base import ConnectorHealth
from pillars.content.media._util import (
    env,
    force_practice_from_env,
    make_health,
    probe_duration,
)
from pillars.content.media.models import AutoCutResult, StepMode


class AutoCutter(ABC):
    service: str = "autocut"
    display_name: str = "Auto cut"
    category: str = "video"
    mode: StepMode = "practice"

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Whether cutting can run here."""

    @abstractmethod
    def cut(self, input_path: Path, out_dir: Path) -> AutoCutResult:
        """Remove silences from ``input_path`` and write the result into ``out_dir``."""


def _find_binary(explicit: str | None = None) -> str:
    if explicit:  # a path handed in by the caller is trusted as given
        return shutil.which(explicit) or explicit
    configured = env("AUTO_EDITOR_BIN")
    if configured:
        return shutil.which(configured) or (configured if Path(configured).exists() else "")
    return shutil.which("auto-editor") or ""


class AutoEditorCutter(AutoCutter):
    service = "auto_editor"
    display_name = "auto-editor (local)"
    mode: StepMode = "local"

    def __init__(
        self,
        binary: str | None = None,
        threshold: str = "4%",
        margin: str = "0.2sec",
        timeout_sec: int = 900,
    ) -> None:
        self.binary = _find_binary(binary)
        self.threshold = threshold
        self.margin = margin
        self.timeout_sec = timeout_sec

    @classmethod
    def available(cls) -> bool:
        return bool(_find_binary())

    def health(self) -> ConnectorHealth:
        ok = bool(self.binary)
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="healthy" if ok else "missing_binary",
            detail="auto-editor found." if ok else "pip install auto-editor (needs ffmpeg).",
            env_vars=["AUTO_EDITOR_BIN"],
        )

    def build_command(self, input_path: Path, output_path: Path) -> list[str]:
        return [
            self.binary,
            str(input_path),
            "--edit", f"audio:threshold={self.threshold}",
            "--margin", self.margin,
            "--no-open",
            "-o", str(output_path),
        ]

    def cut(self, input_path: Path, out_dir: Path) -> AutoCutResult:
        if not self.binary:
            raise RuntimeError("auto-editor is not installed.")
        if not input_path.exists():
            raise FileNotFoundError(f"Camera clip not found: {input_path}")
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"{input_path.stem}_cut{input_path.suffix or '.mp4'}"
        cmd = self.build_command(input_path, output_path)
        before = probe_duration(input_path)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_sec, check=False)
        if proc.returncode != 0 or not output_path.exists():
            raise RuntimeError(f"auto-editor exited with code {proc.returncode}: {(proc.stderr or '')[-300:]}")
        after = probe_duration(output_path)
        saved = f" Removed {before - after:.1f}s of silence." if before is not None and after is not None else ""
        return AutoCutResult(
            input_path=str(input_path),
            output_path=str(output_path),
            executed=True,
            mode="local",
            provider=self.service,
            detail=f"Silence cut with auto-editor (threshold {self.threshold}, margin {self.margin}).{saved}",
            command=cmd,
            duration_before_sec=before,
            duration_after_sec=after,
        )


class PracticeCutter(AutoCutter):
    service = "practice_autocut"
    display_name = "Practice cut (passthrough)"
    mode: StepMode = "practice"

    def health(self) -> ConnectorHealth:
        return make_health(
            service=self.service, display_name=self.display_name, mode="practice", healthy=True,
            status="practice", detail="Passes the clip through unchanged. Install auto-editor for real cuts.",
        )

    def cut(self, input_path: Path, out_dir: Path) -> AutoCutResult:
        dur = probe_duration(input_path)
        return AutoCutResult(
            input_path=str(input_path),
            output_path=str(input_path),
            executed=False,
            mode="practice",
            provider=self.service,
            detail="Practice: clip passed through with no cuts. auto-editor is not installed.",
            duration_before_sec=dur,
            duration_after_sec=dur,
        )


def select_autocutter(*, force_practice: bool = False) -> AutoCutter:
    if force_practice or force_practice_from_env():
        return PracticeCutter()
    if AutoEditorCutter.available():
        return AutoEditorCutter()
    return PracticeCutter()
