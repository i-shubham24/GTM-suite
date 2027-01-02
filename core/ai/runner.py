"""Unified HelperRunner: full Business Profile context, examples, strict tiers, monthly budget, explicit warnings."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.ai.practice import generate_practice_output, load_examples
from core.config import BASE_DIR, get_settings
from core.connectors.registry import _resolve_secret, check_connection_health
from core.db.models import AICallRecord, ConnectionRecord, EntityRecord, InboxItemRecord
from core.knowledge_base import KnowledgeBase
from core.llm.claude_client import ClaudeClient
from core.llm.gemini_client import GeminiClient
from core.models.scope import require_client_id, scoped_select

HELPERS_DIR = BASE_DIR / "helpers"

# Writer helpers and the pillar whose rejected drafts teach them (see HelperRunner._recent_rejections).
WRITER_PILLARS: dict[str, str] = {
    "reply_writer": "communities",
    "bid_writer": "jobs",
    "email_writer": "outbound",
    "script_writer": "content",
    "post_writer": "content",
    "weekly_planner": "content",
}
GENERIC_REJECT_REASONS: frozenset[str] = frozenset({
    "rejected by operator", "rejected from assistant", "not worth answering", "not relevant", "rejected", "skip", "skipped",
})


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


def _resolve_model_for_tier(tier_name: str, tier_cfg: dict[str, Any]) -> str:
    settings = get_settings()
    base = str(tier_cfg.get("model", "gemini-2.5-flash"))
    if tier_name == "fast_cheap":
        return settings.gemini_triage_model or base
    if tier_name == "writer":
        return settings.claude_craft_model or base
    if tier_name == "thinker":
        # Thinker stays independent from CLAUDE_CRAFT_MODEL
        return os.environ.get("CLAUDE_THINKER_MODEL", "").strip() or base
    return base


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
    """Executes any folder-based helper under helpers/<name>/ with full client Business Profile context."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)

    def _monthly_budget_status(self) -> tuple[bool, bool, float, float]:
        """Return (within_budget, alert_90_pct, spent_this_month, cap)."""
        ent = self.db.get(EntityRecord, self.client_id)
        cap = float(ent.monthly_ai_budget_usd if ent else 65.0)
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = float(
            self.db.scalar(
                select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(
                    AICallRecord.client_id == self.client_id,
                    AICallRecord.created_at >= month_start,
                )
            )
            or 0.0
        )
        if cap <= 0:
            return True, False, spent, cap
        return (spent < cap), (spent >= cap * 0.90), spent, cap

    def _practice_context(self) -> dict[str, Any]:
        """Business Profile facts practice writers may use: calendar link, sender names, usable case studies."""
        try:
            kb = KnowledgeBase()
            p = kb.get_entity(self.client_id)
            return {
                "_calendar_url": kb.safe_calendar_url(self.client_id),
                "_sender_names": [n for n in p.sender_names if n.strip()],
                "_case_studies": [
                    {"id": c.id, "service_line": c.service_line, "title": c.title, "outcome_metric": c.outcome_metric}
                    for c in kb.usable_case_studies(self.client_id)
                ],
            }
        except Exception:  # noqa: BLE001
            return {"_calendar_url": "", "_sender_names": [], "_case_studies": []}

    def _daily_cost_guard(self) -> tuple[bool, str]:
        """Daily AI cost cap per client; raises one alert per day when reached."""
        from core.db.models import AlertRecord
        from core.workflow.accuracy import daily_cost_status, raise_alert

        within, spent, cap = daily_cost_status(self.db, self.client_id)
        if within:
            return True, ""
        msg = f"Daily AI cost cap reached (${spent:.2f} / ${cap:.2f}); real AI calls stopped for today."
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        already = self.db.scalars(
            select(AlertRecord.id).where(
                AlertRecord.client_id == self.client_id,
                AlertRecord.kind == "cost_cap",
                AlertRecord.created_at >= day_start,
            )
        ).first()
        if already is None:
            raise_alert(self.db, client_id=self.client_id, kind="cost_cap", message=msg, severity="critical")
        return False, msg

    def _resolve_provider_key(self, service: str, env_var: str) -> str:
        conn = self.db.scalars(
            scoped_select(ConnectionRecord, self.client_id, ConnectionRecord.service == service)
        ).first()
        return _resolve_secret(env_var, conn.config_json if conn else {})

    def _recent_rejections(self, helper_name: str, limit: int = 5) -> str:
        """Why a person rejected recent drafts of this kind, for this company, so the writer avoids repeating it."""
        pillar = WRITER_PILLARS.get(helper_name)
        if not pillar:
            return ""
        rows = self.db.scalars(
            scoped_select(InboxItemRecord, self.client_id, InboxItemRecord.pillar == pillar, InboxItemRecord.decision == "rejected")
            .order_by(InboxItemRecord.id.desc())
            .limit(25)
        ).all()
        reasons: list[str] = []
        for r in rows:
            why = " ".join((r.reason or "").split())
            if why and why.lower() not in GENERIC_REJECT_REASONS and why not in reasons:
                reasons.append(why[:200])
            if len(reasons) >= limit:
                break
        if not reasons:
            return ""
        return "\n\nRECENT REJECTIONS BY THE TEAM (do not repeat these mistakes):\n" + "\n".join(f"- {r}" for r in reasons)

    def _build_full_system_prompt(self, helper_prompt: str, examples: list[dict[str, Any]], helper_name: str = "") -> str:
        """Assemble cached-ready system context: helper prompt + full client Business Profile + Reply Rules + 3-5 examples."""
        kb = KnowledgeBase()
        try:
            business_block = kb.build_prompt_context(self.client_id, include_case_studies=True)
        except Exception:  # noqa: BLE001
            business_block = f"CLIENT_ID: {self.client_id}"

        ent = self.db.get(EntityRecord, self.client_id)
        do_not_offer = list(ent.do_not_offer_json or []) if ent else []
        reply_rules = dict(ent.reply_rules_json or {}) if ent else {}

        sample_slice = examples[:4]
        examples_block = ""
        if sample_slice:
            examples_block = "\n\nFEW-SHOT EXAMPLES:\n" + "\n".join(
                json.dumps(ex, ensure_ascii=False) for ex in sample_slice
            )

        rules_block = (
            f"\n\nDO NOT OFFER: {', '.join(do_not_offer) or 'Anything outside approved services'}\n"
            f"REPLY RULES: {json.dumps(reply_rules, ensure_ascii=False) if reply_rules else 'Never invent pricing, timelines, legal terms, or calendar confirmation.'}"
        )
        try:
            from core.profile_wizard import prompt_block

            wizard_block = prompt_block(self.db, self.client_id)
        except Exception:  # noqa: BLE001 - the profile extras are optional
            wizard_block = ""
        rejections = self._recent_rejections(helper_name) if helper_name else ""
        return f"{helper_prompt.strip()}\n\n=== CLIENT BUSINESS PROFILE ===\n{business_block}{rules_block}{wizard_block}{rejections}{examples_block}"

    def run_with_meta(
        self,
        helper_name: str,
        payload: dict[str, Any],
        *,
        run_id: int | None = None,
        prefer_real: bool = False,
    ) -> tuple[dict[str, Any], str, list[str]]:
        """Run helper and return (validated_output, ai_mode, warnings)."""
        helper_dir = HELPERS_DIR / helper_name
        if not helper_dir.exists():
            raise FileNotFoundError(f"Helper folder missing: {helper_dir}")

        examples = load_examples(helper_dir / "examples.jsonl")
        schema_cls = _load_schema(helper_dir)
        helper_prompt = (helper_dir / "prompt.md").read_text(encoding="utf-8")

        tiers = _load_routing_tiers()
        tier_name = _tier_for_helper(helper_name, tiers)
        tier_cfg = tiers.get(tier_name, {})
        provider = str(tier_cfg.get("provider", "gemini"))
        model_id = _resolve_model_for_tier(tier_name, tier_cfg)
        max_tokens_override = (tier_cfg.get("max_output_tokens_by_helper") or {}).get(helper_name)

        settings = get_settings()
        within_budget, alert_90, spent_mo, cap_mo = self._monthly_budget_status()
        warnings: list[str] = []
        if alert_90 and within_budget:
            warnings.append(f"Monthly AI budget >= 90% used (${spent_mo:.2f} / ${cap_mo:.2f}).")
        if prefer_real and not within_budget:
            warnings.append(f"Monthly AI budget reached (${spent_mo:.2f} / ${cap_mo:.2f}); stopped real AI calls.")
        if prefer_real and within_budget and settings.llm_mode != "mock":
            within_day, day_msg = self._daily_cost_guard()
            if not within_day:
                within_budget = False
                warnings.append(day_msg)

        started = time.perf_counter()
        use_real = False
        if prefer_real and within_budget and settings.llm_mode != "mock":
            target_service = "claude" if provider == "claude" else "gemini"
            health = check_connection_health(self.db, client_id=self.client_id, service=target_service)
            use_real = bool(health.healthy and health.mode == "real")
            if not use_real:
                label = "Claude" if target_service == "claude" else "Gemini"
                why = "set to Practice" if health.mode != "real" else (health.detail or health.status or "live check failed")
                warnings.append(
                    f"{label} is not live for this client ({why}); this is a template answer, not AI. "
                    "Open Settings > Connections to fix it."
                )

        ai_mode = "practice"
        used_model = "practice-rules-v2"
        in_tok = 0
        out_tok = 0
        cost_usd = 0.0
        err_msg = ""
        output_dict: dict[str, Any] | None = None

        if use_real and schema_cls is not None:
            full_system = self._build_full_system_prompt(helper_prompt, examples, helper_name)
            user_prompt = f"CLIENT_ID: {self.client_id}\nINPUT_JSON:\n{json.dumps(payload, ensure_ascii=False)}"
            try:
                if provider == "claude":
                    api_key = self._resolve_provider_key("claude", "ANTHROPIC_API_KEY")
                    client = ClaudeClient(api_key)
                    res = client.generate_structured(
                        model=model_id,
                        system_prompt=full_system,
                        user_prompt=user_prompt,
                        schema=schema_cls,
                        temperature=float(tier_cfg.get("temperature", 0.3)),
                        max_output_tokens=int(max_tokens_override or tier_cfg.get("max_output_tokens", 1600)),
                    )
                else:
                    api_key = self._resolve_provider_key("gemini", "GEMINI_API_KEY")
                    g_client = GeminiClient(api_key)
                    res = g_client.generate_structured(
                        model=model_id,
                        system_prompt=full_system,
                        user_prompt=user_prompt,
                        schema=schema_cls,
                        temperature=float(tier_cfg.get("temperature", 0.1)),
                        max_output_tokens=int(max_tokens_override or tier_cfg.get("max_output_tokens", 1024)),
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
                # Rule 4.3 #12: Never fall back silently when a real call fails
                warnings.append(f"AI error ({provider} {model_id}): using practice answer. Error: {err_msg[:120]}")

        if output_dict is None:
            output_dict = generate_practice_output(helper_name, {**self._practice_context(), **payload}, examples)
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
        return output_dict, ai_mode, warnings

    def run(
        self,
        helper_name: str,
        payload: dict[str, Any],
        *,
        run_id: int | None = None,
        prefer_real: bool = False,
    ) -> tuple[dict[str, Any], str]:
        out, mode, _warnings = self.run_with_meta(
            helper_name, payload, run_id=run_id, prefer_real=prefer_real
        )
        return out, mode
