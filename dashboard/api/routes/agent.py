"""Assistant API: chat/voice commands, confirmation of pending actions, briefing, activity feed."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.agent.orchestrator import AgentCommandResult, ClaudeAgentOrchestrator
from core.assistant.activity import activity_feed
from core.assistant.confirm import PendingActionError
from core.db.connection import get_db
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/agent", tags=["agent"])


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(..., max_length=4000)


class AgentCommandRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)  # earlier turns, oldest first, so follow-ups work
    entity_id: str = "humble_solutions"
    current_domain: str = "command"
    current_sub_option: str = "overview"
    voice_input: bool = False


class ConfirmRequest(BaseModel):
    token: str = Field(..., min_length=8, max_length=200)
    entity_id: str = "humble_solutions"


@router.post("/command", response_model=AgentCommandResult)
def execute_agent_command(
    payload: AgentCommandRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> AgentCommandResult:
    """One assistant turn. Actions that send, approve or flip switches come back as a pending action."""
    try:
        return ClaudeAgentOrchestrator(db).run_command(
            message=payload.message,
            entity_id=payload.entity_id,
            current_domain=payload.current_domain,
            current_sub_option=payload.current_sub_option,
            voice_input=payload.voice_input,
            user=user,
            history=[t.model_dump() for t in payload.history],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/confirm", response_model=AgentCommandResult)
def confirm_agent_action(
    payload: ConfirmRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> AgentCommandResult:
    """Run a pending action. The token is single use, expires in 10 minutes and is bound to client + user."""
    try:
        return ClaudeAgentOrchestrator(db).confirm(payload.token, payload.entity_id, user=user)
    except PendingActionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/cancel", response_model=AgentCommandResult)
def cancel_agent_action(
    payload: ConfirmRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> AgentCommandResult:
    try:
        return ClaudeAgentOrchestrator(db).cancel(payload.token, payload.entity_id, user=user)
    except PendingActionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/autopilot", response_model=AgentCommandResult)
def run_agent_briefing(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> AgentCommandResult:
    """Read-only daily briefing (replaces the old multi-pillar autopilot). Runs and sends nothing."""
    return ClaudeAgentOrchestrator(db).briefing(entity_id=entity_id, user=user)


@router.get("/mode")
def get_agent_mode(
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    orch = ClaudeAgentOrchestrator(db)
    mode = orch.resolve_mode(entity_id)
    return {"entity_id": entity_id, "mode": mode, "model": orch.thinker_model()[0] if mode == "real" else "practice-rules"}


@router.get("/activity")
def get_activity(
    client_id: str = Query(default="humble_solutions"),
    limit: int = Query(default=40, ge=1, le=200),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    """Plain-language activity feed from runs, AI calls, alerts and sends. Read-only."""
    try:
        return activity_feed(db, client_id, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
            "detail": "Browser speech input is used; install faster-whisper for a local server fallback.",
        }

    suffix = Path(file.filename or "voice.webm").suffix or ".webm"
    raw_bytes = await file.read()
    if not raw_bytes:
        return {"text": "", "engine": "faster_whisper", "available": True, "detail": "Empty audio payload received."}

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = tmp.name
        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(tmp_path, beam_size=1)
        transcript = " ".join(seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()).strip()
        return {"text": transcript, "engine": "faster_whisper", "available": True}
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
