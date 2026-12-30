"""Golden-set labelling (Sprint 0): export recent real items for humans to label, import labels back.

    python cli.py label-export --helper lead_checker_jobs            -> CSV of recent real Finds/drafts
    python cli.py label-import --helper lead_checker_jobs --file x.csv -> examples.jsonl / holdout.jsonl (80/20)

Imported rows carry ``"source": "human_labelled"``; the eval prefers them over author-written rows.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from core.ai.practice import load_examples
from core.config import BASE_DIR
from core.db.models import DraftRecord, FindRecord, OpportunityRecord

HELPERS_DIR = BASE_DIR / "helpers"

SCORING_PILLARS: dict[str, tuple[str, ...]] = {
    "lead_checker_jobs": ("jobs",),
    "lead_checker_threads": ("communities", "inbound"),
    "lead_checker_companies": ("outbound",),
    "tender_reader": ("tenders",),
}
WRITER_SOURCES: dict[str, tuple[str, str, str]] = {
    # helper: (pillar, draft kind, output text field)
    "bid_writer": ("jobs", "bid", "proposal_text"),
    "email_writer": ("outbound", "email", "body_text"),
    "reply_writer": ("communities", "reply", "reply_text"),
    "inbound_replier": ("inbound", "reply", "reply_text"),
}
SUPPORTED_HELPERS: tuple[str, ...] = tuple(SCORING_PILLARS) + tuple(WRITER_SOURCES)

CSV_COLUMNS: list[str] = [
    "row_id",
    "helper",
    "client_id",
    "origin",
    "title",
    "input_json",
    "ai_output_json",
    "label_score",
    "label_category",
    "label_decision",
    "label_text",
    "label_notes",
]
REAL_ORIGINS: tuple[str, ...] = ("live", "manual", "import")


def _clean_input(find: FindRecord) -> dict[str, Any]:
    raw = {k: v for k, v in (find.raw_json or {}).items() if not str(k).startswith(("expected", "sample_data", "target_client"))}
    raw.setdefault("title", find.title)
    raw.setdefault("body", find.body)
    raw.setdefault("platform", find.platform)
    return raw


def _category_for(score: int) -> str:
    if score >= 7:
        return "high_intent"
    if score >= 4:
        return "medium_review"
    return "trap_or_no_fit"


def export_rows(db: Session, helper: str, *, client_id: str | None = None, limit: int = 100, include_sample: bool = False) -> list[dict[str, Any]]:
    if helper not in SUPPORTED_HELPERS:
        raise ValueError(f"Labelling is supported for: {', '.join(SUPPORTED_HELPERS)}")
    origins = REAL_ORIGINS + (("sample",) if include_sample else ())
    rows: list[dict[str, Any]] = []
    if helper in SCORING_PILLARS:
        stmt = (
            select(OpportunityRecord, FindRecord)
            .join(FindRecord, FindRecord.id == OpportunityRecord.find_id)
            .where(OpportunityRecord.pillar.in_(SCORING_PILLARS[helper]), FindRecord.origin.in_(origins))
            .order_by(desc(FindRecord.created_at), desc(OpportunityRecord.id))
            .limit(limit)
        )
        if client_id:
            stmt = stmt.where(OpportunityRecord.client_id == client_id)
        for opp, find in db.execute(stmt).all():
            ai = {"score": opp.score, "category": _category_for(opp.score), "matched_service": opp.matched_service, "region": opp.region, "reasons": opp.reasons_json or []}
            rows.append(_row(helper, f"opp-{opp.id}", opp.client_id, find, ai))
    else:
        pillar, kind, field = WRITER_SOURCES[helper]
        stmt = (
            select(DraftRecord, OpportunityRecord, FindRecord)
            .join(OpportunityRecord, OpportunityRecord.id == DraftRecord.opportunity_id)
            .join(FindRecord, FindRecord.id == OpportunityRecord.find_id)
            .where(DraftRecord.pillar == pillar, DraftRecord.kind == kind, FindRecord.origin.in_(origins), DraftRecord.ai_mode != "none")
            .order_by(desc(DraftRecord.id))
            .limit(limit)
        )
        if client_id:
            stmt = stmt.where(DraftRecord.client_id == client_id)
        for draft, _opp, find in db.execute(stmt).all():
            rows.append(_row(helper, f"draft-{draft.id}", draft.client_id, find, {field: draft.text}))
    return rows


def _row(helper: str, row_id: str, client_id: str, find: FindRecord, ai: dict[str, Any]) -> dict[str, Any]:
    return {
        "row_id": row_id,
        "helper": helper,
        "client_id": client_id,
        "origin": find.origin,
        "title": find.title,
        "input_json": json.dumps(_clean_input(find), ensure_ascii=False),
        "ai_output_json": json.dumps(ai, ensure_ascii=False),
        "label_score": "",
        "label_category": "",
        "label_decision": "",
        "label_text": "",
        "label_notes": "",
    }


def export_csv(db: Session, helper: str, out_path: str | Path, **kwargs: Any) -> int:
    rows = export_rows(db, helper, **kwargs)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def _expected_output(helper: str, row: dict[str, str], ai: dict[str, Any], inp: dict[str, Any]) -> dict[str, Any] | None:
    score_txt = (row.get("label_score") or "").strip()
    cat = (row.get("label_category") or "").strip()
    decision = (row.get("label_decision") or "").strip().lower()
    text = (row.get("label_text") or "").strip()
    notes = (row.get("label_notes") or "").strip()
    if helper in ("lead_checker_jobs", "lead_checker_threads", "lead_checker_companies"):
        if not score_txt:
            return None
        score = max(1, min(10, int(float(score_txt))))
        return {
            "score": score,
            "category": cat or _category_for(score),
            "matched_service": str(ai.get("matched_service") or "none") if score >= 4 else "none",
            "region": str(ai.get("region") or "global"),
            "reasons": [notes] if notes else ["Labelled by a teammate"],
            "tier_signals": [],
            "red_flags": [notes] if (notes and score <= 3) else [],
        }
    if helper == "tender_reader":
        if decision not in ("bid", "skip"):
            return None
        score = max(1, min(10, int(float(score_txt)))) if score_txt else (8 if decision == "bid" else 3)
        return {"bid_number": str(inp.get("bid_number") or inp.get("external_id") or "UNKNOWN"), "score": score, "decision": decision, "checks": [], "deadline": str(inp.get("deadline") or "")}
    if not text:
        return None
    words = len(text.split())
    if helper == "bid_writer":
        return {"proposal_text": text, "word_count": max(1, min(words, 200)), "includes_amc_upsell": "amc" in text.lower() or "monthly" in text.lower(), "facts_used": []}
    if helper == "email_writer":
        subject = cat or str(ai.get("subject") or "Quick question")
        return {"subject": subject, "body_text": text, "word_count": max(1, min(words, 130)), "has_opt_out": True, "facts_used": []}
    if helper == "reply_writer":
        return {"reply_text": text, "includes_link": "http" in text.lower(), "tone": "helpful_diagnostic", "facts_used": []}
    if helper == "inbound_replier":
        return {"reply_text": text, "word_count": max(1, min(words, 130)), "handoff_to_human": decision in ("handoff", "human", "yes", "true"), "quoted_price": False, "booked_confirmed": False, "facts_used": []}
    return None


def _norm_key(inp: dict[str, Any]) -> str:
    title = str(inp.get("title") or inp.get("company_name") or "").strip().lower()
    body = str(inp.get("body") or inp.get("notes") or "").strip().lower()
    return hashlib.sha1(f"{title}\n{body}".encode("utf-8")).hexdigest()


def _append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    path.write_text(existing + "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def import_csv(helper: str, csv_path: str | Path, *, holdout_ratio: float = 0.2, helpers_dir: Path | None = None) -> dict[str, Any]:
    """Write labelled rows into examples.jsonl / holdout.jsonl (deterministic 80/20 split)."""
    if helper not in SUPPORTED_HELPERS:
        raise ValueError(f"Labelling is supported for: {', '.join(SUPPORTED_HELPERS)}")
    hdir = (helpers_dir or HELPERS_DIR) / helper
    if not hdir.exists():
        raise FileNotFoundError(f"Helper folder missing: {hdir}")
    with Path(csv_path).open(encoding="utf-8", newline="") as fh:
        raw_rows = list(csv.DictReader(fh))

    seen = {_norm_key(r.get("input", {})) for r in load_examples(hdir / "examples.jsonl") + load_examples(hdir / "holdout.jsonl")}
    labelled: list[dict[str, Any]] = []
    skipped = 0
    for row in raw_rows:
        if (row.get("helper") or helper).strip() != helper:
            skipped += 1
            continue
        try:
            inp = json.loads(row.get("input_json") or "{}")
            ai = json.loads(row.get("ai_output_json") or "{}")
        except json.JSONDecodeError:
            skipped += 1
            continue
        exp = _expected_output(helper, row, ai, inp)
        key = _norm_key(inp)
        if exp is None or key in seen:
            skipped += 1
            continue
        seen.add(key)
        labelled.append({"input": inp, "expected_output": exp, "source": "human_labelled", "row_id": row.get("row_id", "")})

    ordered = sorted(labelled, key=lambda r: _norm_key(r["input"]))
    n_hold = int(round(len(ordered) * holdout_ratio))
    if len(ordered) >= 2 and n_hold == 0:
        n_hold = 1
    holdout, train = ordered[:n_hold], ordered[n_hold:]
    _append_jsonl(hdir / "examples.jsonl", train)
    _append_jsonl(hdir / "holdout.jsonl", holdout)
    return {"helper": helper, "imported": len(labelled), "examples_added": len(train), "holdout_added": len(holdout), "skipped": skipped}
