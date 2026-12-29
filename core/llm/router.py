"""Collaborative Gemini + Claude LLM Router with cost telemetry and persistence."""

from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.config import get_settings, load_routing_config
from core.db.models import LLMRun
from core.llm.claude_client import ClaudeClient
from core.llm.gemini_client import GeminiClient
from core.llm.mock_client import MockLLMClient
from core.llm.types import LLMExecutionResult

T = TypeVar("T", bound=BaseModel)


class LLMRouter:
    """Routes high-volume tasks to Gemini Flash and high-nuance tasks to Claude Sonnet."""

    def __init__(self, db: Session | None = None, force_mode: str | None = None) -> None:
        self.db = db
        self.settings = get_settings()
        self.routing = load_routing_config()
        self.mode = (force_mode or self.settings.llm_mode or "auto").lower()
        self._mock = MockLLMClient()
        self._gemini: GeminiClient | None = None
        self._claude: ClaudeClient | None = None

    def _get_gemini(self) -> GeminiClient:
        if self._gemini is None:
            self._gemini = GeminiClient(self.settings.gemini_api_key)
        return self._gemini

    def _get_claude(self) -> ClaudeClient:
        if self._claude is None:
            self._claude = ClaudeClient(self.settings.anthropic_api_key)
        return self._claude

    def _resolve_tier_config(self, tier: str) -> dict:
        tiers = self.routing.get("tiers", {})
        if tier not in tiers:
            raise KeyError(f"Unknown LLM routing tier '{tier}'.")
        cfg = dict(tiers[tier])
        if tier == "triage_fast" and self.settings.gemini_triage_model:
            cfg["model"] = self.settings.gemini_triage_model
        if tier == "craft_nuance" and self.settings.claude_craft_model:
            cfg["model"] = self.settings.claude_craft_model
        return cfg

    def provider_status(self) -> dict[str, dict[str, str | bool]]:
        triage = self._resolve_tier_config("triage_fast")
        craft = self._resolve_tier_config("craft_nuance")
        fallback_active = (
            self.mode == "mock"
            or (self.mode == "auto" and (not self.settings.gemini_api_key or not self.settings.anthropic_api_key))
        )
        return {
            "mode": {"effective": self.mode, "mock_fallback_active": fallback_active},
            "gemini": {
                "configured": bool(self.settings.gemini_api_key),
                "model": triage.get("model", ""),
            },
            "claude": {
                "configured": bool(self.settings.anthropic_api_key),
                "model": craft.get("model", ""),
            },
        }

    def run(
        self,
        *,
        tier: str,
        task_name: str,
        pillar: str,
        entity_id: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
    ) -> LLMExecutionResult[T]:
        """Execute an LLM call on the configured tier and record token/cost telemetry."""
        tier_cfg = self._resolve_tier_config(tier)
        target_provider = tier_cfg.get("provider", "mock")
        model = str(tier_cfg.get("model", ""))
        temperature = float(tier_cfg.get("temperature", 0.2))
        max_tokens = int(tier_cfg.get("max_output_tokens", 1024))

        use_mock = self.mode == "mock"
        effective_provider = target_provider
        effective_model = model
        if not use_mock and self.mode == "auto":
            if target_provider == "gemini" and not self.settings.gemini_api_key:
                use_mock = True
            elif target_provider == "claude" and not self.settings.anthropic_api_key:
                fallback_gemini = str(tier_cfg.get("fallback_model") or "")
                if self.settings.gemini_api_key and fallback_gemini.startswith("gemini"):
                    effective_provider = "gemini"
                    effective_model = fallback_gemini
                else:
                    use_mock = True

        try:
            if use_mock:
                mock_cfg = self._resolve_tier_config("mock")
                result = self._mock.generate_structured(
                    model=str(mock_cfg.get("model", "deterministic-gtm-mock-v1")),
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                )
            elif effective_provider == "gemini":
                result = self._get_gemini().generate_structured(
                    model=effective_model,
                    fallback_model=tier_cfg.get("fallback_model"),
                    fallback_models=tier_cfg.get("fallback_models"),
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                )
            elif effective_provider == "claude":
                result = self._get_claude().generate_structured(
                    model=effective_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                )
            else:
                raise ValueError(f"Unsupported provider '{effective_provider}' for tier '{tier}'.")
        except Exception as exc:
            self._log_run(
                pillar=pillar,
                entity_id=entity_id,
                tier=tier,
                task_name=task_name,
                provider="mock" if use_mock else effective_provider,
                model=effective_model,
                input_tokens=0,
                output_tokens=0,
                cost_usd=0.0,
                latency_ms=0,
                status="error",
                error_message=str(exc),
            )
            if self.mode == "auto" and not use_mock:
                mock_cfg = self._resolve_tier_config("mock")
                result = self._mock.generate_structured(
                    model=str(mock_cfg.get("model", "deterministic-gtm-mock-v1")),
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                )
            else:
                raise

        in_rate = float(tier_cfg.get("input_cost_per_1m_usd", 0.0))
        out_rate = float(tier_cfg.get("output_cost_per_1m_usd", 0.0))
        cost_usd = 0.0
        if result.meta.provider != "mock":
            cost_usd = round(
                (result.meta.input_tokens / 1_000_000) * in_rate
                + (result.meta.output_tokens / 1_000_000) * out_rate,
                6,
            )

        self._log_run(
            pillar=pillar,
            entity_id=entity_id,
            tier=tier,
            task_name=task_name,
            provider=result.meta.provider,
            model=result.meta.model,
            input_tokens=result.meta.input_tokens,
            output_tokens=result.meta.output_tokens,
            cost_usd=cost_usd,
            latency_ms=result.meta.latency_ms,
            status="ok",
            error_message="",
        )
        return result

    def _log_run(
        self,
        *,
        pillar: str,
        entity_id: str,
        tier: str,
        task_name: str,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        latency_ms: int,
        status: str,
        error_message: str,
    ) -> None:
        if self.db is None:
            return
        self.db.add(
            LLMRun(
                pillar=pillar,
                entity_id=entity_id,
                task_tier=tier,
                task_name=task_name,
                provider=provider,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_usd=cost_usd,
                latency_ms=latency_ms,
                status=status,
                error_message=error_message,
            )
        )
        self.db.commit()
