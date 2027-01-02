"""Anthropic Claude SDK adapter for brand-voice, high-nuance copy and replies."""

from __future__ import annotations

import inspect
import re
import time
from typing import Any, TypeVar

from pydantic import BaseModel

from core.llm.types import LLMCallMetadata, LLMExecutionResult, extract_json_object

T = TypeVar("T", bound=BaseModel)


def _inline_schema(schema_dict: dict[str, Any]) -> dict[str, Any]:
    """Resolve JSON Schema $defs/$ref inline and drop metadata keys for strict tool schemas."""
    defs = dict(schema_dict.get("$defs") or {})

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref_name = str(node["$ref"]).split("/")[-1]
                resolved = defs.get(ref_name, {})
                merged = {**resolved, **{k: v for k, v in node.items() if k != "$ref"}}
                return _walk(merged)
            return {k: _walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [_walk(v) for v in node]
        return node

    out = _walk(schema_dict)
    return out if isinstance(out, dict) else schema_dict


class ClaudeClient:
    """Wrapper around `anthropic` that returns schema-checked structured JSON."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for live Claude calls.")
        from anthropic import Anthropic

        self._client = Anthropic(api_key=api_key)

    def generate_structured(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.5,
        max_output_tokens: int = 1500,
    ) -> LLMExecutionResult[T]:
        """Ask Claude for JSON that matches `schema`.

        Current models (Sonnet 5.6, Opus 5.6, Haiku 5.5) reject a forced
        tool_choice, so we use structured outputs (`messages.parse` with the
        pydantic model). If the API refuses the schema itself, we fall back to
        offering a tool with tool_choice "auto" plus a prompt instruction, and
        read JSON from text as a last resort.
        """
        system_payload: str | list[dict] = (
            [{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}]
            if len(system_prompt) >= 512
            else system_prompt
        )
        # Thinking is always on for current models and its tokens count against
        # max_tokens, so leave headroom beyond the answer itself.
        max_tokens = min(max(max_output_tokens * 4, 8000), 16000)
        supports_temp = "temperature" in inspect.signature(self._client.messages.create).parameters

        last_exc: Exception | None = None
        use_tool_fallback = False
        for attempt in range(2):
            started = time.perf_counter()
            try:
                kwargs: dict[str, Any] = {
                    "model": model,
                    "max_tokens": max_tokens,
                    "system": system_payload,
                    "messages": [{"role": "user", "content": user_prompt}],
                }
                if supports_temp and _accepts_temperature(model):
                    kwargs["temperature"] = temperature
                if use_tool_fallback:
                    message, parsed_obj = self._call_with_auto_tool(kwargs, schema)
                else:
                    try:
                        message = self._client.messages.parse(output_format=schema, **kwargs)
                    except Exception as exc:  # noqa: BLE001
                        if _is_schema_rejection(exc):
                            use_tool_fallback = True
                            message, parsed_obj = self._call_with_auto_tool(kwargs, schema)
                        else:
                            raise
                    else:
                        _check_stop(message, max_tokens)
                        parsed_obj = getattr(message, "parsed_output", None)
                        if parsed_obj is None:
                            parsed_obj = schema.model_validate(extract_json_object(_text_of(message)))
                latency_ms = int((time.perf_counter() - started) * 1000)
                usage = getattr(message, "usage", None)
                return LLMExecutionResult(
                    parsed=parsed_obj,
                    meta=LLMCallMetadata(
                        provider="claude",
                        model=model,
                        input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
                        output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
                        latency_ms=latency_ms,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.75)

        raise RuntimeError(f"Claude generation failed after retries: {last_exc}") from last_exc

    def _call_with_auto_tool(self, kwargs: dict[str, Any], schema: type[T]) -> tuple[Any, T]:
        tool_name = f"emit_{schema.__name__.lower()}"
        note = f"\n\nReturn your answer by calling the {tool_name} tool once, with every field filled in."
        system = kwargs["system"]
        if isinstance(system, str):
            system = system + note
        else:
            system = [*system, {"type": "text", "text": note.strip()}]
        message = self._client.messages.create(
            **{**kwargs, "system": system},
            tools=[
                {
                    "name": tool_name,
                    "description": f"Return the structured {schema.__name__} payload.",
                    "input_schema": _inline_schema(schema.model_json_schema()),
                }
            ],
            tool_choice={"type": "auto"},
        )
        _check_stop(message, kwargs["max_tokens"])
        for block in message.content:
            if getattr(block, "type", "") == "tool_use" and getattr(block, "name", "") == tool_name:
                raw = getattr(block, "input", None)
                if isinstance(raw, dict):
                    return message, schema.model_validate(raw)
        return message, schema.model_validate(extract_json_object(_text_of(message)))


def _accepts_temperature(model: str) -> bool:
    """Claude 5.x models and Opus 4.7/4.8 reject non-default sampling values."""
    return not re.search(r"claude-(?:opus|sonnet|haiku|fable|mythos)-(?:5|4-[78])", model)


def _is_schema_rejection(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    return status == 400 and ("schema" in text or "output_format" in text or "output_config" in text)


def _check_stop(message: Any, max_tokens: int) -> None:
    reason = getattr(message, "stop_reason", "")
    if reason == "max_tokens":
        raise RuntimeError(f"answer was cut off at {max_tokens} tokens; raise max_output_tokens for this helper")
    if reason in ("refusal", "schema_enforcement_failed"):
        raise RuntimeError(f"Claude stopped with {reason}")


def _text_of(message: Any) -> str:
    return "\n".join(getattr(b, "text", "") for b in message.content if getattr(b, "type", "") == "text")
