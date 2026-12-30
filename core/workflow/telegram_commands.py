"""Telegram text commands for the kill switches (Section D.7).

Commands (sent to the team bot):
    /stopall [reason]           stop all sending for every client
    /resume                     resume sending
    /pause <client> <workflow>  pause one workflow for one client
    /unpause <client> <workflow>
    /status                     show the current switches
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.orm import Session

from core.workflow.accuracy import get_controls, is_sending_stopped, set_stop_all_sending, set_workflow_pause

HELP_TEXT = "Commands: /stopall [reason], /resume, /pause <client> <workflow>, /unpause <client> <workflow>, /status"


def _allowed_chat(chat_id: Any) -> bool:
    """Only the configured team chat may flip switches (when TELEGRAM_CHAT_ID is set)."""
    expected = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not expected:
        return True
    return str(chat_id or "").strip() == expected


def handle_telegram_command(db: Session, text: str, *, chat_id: Any = None, sender: str = "telegram") -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return {"handled": False}
    if not _allowed_chat(chat_id):
        return {"handled": True, "ok": False, "reply": "This chat is not allowed to change sending switches."}
    parts = raw.split()
    cmd = parts[0].split("@", 1)[0].lower()
    args = parts[1:]
    who = f"telegram:{sender}"

    if cmd in ("/stopall", "/stop_all", "/stop"):
        reason = " ".join(args) or "Stopped from Telegram"
        set_stop_all_sending(db, active=True, reason=reason, set_by=who)
        return {"handled": True, "ok": True, "command": "stop_all", "reply": "All sending is STOPPED. Send /resume to start again."}
    if cmd in ("/resume", "/startall"):
        set_stop_all_sending(db, active=False, reason="Resumed from Telegram", set_by=who)
        return {"handled": True, "ok": True, "command": "resume", "reply": "Sending resumed."}
    if cmd in ("/pause", "/unpause"):
        if len(args) < 2:
            return {"handled": True, "ok": False, "reply": f"Usage: {cmd} <client> <workflow>"}
        try:
            res = set_workflow_pause(db, client_id=args[0], workflow=args[1], paused=cmd == "/pause", reason="From Telegram", set_by=who)
        except ValueError as exc:
            return {"handled": True, "ok": False, "reply": str(exc)}
        state = "paused" if res["paused"] else "running again"
        return {"handled": True, "ok": True, "command": cmd[1:], "reply": f"{args[1]} for {args[0]} is {state}."}
    if cmd == "/status":
        stopped = is_sending_stopped(db)
        lines = [f"Stop all sending: {'ON' if stopped else 'off'}"]
        for cid in ("humble_solutions", "assignxperts"):
            try:
                paused = get_controls(db, cid)["paused_workflows"]
            except ValueError:
                continue
            lines.append(f"{cid}: {', '.join(paused) if paused else 'no paused workflows'}")
        return {"handled": True, "ok": True, "command": "status", "reply": "\n".join(lines)}
    return {"handled": True, "ok": False, "reply": HELP_TEXT}
