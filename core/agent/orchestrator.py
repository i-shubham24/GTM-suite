"""Assistant orchestrator (Sprint 11).

Two modes:
- real: Claude tool-use loop over the assistant tools, used only when the Claude connector
  for this client is real and healthy (model = thinker tier in config/routing.yaml).
- practice: plain keyword rules map the request to one tool, and the reply says so.

Safety: tools that send, approve, reject, pause or flip the kill switch never run in a chat
turn. The turn returns a pending action (summary + exact effect + single-use token); only a
second call with that token, from the same user on the same client within 10 minutes, runs it
through the same service functions the dashboard buttons use.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.assistant.confirm import DbPendingActionStore, PendingActionError, PendingActionStore, pending_store
from core.assistant.practice import HELP_TEXT, match_intent
from core.assistant.tools import (
    AssistantContext,
    ToolInputError,
    ToolResult,
    execute_confirmed,
    get_tool,
    run_tool,
    tool_specs,
)
from core.config import get_settings
from core.models.scope import require_client_id

MAX_ROUNDS = 8  # room for chained work: find, then draft, then list


def _clean_text(text: str) -> str:
    """No em dashes or double dashes."""
    cleaned = str(text or "").replace("\u2014", ", ").replace("\u2013", " - ")
    cleaned = re.sub(r"\s*--+\s*", ", ", cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


class AgentStepExecution(BaseModel):
    tool: str
    status: Literal["ok", "skipped", "error", "pending"]
    summary: str
    title: str = ""
    items: list[dict[str, Any]] = Field(default_factory=list)
    chips: list[str] = Field(default_factory=list)


class NavigationHint(BaseModel):
    domain: str
    subOption: str


class PendingActionOut(BaseModel):
    token: str
    tool: str
    summary: str
    effect: str
    client_id: str
    expires_at: str
    warnings: list[str] = Field(default_factory=list)


class AgentCommandResult(BaseModel):
    reply: str
    mode: Literal["real", "practice"]
    steps_executed: list[AgentStepExecution] = Field(default_factory=list)
    pending_action: PendingActionOut | None = None
    navigation_hint: NavigationHint | None = None


class SwarmEvent(BaseModel):
    """Deprecated: the swarm visuals were removed in Sprint 11. Kept only so old imports do not break."""

    id: str = ""


_FALLBACK_PROMPT = (
    "You are the assistant inside our internal GTM tool for a 5-person team. "
    "Use the tools to answer. Quote only numbers the tools return; never invent counts, names or results. "
    "Tools that approve, reject, pause, resume or stop sending do NOT run when you call them: they create a "
    "request the person must confirm with a button. Never claim such an action is done. "
    "Write short, plain sentences. Never use em dashes or double dashes."
)


def _system_prompt(client_id: str) -> str:
    try:
        from core.config import BASE_DIR

        body = (BASE_DIR / "helpers" / "assistant" / "prompt.md").read_text(encoding="utf-8").strip()
    except Exception:  # noqa: BLE001
        body = ""
    return f"{body or _FALLBACK_PROMPT}\n\nACTIVE CLIENT: {client_id} (every tool is already scoped to it)."


def _step(name: str, res: ToolResult) -> AgentStepExecution:
    status = res.status if res.status in ("ok", "skipped", "error") else "ok"
    return AgentStepExecution(tool=name, status=status, summary=res.text, title=res.title, items=res.items[:8], chips=res.chips)


def _nav(res: ToolResult | None) -> NavigationHint | None:
    if res is None or not res.nav:
        return None
    return NavigationHint(domain=res.nav.get("domain", "command"), subOption=res.nav.get("subOption", "overview"))


MAX_HISTORY_TURNS = 10
MAX_HISTORY_CHARS = 1500


def history_messages(history: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Turn the drawer's earlier turns into Claude messages: last 10 turns, starts with the user, roles alternate."""
    out: list[dict[str, Any]] = []
    for turn in (history or [])[-MAX_HISTORY_TURNS:]:
        role = str(turn.get("role", ""))
        text = _clean_text(str(turn.get("text", "")))[:MAX_HISTORY_CHARS].strip()
        if role not in ("user", "assistant") or not text:
            continue
        if not out and role != "user":
            continue  # Claude needs the first message to come from the user
        if out and out[-1]["role"] == role:
            out[-1]["content"] = f"{out[-1]['content']}\n\n{text}"
        else:
            out.append({"role": role, "content": text})
    return out


class ClaudeAgentOrchestrator:
    """Runs one assistant turn for one client and one user."""

    def __init__(self, db: Session, force_mode: str | None = None, store: PendingActionStore | DbPendingActionStore | None = None) -> None:
        self.db = db
        self.settings = get_settings()
        self.force_mode = (force_mode or "").strip().lower() or None
        self.store = store or pending_store

    # ------------------------------------------------------------ mode

    def claude_ready(self, client_id: str) -> bool:
        """Real only when the Claude connector for this client is real and passed its live check."""
        if self.force_mode in ("mock", "practice"):
            return False
        if str(self.settings.llm_mode).lower() == "mock":
            return False
        try:
            from core.connectors.registry import check_connection_health

            health = check_connection_health(self.db, client_id=client_id, service="claude")
            return bool(health.healthy and health.mode == "real")
        except Exception:  # noqa: BLE001
            return False

    def resolve_mode(self, client_id: str) -> Literal["real", "practice"]:
        return "real" if self.claude_ready(client_id) else "practice"

    @staticmethod
    def thinker_model() -> tuple[str, dict[str, Any]]:
        from core.ai.runner import _load_routing_tiers, _resolve_model_for_tier

        tiers = _load_routing_tiers()
        cfg = tiers.get("thinker", {})
        return _resolve_model_for_tier("thinker", cfg), cfg

    def _api_key(self, client_id: str) -> str:
        try:
            from core.ai.runner import HelperRunner

            key = HelperRunner(self.db, client_id)._resolve_provider_key("claude", "ANTHROPIC_API_KEY")
        except Exception:  # noqa: BLE001
            key = ""
        return key or self.settings.anthropic_api_key

    def _record_ai_call(self, client_id: str, *, model: str, cfg: dict[str, Any], in_tok: int, out_tok: int, latency_ms: int, error: str = "") -> None:
        from core.db.models import AICallRecord

        cost = round((in_tok / 1_000_000) * float(cfg.get("input_cost_per_1m_usd", 15.0)) + (out_tok / 1_000_000) * float(cfg.get("output_cost_per_1m_usd", 75.0)), 6)
        self.db.add(AICallRecord(
            client_id=client_id, run_id=None, helper_name="assistant", model=model, ai_mode="real",
            input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost, latency_ms=latency_ms, schema_valid=True, error=error[:500],
        ))
        self.db.commit()

    # ------------------------------------------------------------ turns

    def run_command(
        self,
        message: str,
        entity_id: str = "humble_solutions",
        current_domain: str = "command",
        current_sub_option: str = "overview",
        voice_input: bool = False,
        user: str = "operator",
        history: list[dict[str, Any]] | None = None,
    ) -> AgentCommandResult:
        cid = require_client_id(entity_id)
        ctx = AssistantContext(db=self.db, client_id=cid, user=user or "operator")
        text = _clean_text(message)
        if self.resolve_mode(cid) == "real":
            try:
                return self._run_claude(ctx, text, current_domain=current_domain, current_sub_option=current_sub_option, voice_input=voice_input, history=history)
            except Exception as exc:  # noqa: BLE001 - never fail silently: say what happened, then use practice rules
                self.db.rollback()
                model, cfg = self.thinker_model()
                try:
                    self._record_ai_call(cid, model=model, cfg=cfg, in_tok=0, out_tok=0, latency_ms=0, error=str(exc) or type(exc).__name__)
                except Exception:  # noqa: BLE001
                    self.db.rollback()
                res = self._run_practice(ctx, text)
                res.reply = _clean_text(f"Claude call failed ({(str(exc) or type(exc).__name__).splitlines()[0][:90]}), so I used practice rules. {res.reply}")
                return res
        return self._run_practice(ctx, text)

    def _make_pending(self, ctx: AssistantContext, name: str, args: dict[str, Any]) -> tuple[PendingActionOut | None, str]:
        """Build a pending action. Returns (pending, message). pending is None when the request is not valid."""
        tool = get_tool(name)
        if tool is None or tool.preview is None:
            return None, f"'{name}' is not a confirmable action."
        try:
            prev = tool.preview(ctx, dict(args))
        except ToolInputError as exc:
            return None, _clean_text(str(exc))
        action = self.store.create(tool=name, args=args, client_id=ctx.client_id, user=ctx.user, summary=_clean_text(prev.summary), effect=_clean_text(prev.effect), warnings=[_clean_text(w) for w in prev.warnings], db=self.db)
        return PendingActionOut(**action.public()), _clean_text(f"Please confirm: {prev.summary}. {prev.effect}" + (" " + " ".join(prev.warnings) if prev.warnings else ""))

    def _run_practice(self, ctx: AssistantContext, text: str) -> AgentCommandResult:
        names: list[str] = []
        try:
            from core.team.service import list_teammates

            names = [u.name for u in list_teammates(self.db, ctx.client_id) if u.name]
        except Exception:  # noqa: BLE001
            names = []
        intent = match_intent(text, names)
        prefix = "Practice mode (Claude is not connected). "
        if intent is None:
            return AgentCommandResult(reply=_clean_text(prefix + "I did not match that to an action. " + HELP_TEXT), mode="practice")
        tool = get_tool(intent.tool)
        if tool is not None and tool.side_effect:
            pending, msg = self._make_pending(ctx, intent.tool, intent.args)
            step = AgentStepExecution(tool=intent.tool, status="pending" if pending else "skipped", summary=msg, title=tool.name.replace("_", " "))
            return AgentCommandResult(reply=_clean_text(prefix + msg), mode="practice", steps_executed=[step], pending_action=pending)
        res = run_tool(ctx, intent.tool, intent.args)
        return AgentCommandResult(reply=_clean_text(prefix + res.text), mode="practice", steps_executed=[_step(intent.tool, res)], navigation_hint=_nav(res))

    def _run_claude(self, ctx: AssistantContext, text: str, *, current_domain: str, current_sub_option: str, voice_input: bool, history: list[dict[str, Any]] | None = None) -> AgentCommandResult:
        from core.llm.claude_client import ClaudeClient

        model, cfg = self.thinker_model()
        client = ClaudeClient(self._api_key(ctx.client_id))._client
        system = _system_prompt(ctx.client_id)
        messages = history_messages(history)
        current = f"[view: {current_domain}/{current_sub_option}; input: {'voice' if voice_input else 'text'}]\n{text}"
        if messages and messages[-1]["role"] == "user":
            messages[-1]["content"] = f"{messages[-1]['content']}\n\n{current}"
        else:
            messages.append({"role": "user", "content": current})
        steps: list[AgentStepExecution] = []
        pending: PendingActionOut | None = None
        last_res: ToolResult | None = None
        final_text: list[str] = []

        for _round in range(MAX_ROUNDS):
            started = time.perf_counter()
            response = client.messages.create(
                model=model,
                max_tokens=int(cfg.get("max_output_tokens", 2400)),
                system=system,
                messages=messages,
                tools=tool_specs(),
            )
            usage = getattr(response, "usage", None)
            self._record_ai_call(
                ctx.client_id, model=model, cfg=cfg,
                in_tok=int(getattr(usage, "input_tokens", 0) or 0), out_tok=int(getattr(usage, "output_tokens", 0) or 0),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            assistant_blocks: list[dict[str, Any]] = []
            tool_results: list[dict[str, Any]] = []
            round_text: list[str] = []
            for block in getattr(response, "content", []) or []:
                b_type = getattr(block, "type", "")
                if b_type == "text":
                    t = str(getattr(block, "text", "") or "")
                    if t:
                        round_text.append(t)
                        assistant_blocks.append({"type": "text", "text": t})
                elif b_type == "tool_use":
                    t_id = str(getattr(block, "id", ""))
                    t_name = str(getattr(block, "name", ""))
                    t_input = dict(getattr(block, "input", {}) or {})
                    assistant_blocks.append({"type": "tool_use", "id": t_id, "name": t_name, "input": t_input})
                    payload = self._claude_tool_call(ctx, t_name, t_input, steps, pending_already=pending is not None)
                    if isinstance(payload.get("_pending"), PendingActionOut):
                        pending = payload.pop("_pending")
                    if isinstance(payload.get("_result"), ToolResult):
                        last_res = payload.pop("_result")
                    tool_results.append({"type": "tool_result", "tool_use_id": t_id, "content": json.dumps(payload, default=str)})
            final_text = round_text or final_text
            if not tool_results:
                break
            messages.append({"role": "assistant", "content": assistant_blocks})
            messages.append({"role": "user", "content": tool_results})

        reply = _clean_text("\n".join(final_text))
        if not reply:
            reply = _clean_text(" ".join(s.summary for s in steps)) or "Done."
        if pending is not None and "confirm" not in reply.lower():
            reply = _clean_text(f"{reply} This waits for your confirmation: {pending.effect}")
        return AgentCommandResult(reply=reply, mode="real", steps_executed=steps, pending_action=pending, navigation_hint=_nav(last_res))

    def _claude_tool_call(self, ctx: AssistantContext, name: str, args: dict[str, Any], steps: list[AgentStepExecution], *, pending_already: bool) -> dict[str, Any]:
        tool = get_tool(name)
        if tool is None:
            steps.append(AgentStepExecution(tool=name, status="error", summary=f"Unknown tool '{name}'."))
            return {"status": "error", "result": f"Unknown tool '{name}'."}
        if tool.side_effect:
            if pending_already:
                msg = "Only one action can wait for confirmation at a time. Ask again after the person decides on the first one."
                steps.append(AgentStepExecution(tool=name, status="skipped", summary=msg))
                return {"status": "skipped", "result": msg}
            pending, msg = self._make_pending(ctx, name, args)
            if pending is None:
                steps.append(AgentStepExecution(tool=name, status="skipped", summary=msg))
                return {"status": "skipped", "result": msg}
            steps.append(AgentStepExecution(tool=name, status="pending", summary=msg, title=pending.summary))
            return {
                "status": "waiting_for_confirmation",
                "result": "Nothing has been done yet. The person now sees Confirm and Cancel buttons.",
                "summary": pending.summary,
                "effect": pending.effect,
                "warnings": pending.warnings,
                "_pending": pending,
            }
        res = run_tool(ctx, name, args)
        steps.append(_step(name, res))
        return {**res.for_model(), "_result": res}

    # ------------------------------------------------------------ confirmation

    def confirm(self, token: str, entity_id: str, user: str = "operator") -> AgentCommandResult:
        cid = require_client_id(entity_id)
        action = self.store.consume(token, client_id=cid, user=user or "operator", db=self.db)  # raises PendingActionError
        ctx = AssistantContext(db=self.db, client_id=cid, user=user or "operator")
        res = execute_confirmed(ctx, action.tool, action.args)
        return AgentCommandResult(reply=_clean_text(res.text), mode=self.resolve_mode(cid), steps_executed=[_step(action.tool, res)], navigation_hint=_nav(res))

    def cancel(self, token: str, entity_id: str, user: str = "operator") -> AgentCommandResult:
        cid = require_client_id(entity_id)
        action = self.store.cancel(token, client_id=cid, user=user or "operator", db=self.db)
        return AgentCommandResult(
            reply=_clean_text(f"Cancelled: {action.summary}. Nothing was changed."),
            mode=self.resolve_mode(cid),
            steps_executed=[AgentStepExecution(tool=action.tool, status="skipped", summary="Cancelled by the person.")],
        )

    # ------------------------------------------------------------ briefing (replaces the old autopilot)

    def briefing(self, entity_id: str = "humble_solutions", user: str = "operator") -> AgentCommandResult:
        """Read-only start-of-day briefing: Inbox, today's tasks, inbound, safety switches. Runs nothing and sends nothing."""
        cid = require_client_id(entity_id)
        ctx = AssistantContext(db=self.db, client_id=cid, user=user or "operator")
        steps: list[AgentStepExecution] = []
        lines: list[str] = []
        for name in ("inbox_summary", "today_tasks", "inbound_list_leads", "controls_status"):
            if get_tool(name) is None:
                continue  # its section is switched off (VISIBLE_PILLARS)
            res = run_tool(ctx, name, {})
            steps.append(_step(name, res))
            lines.append(res.text)
        return AgentCommandResult(
            reply=_clean_text(" ".join(lines)),
            mode=self.resolve_mode(cid),
            steps_executed=steps,
            navigation_hint=NavigationHint(domain="command", subOption="overview"),
        )

    # Backwards-compatible name used by the old /autopilot route.
    def run_autopilot_sprint(self, entity_id: str = "humble_solutions") -> AgentCommandResult:
        return self.briefing(entity_id)


__all__ = [
    "AgentCommandResult",
    "AgentStepExecution",
    "ClaudeAgentOrchestrator",
    "NavigationHint",
    "PendingActionError",
    "PendingActionOut",
    "SwarmEvent",
]
