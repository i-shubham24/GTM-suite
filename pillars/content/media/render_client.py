"""Client for the Remotion render server in ``video_service/`` (POST /render, GET /health).

Real when the server answers ``GET /health`` at ``VIDEO_SERVICE_URL`` (default
``http://127.0.0.1:3123``). Otherwise the practice client writes the props JSON next to where the
video would go and reports ``status="practice_not_rendered"``. A render is only reported as
``rendered`` when the server says so, and ``output_verified`` is only true when the MP4 exists here.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

import httpx

from core.connectors.base import ConnectorHealth
from pillars.content.media._util import (
    HEALTH_TIMEOUT,
    env,
    force_practice_from_env,
    make_health,
    short_error,
)
from pillars.content.media.models import (
    CompositionId,
    RenderResult,
    StepMode,
    VideoProps,
)

DEFAULT_SERVICE_URL = "http://127.0.0.1:3123"
COMPOSITIONS: tuple[str, ...] = ("Vertical916", "Square11", "Landscape169")


def composition_for(channel: str, format_type: str) -> CompositionId:
    """Pick the frame shape for a channel and format."""
    if format_type == "long_video":
        return "Landscape169"
    if channel == "linkedin":
        return "Square11"
    if channel == "x":
        return "Landscape169"
    return "Vertical916"


def write_props_file(props: VideoProps | dict[str, Any], path: Path) -> Path:
    payload = props.to_payload() if isinstance(props, VideoProps) else props
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


class Renderer(ABC):
    service: str = "render"
    display_name: str = "Video render"
    category: str = "video"
    mode: StepMode = "practice"

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Whether rendering can run."""

    @abstractmethod
    def render(
        self,
        composition: str,
        props: VideoProps | dict[str, Any],
        out_file: str,
        props_path: Path,
    ) -> RenderResult:
        """Render (or record a practice render) and say exactly what happened."""


class RenderClient(Renderer):
    service = "remotion_render"
    display_name = "Remotion render server"
    mode: StepMode = "real"
    env_vars: ClassVar[list[str]] = ["VIDEO_SERVICE_URL", "VIDEO_SERVICE_TOKEN"]

    def __init__(self, base_url: str | None = None, token: str | None = None, render_timeout_sec: float = 900.0) -> None:
        self.base_url = (env("VIDEO_SERVICE_URL", base_url) or DEFAULT_SERVICE_URL).rstrip("/")
        self.token = env("VIDEO_SERVICE_TOKEN", token)
        self.render_timeout = httpx.Timeout(render_timeout_sec, connect=3.0)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def health(self) -> ConnectorHealth:
        try:
            resp = httpx.get(f"{self.base_url}/health", headers=self._headers(), timeout=HEALTH_TIMEOUT)
            data = resp.json() if resp.status_code == 200 else {}
            ok = bool(data.get("ok"))
            detail = (
                f"Render server is up at {self.base_url}." if ok
                else f"Render server answered HTTP {resp.status_code} at {self.base_url}."
            )
        except (httpx.HTTPError, ValueError) as exc:
            ok, detail = False, f"Render server not reachable at {self.base_url} ({type(exc).__name__})."
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="healthy" if ok else "error", detail=detail, env_vars=self.env_vars,
        )

    def render(
        self,
        composition: str,
        props: VideoProps | dict[str, Any],
        out_file: str,
        props_path: Path,
    ) -> RenderResult:
        if composition not in COMPOSITIONS:
            raise ValueError(f"Unknown composition {composition!r}. Use one of {', '.join(COMPOSITIONS)}.")
        payload = props.to_payload() if isinstance(props, VideoProps) else dict(props)
        write_props_file(payload, props_path)
        try:
            resp = httpx.post(
                f"{self.base_url}/render",
                json={"composition": composition, "props": payload, "outFile": out_file},
                headers=self._headers(),
                timeout=self.render_timeout,
            )
        except httpx.HTTPError as exc:
            return RenderResult(
                status="failed", mode="failed", provider=self.service, composition=composition,
                props_path=str(props_path), error=short_error(exc),
                detail="The render request did not complete. No video was made.",
            )
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code != 200:
            return RenderResult(
                status="failed", mode="failed", provider=self.service, composition=composition,
                props_path=str(props_path), error=str(data.get("error") or f"HTTP {resp.status_code}")[:500],
                detail=f"Render server refused or failed the job (HTTP {resp.status_code}). No video was made.",
            )
        out = str(data.get("outFile") or "")
        verified = bool(out) and Path(out).is_file() and Path(out).stat().st_size > 0
        duration = data.get("durationSec")
        return RenderResult(
            status="rendered",
            mode="real",
            provider=self.service,
            composition=composition,
            out_file=out or None,
            output_verified=verified,
            duration_sec=float(duration) if duration is not None else None,
            props_path=str(props_path),
            detail="Rendered by the Remotion server."
            + ("" if verified else " The file is not visible from this machine, so it was not verified."),
        )


class PracticeRenderClient(Renderer):
    service = "practice_render"
    display_name = "Practice render (props only)"
    mode: StepMode = "practice"

    def __init__(self, reason: str = "") -> None:
        self.reason = reason

    def health(self) -> ConnectorHealth:
        return make_health(
            service=self.service, display_name=self.display_name, mode="practice", healthy=True, status="practice",
            detail=self.reason or "Writes the render props JSON only. Start video_service to render for real.",
        )

    def render(
        self,
        composition: str,
        props: VideoProps | dict[str, Any],
        out_file: str,
        props_path: Path,
    ) -> RenderResult:
        write_props_file(props, props_path)
        reason = f" {self.reason}" if self.reason else ""
        return RenderResult(
            status="practice_not_rendered",
            mode="practice",
            provider=self.service,
            composition=composition,
            out_file=None,
            output_verified=False,
            props_path=str(props_path),
            detail=f"Practice: props saved, no video was rendered.{reason}",
        )


def select_render_client(
    *,
    force_practice: bool = False,
    base_url: str | None = None,
    token: str | None = None,
) -> Renderer:
    if force_practice or force_practice_from_env():
        return PracticeRenderClient("Practice mode is on.")
    client = RenderClient(base_url=base_url, token=token)
    health = client.health()
    if health.healthy:
        return client
    return PracticeRenderClient(health.detail)
