"""GTM Suite MCP connector: use GTM Suite from Claude (Desktop / Code) or Antigravity.

A Model Context Protocol server over Streamable HTTP (JSON responses), mounted at ``POST /mcp``.
It exposes the same tools as the in-app assistant, with the same safety rules:

- **One company per call.** Every tool takes a required ``company`` (``humble_solutions`` or
  ``assignxperts``). Records of the other company are never visible, and pillars switched off
  for that company refuse to run.
- **Confirm before acting.** Tools that approve, send, record a post or flip a switch do nothing
  at first: they return a preview and a one-time ``confirm_token`` (10 minutes, bound to the
  company and the person). Only ``confirm_action`` with that token carries the action out, and
  the normal send checks (Stop all sending, pauses, validators, duplicate guard) still apply.
- **Per-person tokens.** ``Authorization: Bearer <token>`` where tokens come from
  ``MCP_TOKENS`` (``name:token,name:token``). Each person's confirmations are theirs alone.
  With ``AUTH_ENABLED=false`` and no tokens set (local dev only) calls run as ``local-operator``.
"""

from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.assistant.confirm import PendingActionError, pending_store
from core.assistant.tools import AssistantContext, ToolDef, ToolInputError, ToolResult, execute_confirmed, get_tool, run_tool, visible_tools
from core.config import get_settings
from core.db.connection import get_db
from core.db.models import EntityRecord
from core.workflow.pillars import is_pillar_active_for_client

router = APIRouter(tags=["mcp"])

SERVER_NAME = "gtm-suite"
SERVER_VERSION = "1.0.0"
SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "GTM Suite runs go-to-market work for two separate brands: humble_solutions and assignxperts. "
    "Always pass the right `company`; never mix their data. Pillars: jobs (freelance proposals), content "
    "(topics, weekly plan, scripts, posts), communities (buyer threads and replies), outbound (leads, "
    "emails, replies). Start with `today` for what needs attention. Drafting tools only write drafts; "
    "a person posts or sends. Tools marked 'needs confirmation' return a confirm_token: show the person "
    "the summary and effect, and call confirm_action only after they say yes in this chat."
)

# Meta tools that are not in the assistant registry.
_COMPANY_DESC = "Which brand: humble_solutions or assignxperts."


def _tokens() -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in (get_settings().mcp_tokens or "").split(","):
        name, _, token = pair.strip().partition(":")
        if name.strip() and len(token.strip()) >= 24:
            out[token.strip()] = name.strip()
    return out


def _user_for(request: Request) -> str | None:
    tokens = _tokens()
    header = request.headers.get("authorization", "")
    given = header[7:].strip() if header.lower().startswith("bearer ") else ""
    for token, name in tokens.items():
        if given and hmac.compare_digest(given, token):
            return f"mcp:{name}"
    if not tokens and not get_settings().auth_enabled:
        return "local-operator"
    return None


def _companies(db: Session) -> list[dict[str, str]]:
    rows = db.scalars(select(EntityRecord).order_by(EntityRecord.id)).all()
    return [{"id": r.id, "name": getattr(r, "name", "") or r.id} for r in rows]


def _with_company(schema: dict[str, Any], company_ids: list[str]) -> dict[str, Any]:
    props = dict(schema.get("properties") or {})
    props = {"company": {"type": "string", "enum": company_ids, "description": _COMPANY_DESC}, **props}
    required = ["company", *[r for r in (schema.get("required") or []) if r != "company"]]
    return {**schema, "type": "object", "properties": props, "required": required}


def _tool_entry(t: ToolDef, company_ids: list[str]) -> dict[str, Any]:
    desc = t.description
    if t.side_effect:
        desc += " Needs confirmation: returns a confirm_token; call confirm_action after the person agrees."
    return {
        "name": t.name,
        "description": desc,
        "inputSchema": _with_company(t.schema, company_ids),
        "annotations": {"readOnlyHint": False if t.side_effect else t.name.startswith(_READ_PREFIXES), "destructiveHint": t.side_effect, "openWorldHint": False},
    }


_READ_PREFIXES = ("list_", "today", "inbox_summary", "inbox_item_detail", "controls_status", "automation_levels", "company_profile", "communities_list", "jobs_list", "outbound_list", "outbound_campaign", "content_list")


def _meta_tools(company_ids: list[str]) -> list[dict[str, Any]]:
    token = {"type": "string", "description": "The confirm_token returned by the action."}
    return [
        {
            "name": "list_companies",
            "description": "The brands in GTM Suite and which pillars are on for each.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "today",
            "description": "What needs attention today for one company: Inbox items waiting, today's tasks and safety switches.",
            "inputSchema": _with_company({"type": "object", "properties": {}}, company_ids),
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "confirm_action",
            "description": "Carry out an action the person has agreed to, using its confirm_token. Only call after an explicit yes.",
            "inputSchema": _with_company({"type": "object", "properties": {"confirm_token": token}, "required": ["confirm_token"]}, company_ids),
            "annotations": {"destructiveHint": True},
        },
        {
            "name": "cancel_action",
            "description": "Cancel a pending action so its confirm_token can no longer be used.",
            "inputSchema": _with_company({"type": "object", "properties": {"confirm_token": token}, "required": ["confirm_token"]}, company_ids),
        },
    ]


def _text(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, default=str, ensure_ascii=False)}], "isError": is_error}


def _result(res: ToolResult) -> dict[str, Any]:
    body = {"status": res.status, "result": res.text, "data": res.data, "items": res.items[:20]}
    return _text(body, is_error=res.status == "error")


def _call_tool(db: Session, user: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    company_ids = [c["id"] for c in _companies(db)]
    if name == "list_companies":
        from core.workflow.pillars import get_client_active_pillars

        return _text({"companies": [{**c, "active_pillars": get_client_active_pillars(db, c["id"])} for c in _companies(db)]})

    company = str(args.pop("company", "") or "").strip()
    if company not in company_ids:
        return _text({"status": "error", "result": f"Pass company as one of: {', '.join(company_ids)}."}, is_error=True)
    ctx = AssistantContext(db=db, client_id=company, user=user)

    if name == "today":
        parts = {}
        for tool_name in ("inbox_summary", "today_tasks", "controls_status"):
            res = run_tool(ctx, tool_name, {})
            parts[tool_name] = {"result": res.text, "items": res.items[:10], "data": res.data}
        return _text({"company": company, **parts})

    if name in ("confirm_action", "cancel_action"):
        token = str(args.get("confirm_token") or "")
        try:
            if name == "cancel_action":
                action = pending_store.cancel(token, client_id=company, user=user, db=db)
                return _text({"status": "ok", "result": f"Cancelled: {action.summary}. Nothing was changed."})
            action = pending_store.consume(token, client_id=company, user=user, db=db)
        except PendingActionError as exc:
            return _text({"status": "error", "result": str(exc)}, is_error=True)
        return _result(execute_confirmed(ctx, action.tool, action.args))

    tool = get_tool(name)
    if tool is None:
        return _text({"status": "error", "result": f"Unknown or switched-off tool '{name}'."}, is_error=True)
    if tool.pillar != "shared" and not is_pillar_active_for_client(db, company, tool.pillar):
        return _text({"status": "skipped", "result": f"The {tool.pillar} pillar is off for {company}. Turn it on in Settings > Clients first."}, is_error=True)

    if tool.side_effect:
        try:
            prev = tool.preview(ctx, dict(args)) if tool.preview else None
        except ToolInputError as exc:
            return _text({"status": "skipped", "result": str(exc)}, is_error=True)
        if prev is None:
            return _text({"status": "error", "result": f"'{name}' cannot be confirmed."}, is_error=True)
        action = pending_store.create(tool=name, args=args, client_id=company, user=user, summary=prev.summary, effect=prev.effect, warnings=prev.warnings, db=db)
        return _text({
            "status": "waiting_for_confirmation",
            "result": "Nothing has been done yet. Show the person the summary and effect and ask them to confirm.",
            "summary": prev.summary,
            "effect": prev.effect,
            "warnings": prev.warnings,
            "confirm_token": action.token,
            "expires_at": action.expires_at.isoformat(),
        })
    return _result(run_tool(ctx, name, args))


def _handle(db: Session, user: str, msg: dict[str, Any]) -> dict[str, Any] | None:
    method = str(msg.get("method") or "")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    if msg_id is None:  # notification (e.g. notifications/initialized): no response
        return None

    def ok(result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    if method == "initialize":
        asked = str(params.get("protocolVersion") or "")
        return ok({
            "protocolVersion": asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        company_ids = [c["id"] for c in _companies(db)]
        tools = _meta_tools(company_ids) + [_tool_entry(t, company_ids) for t in visible_tools()]
        return ok({"tools": tools})
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = dict(params.get("arguments") or {})
        try:
            return ok(_call_tool(db, user, name, args))
        except Exception as exc:  # noqa: BLE001 - tool errors are results, not protocol errors
            db.rollback()
            return ok(_text({"status": "error", "result": f"{name} failed: {str(exc)[:200]}"}, is_error=True))
    return err(-32601, f"Method not found: {method}")


@router.post("/mcp")
async def mcp_post(request: Request, db: Session = Depends(get_db)) -> Response:
    user = _user_for(request)
    if user is None:
        return JSONResponse({"error": "unauthorized", "detail": "Send Authorization: Bearer <your GTM Suite MCP token>."}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
    try:
        body = await request.json()
    except (ValueError, json.JSONDecodeError):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    if isinstance(body, list):
        replies = [r for r in (_handle(db, user, m) for m in body if isinstance(m, dict)) if r is not None]
        return JSONResponse(replies) if replies else Response(status_code=202)
    if not isinstance(body, dict):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}, status_code=400)
    reply = _handle(db, user, body)
    return JSONResponse(reply) if reply is not None else Response(status_code=202)


@router.get("/mcp")
def mcp_get() -> Response:
    # No server-initiated stream: this server only answers requests (allowed by the spec).
    return Response(status_code=405, headers={"Allow": "POST"})


@router.delete("/mcp")
def mcp_delete() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})
