"""Google Gemini SDK adapter for high-volume triage, scoring, and extraction."""

from __future__ import annotations

import time
from typing import Any, TypeVar

from pydantic import BaseModel

from core.llm.types import LLMCallMetadata, LLMExecutionResult, extract_json_object

T = TypeVar("T", bound=BaseModel)


def _strip_additional_properties(node: Any) -> Any:
    """Recursively remove keys rejected by Gemini's response_json_schema validator."""
    if isinstance(node, dict):
        return {
            k: _strip_additional_properties(v)
            for k, v in node.items()
            if k != "additionalProperties"
        }
    if isinstance(node, list):
        return [_strip_additional_properties(v) for v in node]
    return node


class GeminiClient:
    """Wrapper around `google-genai` producing validated Pydantic structures."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required for live Gemini calls.")
        from google import genai  # lazy import so mock mode works even without network

        self._client = genai.Client(api_key=api_key, http_options={"timeout": 20000})

    def generate_structured(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.1,
        max_output_tokens: int = 1024,
        fallback_model: str | None = None,
        fallback_models: list[str] | None = None,
    ) -> LLMExecutionResult[T]:
        from google.genai import types

        models_to_try = [model]
        for candidate in ([fallback_model] if fallback_model else []) + list(fallback_models or []):
            if candidate and candidate not in models_to_try:
                models_to_try.append(candidate)

        cleaned_schema = _strip_additional_properties(schema.model_json_schema())
        last_exc: Exception | None = None
        for active_model in models_to_try:
            for attempt in range(2):
                started = time.perf_counter()
                try:
                    response = self._client.models.generate_content(
                        model=active_model,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=temperature,
                            max_output_tokens=max_output_tokens,
                            response_mime_type="application/json",
                            response_json_schema=cleaned_schema,
                        ),
                    )
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    raw_text = response.text or ""
                    parsed_obj = schema.model_validate(extract_json_object(raw_text))
                    usage = getattr(response, "usage_metadata", None)
                    in_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                    out_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
                    return LLMExecutionResult(
                        parsed=parsed_obj,
                        meta=LLMCallMetadata(
                            provider="gemini",
                            model=active_model,
                            input_tokens=in_tokens,
                            output_tokens=out_tokens,
                            latency_ms=latency_ms,
                        ),
                    )
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    msg = str(exc)
                    if attempt == 0 and ("429" in msg or "RESOURCE_EXHAUSTED" in msg or "timeout" in msg.lower()):
                        time.sleep(1.5)
                        continue
                    break

        raise RuntimeError(f"Gemini generation failed after trying {models_to_try}: {last_exc}") from last_exc
