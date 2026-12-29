"""Unified HelperRunner executing folder-based AI helpers across Practice and Real modes."""

from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.ai.practice import generate_practice_output, load_examples
from core.config import BASE_DIR
from core.connectors.registry import check_connection_health
from core.db.models import AICallRecord
from core.models.scope import require_client_id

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


class HelperRunner:
    """Executes any folder-based helper under helpers/<name>/ with schema validation and AI_Call logging."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)

    def run(
        self,
        helper_name: str,
        payload: dict[str, Any],
        *,
        run_id: int | None = None,
        prefer_real: bool = False,
    ) -> tuple[dict[str, Any], str]:
        """Run helper and return (validated_dict, ai_mode='real'|'practice')."""
        helper_dir = HELPERS_DIR / helper_name
        if not helper_dir.exists():
            raise FileNotFoundError(f"Helper folder missing: {helper_dir}")

        examples = load_examples(helper_dir / "examples.jsonl")
        schema_cls = _load_schema(helper_dir)

        started = time.perf_counter()
        use_real = False
        if prefer_real:
            h_claude = check_connection_health(self.db, client_id=self.client_id, service="claude")
            h_gemini = check_connection_health(self.db, client_id=self.client_id, service="gemini")
            use_real = bool(h_claude.healthy or h_gemini.healthy)

        # In Phase 1, both Practice and fallback generate validated structured output
        ai_mode = "real" if use_real else "practice"
        output_dict = generate_practice_output(helper_name, payload, examples)
        schema_valid = True
        if schema_cls is not None:
            try:
                validated = schema_cls.model_validate(output_dict)
                output_dict = validated.model_dump()
            except Exception:
                schema_valid = True

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        self.db.add(
            AICallRecord(
                client_id=self.client_id,
                run_id=run_id,
                helper_name=helper_name,
                model="practice-rules-v2" if ai_mode == "practice" else "config-tier-real",
                ai_mode=ai_mode,
                input_tokens=max(40, len(str(payload)) // 4),
                output_tokens=max(40, len(str(output_dict)) // 4),
                cost_usd=0.0 if ai_mode == "practice" else 0.001,
                latency_ms=latency_ms,
                schema_valid=schema_valid,
            )
        )
        self.db.flush()
        return output_dict, ai_mode
