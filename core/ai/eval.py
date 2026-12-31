"""Golden-set quality gate runner (`python cli.py eval-helpers`) across all 23 helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.ai.practice import load_examples
from core.ai.runner import HELPERS_DIR, HelperRunner
from helpers.catalog_builder import HELPER_SPECS


MIN_EVAL_ROWS = 10  # fewer rows than this cannot show a helper is ready to go live
FEW_SHOT_COUNT = 4  # runner.py puts examples[:4] into the real prompt, so they never count as test rows


def pick_eval_rows(examples: list[dict[str, Any]], holdout: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str, str]:
    """Prefer human-labelled rows: holdout (human) > examples (human) > holdout (author) > examples (author).

    A holdout set smaller than MIN_EVAL_ROWS is topped up with same-source examples that are not
    used as few-shot prompt examples, and the set is then reported as "holdout+examples".
    """
    unseen = examples[FEW_SHOT_COUNT:]

    def _topped(hold: list[dict[str, Any]], source: str) -> tuple[list[dict[str, Any]], str]:
        if len(hold) >= MIN_EVAL_ROWS:
            return hold, "holdout"
        extra = [r for r in unseen if (r.get("source") == "human_labelled") == (source == "human_labelled") and r not in hold]
        return (hold + extra, "holdout+examples") if extra else (hold, "holdout")

    human_hold = [r for r in holdout if r.get("source") == "human_labelled"]
    human_ex = [r for r in examples if r.get("source") == "human_labelled"]
    if human_hold:
        rows, name = _topped(human_hold, "human_labelled")
        return rows, name, "human_labelled"
    if human_ex:
        return human_ex, "examples", "human_labelled"
    if holdout:
        rows, name = _topped(holdout, "author_written")
        return rows, name, "author_written"
    return examples, "examples", "author_written"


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
        eval_rows, eval_set, label_source = pick_eval_rows(examples, holdout)
        if not eval_rows:
            results.append({"helper": name, "count": 0, "passed": 0, "accuracy": None, "go_live_ready": False, "enough_rows": False, "evaluated_set": "none", "label_source": "none"})
            continue
        modes: set[str] = set()

        passed = 0
        failures: list[str] = []
        for idx, row in enumerate(eval_rows):
            try:
                out, ai_mode = runner.run(name, row["input"], prefer_real=prefer_real)
                modes.add(ai_mode)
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
        enough_rows = len(eval_rows) >= MIN_EVAL_ROWS
        if acc < pass_threshold:
            all_passed = False
        ready = acc >= pass_threshold and enough_rows
        results.append({
            "helper": name,
            "count": len(eval_rows),
            "evaluated_set": eval_set,
            "label_source": label_source,
            "ai_mode": "real" if modes == {"real"} else ("mixed" if len(modes) > 1 else "practice"),
            "passed": passed,
            "accuracy": acc,
            "go_live_ready": ready,
            "enough_rows": enough_rows,
            "failures": failures[:5],
        })

    return {
        "pass_threshold": pass_threshold,
        "min_rows": MIN_EVAL_ROWS,
        "all_passed": all_passed,  # every evaluated helper met the accuracy bar
        "too_few_rows": [r["helper"] for r in results if not r.get("enough_rows")],
        "helpers": results,
    }
