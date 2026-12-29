"""Claude Siri Voice + Text Agentic Copilot API routes."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.agent.orchestrator import AgentCommandResult, ClaudeAgentOrchestrator
from core.db.connection import get_db
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentCommandRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    entity_id: str = "humble_solutions"
    current_domain: str = "command"
    current_sub_option: str = "overview"
    voice_input: bool = False


@router.post("/command", response_model=AgentCommandResult)
def execute_agent_command(
    payload: AgentCommandRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> AgentCommandResult:
    """Execute a voice or text command via ClaudeAgentOrchestrator."""
    orchestrator = ClaudeAgentOrchestrator(db)
    return orchestrator.run_command(
        message=payload.message,
        entity_id=payload.entity_id,
        current_domain=payload.current_domain,
        current_sub_option=payload.current_sub_option,
        voice_input=payload.voice_input,
    )


@router.post("/autopilot", response_model=AgentCommandResult)
def run_agent_autopilot(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> AgentCommandResult:
    """Trigger the multi-pillar GTM autopilot sprint."""
    orchestrator = ClaudeAgentOrchestrator(db)
    return orchestrator.run_autopilot_sprint(entity_id=entity_id)


@router.post("/transcribe")
async def transcribe_voice_audio(
    file: UploadFile = File(...),
    _user: str = Depends(require_auth),
) -> dict:
    """Optional local faster-whisper audio fallback; returns HTTP 200 cleanly if unavailable."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {
            "text": "",
            "engine": "browser_speech_recommended",
            "available": False,
            "detail": "Browser Web Speech API active; install faster-whisper for local server fallback.",
        }

    suffix = Path(file.filename or "voice.webm").suffix or ".webm"
    raw_bytes = await file.read()
    if not raw_bytes:
        return {
            "text": "",
            "engine": "faster_whisper",
            "available": True,
            "detail": "Empty audio payload received.",
        }

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = tmp.name

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(tmp_path, beam_size=1)
        transcript = " ".join(seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()).strip()
        return {
            "text": transcript,
            "engine": "faster_whisper",
            "available": True,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "text": "",
            "engine": "faster_whisper_fallback",
            "available": False,
            "detail": f"Local audio transcription skipped: {str(exc).splitlines()[0][:140]}",
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
