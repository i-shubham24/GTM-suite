"""Unified HelperRunner executing folder-based AI helpers across Practice and Real SDK modes."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.ai.practice import generate_practice_output, load_examples
from core.config import BASE_DIR, get_settings
from core.connectors.registry import _resolve_secret, check_connection_health
from core.db.models import AICallRecord, ConnectionRecord, EntityRecord
from core.llm.claude_client import ClaudeClient
from core.llm.gemini_client import GeminiClient
from core.models.scope import require_client_id, scoped_select

HELPERS_DIR = BASE_DIR / "helpers"


def _load_schema(helper_dir: Path) -> type[BaseModel] | None:
    schema_path = helper_dir / "schema.py"
    if not schema_path.exists():
        return None
    mod_name = f"helpers.{helper_dir.name}.schema"
    spec = importlib.util.spec_from_file_location(mod_name, schema_path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    cls = getattr(mod, "OutputSchema", None)
    if cls is not None:
        cls.model_rebuild(_types_namespace=vars(mod))
    return cls


def _load_routing_tiers() -> dict[str, Any]:
    path = BASE_DIR / "config" / "routing.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")).get("tiers", {})


def _tier_for_helper(helper_name: str, tiers: dict[str, Any]) -> str:
    for tier_name in ("fast_cheap", "writer", "thinker"):
        if helper_name in tiers.get(tier_name, {}).get("use_cases", []):
            return tier_name
    return "fast_cheap"


def _record_langfuse_optional(
    *,
    client_id: str,
    helper_name: str,
    model: str,
    ai_mode: str,
    cost_usd: float,
    latency_ms: int,
    schema_valid: bool,
) -> None:
    """Optionally emit a Langfuse trace when LANGFUSE_PUBLIC_KEY & LANGFUSE_SECRET_KEY exist."""
    import os

    pub = os.environ.get("LANGFUSE_PUBLIC_KEY", "").strip()
    sec = os.environ.get("LANGFUSE_SECRET_KEY", "").strip()
    if not (pub and sec):
        return
    try:
        from langfuse import Langfuse  # type: ignore[import-not-found]

        lf = Langfuse(public_key=pub, secret_key=sec)
        lf.trace(
            name=f"gtm.{helper_name}",
            user_id=client_id,
            metadata={"ai_mode": ai_mode, "model": model, "cost_usd": cost_usd, "latency_ms": latency_ms, "schema_valid": schema_valid},
        )
    except Exception:  # noqa: BLE001
        return


class HelperRunner:
    """Executes any folder-based helper under helpers/<name>/ with schema validation, budget guard & AI_Call logging."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)

    def _budget_status(self) -> tuple[bool, float, float]:
        ent = self.db.get(EntityRecord, self.client_id)
        cap = float(ent.monthly_ai_budget_usd if ent else 65.0)
        spent = float(
            self.db.scalar(
                select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(
                    AICallRecord.client_id == self.client_id
                )
            )
            or 0.0
        )
        return (cap <= 0 or spent < cap), spent, cap

    def _resolve_provider_key(self, service: str, env_var: str) -> str:
        conn = self.db.scalars(
            scoped_select(ConnectionRecord, self.client_id, ConnectionRecord.service == service)
        ).first()
        return _resolve_secret(env_var, conn.config_json if conn else {})

    def run(
        self,
        helper_name: str,
        payload: dict[str, Any],
        *,
        run_id: int | None = None,
        prefer_real: bool = False,
    ) -> tuple[dict[str, Any], str]:
        """Run helper in Real SDK mode (when Connection=real & key present & within budget) or Practice AI v2."""
        helper_dir = HELPERS_DIR / helper_name
        if not helper_dir.exists():
            raise FileNotFoundError(f"Helper folder missing: {helper_dir}")

        examples = load_examples(helper_dir / "examples.jsonl")
        schema_cls = _load_schema(helper_dir)
        prompt_text = (helper_dir / "prompt.md").read_text(encoding="utf-8")

        tiers = _load_routing_tiers()
        tier_name = _tier_for_helper(helper_name, tiers)
        tier_cfg = tiers.get(tier_name, {})
        provider = str(tier_cfg.get("provider", "gemini"))
        model_id = str(tier_cfg.get("model", "gemini-2.5-flash"))

        settings = get_settings()
        within_budget, _, _ = self._budget_status()
        started = time.perf_counter()

        use_real = False
        if prefer_real and within_budget and settings.llm_mode != "mock":
            target_service = "claude" if provider == "claude" else "gemini"
            health = check_connection_health(self.db, client_id=self.client_id, service=target_service)
            use_real = bool(health.healthy and health.mode == "real")

        ai_mode = "practice"
        used_model = "practice-rules-v2"
        in_tok = 0
        out_tok = 0
        cost_usd = 0.0
        err_msg = ""
        output_dict: dict[str, Any] | None = None

        if use_real and schema_cls is not None:
            user_prompt = (
                f"CLIENT_ID: {self.client_id}\n"
                f"INPUT_JSON:\n{json.dumps(payload, ensure_ascii=False)}"
            )
            try:
                if provider == "claude":
                    api_key = self._resolve_provider_key("claude", "ANTHROPIC_API_KEY")
                    client = ClaudeClient(api_key)
                    res = client.generate_structured(
                        model=settings.claude_craft_model or model_id,
                        system_prompt=prompt_text,
                        user_prompt=user_prompt,
                        schema=schema_cls,
                        temperature=float(tier_cfg.get("temperature", 0.3)),
                        max_output_tokens=int(tier_cfg.get("max_output_tokens", 1600)),
                    )
                else:
                    api_key = self._resolve_provider_key("gemini", "GEMINI_API_KEY")
                    g_client = GeminiClient(api_key)
                    res = g_client.generate_structured(
                        model=settings.gemini_triage_model or model_id,
                        system_prompt=prompt_text,
                        user_prompt=user_prompt,
                        schema=schema_cls,
                        temperature=float(tier_cfg.get("temperature", 0.1)),
                        max_output_tokens=int(tier_cfg.get("max_output_tokens", 1024)),
                        fallback_model=tier_cfg.get("fallback_model"),
                        fallback_models=tier_cfg.get("fallback_models"),
                    )
                output_dict = res.parsed.model_dump()
                ai_mode = "real"
                used_model = res.meta.model
                in_tok = res.meta.input_tokens
                out_tok = res.meta.output_tokens
                in_rate = float(tier_cfg.get("input_cost_per_1m_usd", 0.15))
                out_rate = float(tier_cfg.get("output_cost_per_1m_usd", 0.60))
                cost_usd = round((in_tok / 1_000_000) * in_rate + (out_tok / 1_000_000) * out_rate, 6)
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)

        if output_dict is None:
            output_dict = generate_practice_output(helper_name, payload, examples)
            ai_mode = "practice"
            used_model = "practice-rules-v2"
            in_tok = max(40, len(str(payload)) // 4)
            out_tok = max(30, len(str(output_dict)) // 4)

        schema_valid = True
        if schema_cls is not None:
            validated = schema_cls.model_validate(output_dict)
            output_dict = validated.model_dump()

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        self.db.add(
            AICallRecord(
                client_id=self.client_id,
                run_id=run_id,
                helper_name=helper_name,
                model=used_model,
                ai_mode=ai_mode,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                schema_valid=schema_valid,
                error=err_msg,
            )
        )
        self.db.flush()
        _record_langfuse_optional(
            client_id=self.client_id,
            helper_name=helper_name,
            model=used_model,
            ai_mode=ai_mode,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            schema_valid=schema_valid,
        )
        return output_dict, ai_mode
