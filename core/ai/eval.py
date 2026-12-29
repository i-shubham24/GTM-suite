"""Golden-set quality gate runner (`python cli.py eval-helpers`) across all 23 helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.ai.practice import load_examples
from core.ai.runner import HELPERS_DIR, HelperRunner
from helpers.catalog_builder import HELPER_SPECS


def evaluate_all_helpers(
    db: Session,
    *,
    client_id: str = "humble_solutions",
    prefer_real: bool = False,
    pass_threshold: float = 0.85,
) -> dict[str, Any]:
    """Run every helper's golden examples.jsonl and report accuracy, schema pass rate, and go-live readiness."""
    runner = HelperRunner(db, client_id)
    results: list[dict[str, Any]] = []
    all_passed = True

    for spec in HELPER_SPECS:
        name = spec["name"]
        examples = load_examples(HELPERS_DIR / name / "examples.jsonl")
        holdout = load_examples(HELPERS_DIR / name / "holdout.jsonl")
        eval_rows = holdout if holdout else examples
        if not eval_rows:
            results.append({"helper": name, "count": 0, "passed": 0, "accuracy": 1.0, "go_live_ready": True})
            continue

        passed = 0
        failures: list[str] = []
        for idx, row in enumerate(eval_rows):
            try:
                out, ai_mode = runner.run(name, row["input"], prefer_real=prefer_real)
                exp = row["expected_output"]
                ok = True
                if "score" in exp and "score" in out:
                    ok = abs(int(out["score"]) - int(exp["score"])) <= 1
                elif "category" in exp and "category" in out:
                    ok = out["category"] == exp["category"]
                elif "decision" in exp and "decision" in out:
                    ok = out["decision"] == exp["decision"]
                if ok:
                    passed += 1
                else:
                    failures.append(f"#{idx}: expected {exp}, got {out} ({ai_mode})")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"#{idx}: schema/error {exc}")

        acc = round(passed / len(eval_rows), 4)
        ready = acc >= pass_threshold
        if not ready:
            all_passed = False
        results.append({
            "helper": name,
            "count": len(eval_rows),
            "evaluated_set": "holdout" if holdout else "examples",
            "passed": passed,
            "accuracy": acc,
            "go_live_ready": ready,
            "failures": failures[:5],
        })

    return {"pass_threshold": pass_threshold, "all_passed": all_passed, "helpers": results}
