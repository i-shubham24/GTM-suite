"""Anthropic Claude SDK adapter for brand-voice, high-nuance copy and replies."""

from __future__ import annotations

import inspect
import time
from typing import Any, TypeVar

from pydantic import BaseModel

from core.llm.types import LLMCallMetadata, LLMExecutionResult, extract_json_object

T = TypeVar("T", bound=BaseModel)


class ClaudeClient:
    """Wrapper around `anthropic` using forced tool schema for reliable structured JSON."""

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
        tool_name = f"emit_{schema.__name__.lower()}"
        tool_schema = schema.model_json_schema()

        schema_note = (
            f"\n\nYou MUST return valid JSON matching the {tool_name} schema "
            f"(either by calling the {tool_name} tool or returning raw JSON)."
        )
        effective_system = system_prompt + schema_note
        system_payload: str | list[dict] = (
            [{"type": "text", "text": effective_system, "cache_control": {"type": "ephemeral"}}]
            if len(effective_system) >= 512
            else effective_system
        )

        supports_temp = "temperature" in inspect.signature(self._client.messages.create).parameters
        last_exc: Exception | None = None
        for attempt in range(2):
            started = time.perf_counter()
            try:
                kwargs: dict[str, Any] = {
                    "model": model,
                    "max_tokens": max_output_tokens,
                    "system": system_payload,
                    "messages": [{"role": "user", "content": user_prompt}],
                    "tools": [
                        {
                            "name": tool_name,
                            "description": f"Return the structured {schema.__name__} payload.",
                            "input_schema": tool_schema,
                        }
                    ],
                }
                if supports_temp:
                    kwargs["temperature"] = temperature
                message = self._client.messages.create(**kwargs)
                latency_ms = int((time.perf_counter() - started) * 1000)

                payload_dict: dict | None = None
                text_chunks: list[str] = []
                for block in message.content:
                    block_type = getattr(block, "type", "")
                    if block_type == "tool_use" and getattr(block, "name", "") == tool_name:
                        raw_input = getattr(block, "input", {})
                        if isinstance(raw_input, dict):
                            payload_dict = raw_input
                            break
                    elif block_type == "text":
                        text_chunks.append(getattr(block, "text", ""))

                if payload_dict is None:
                    payload_dict = extract_json_object("\n".join(text_chunks))

                parsed_obj = schema.model_validate(payload_dict)
                usage = getattr(message, "usage", None)
                in_tokens = int(getattr(usage, "input_tokens", 0) or 0)
                out_tokens = int(getattr(usage, "output_tokens", 0) or 0)
                return LLMExecutionResult(
                    parsed=parsed_obj,
                    meta=LLMCallMetadata(
                        provider="claude",
                        model=model,
                        input_tokens=in_tokens,
                        output_tokens=out_tokens,
                        latency_ms=latency_ms,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.75)

        raise RuntimeError(f"Claude generation failed after retries: {last_exc}") from last_exc
