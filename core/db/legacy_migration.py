"""One-way migration of legacy Communities tables into the shared core tables.

Legacy tables (no ORM models any more):

- ``approval_queue``    -> ``finds`` + ``opportunities`` + ``drafts`` + ``inbox_items``
- ``qa_opportunities``  -> ``finds`` + ``opportunities``
- ``qa_outcomes``       -> ``outcomes``
- ``pipeline_runs``     -> ``runs``

Rows are copied only where missing, so running it again is safe. Tables are dropped only
when ``drop=True`` is passed (``python cli.py migrate-legacy --drop``).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    RunRecord,
)

LEGACY_TABLES: tuple[str, ...] = ("qa_outcomes", "approval_queue", "qa_opportunities", "pipeline_runs")

_VALID_ORIGINS = ("live", "sample", "manual", "import")
_QA_STATUS_MAP = {
    "new": "found",
    "pending": "found",
    "filtered_out": "skipped",
    "skipped": "skipped",
    "qualified_queued": "qualified",
    "qualified": "qualified",
    "drafted": "qualified",
}
_DECISION_MAP = {
    "pending": "pending",
    "copy_ready": "handed_off",
    "approved": "approved",
    "published": "sent",
    "rejected": "rejected",
    "failed": "failed",
}


def _rows(db: Session, table: str) -> list[dict[str, Any]]:
    return [dict(r) for r in db.execute(text(f"SELECT * FROM {table} ORDER BY id")).mappings().all()]


def _as_dt(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _as_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    import json

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _get_or_create_find(db: Session, *, client_id: str, pillar: str, platform: str, external_id: str, **fields: Any) -> FindRecord:
    find = db.scalars(
        select(FindRecord).where(
            FindRecord.client_id == client_id,
            FindRecord.platform == platform,
            FindRecord.external_id == external_id,
        )
    ).first()
    if find is not None:
        return find
    origin = fields.pop("origin", "manual")
    find = FindRecord(
        client_id=client_id,
        pillar=pillar,
        platform=platform,
        external_id=external_id,
        origin=origin if origin in _VALID_ORIGINS else "manual",
        **fields,
    )
    db.add(find)
    db.flush()
    return find


def _migrate_approval_queue(db: Session) -> int:
    from core.workflow.pillars import normalize_pillar

    done = {
        x
        for x in db.scalars(
            select(InboxItemRecord.approval_queue_id).where(InboxItemRecord.approval_queue_id.is_not(None))
        ).all()
    }
    copied = 0
    for leg in _rows(db, "approval_queue"):
        if leg["id"] in done:
            continue
        pillar = normalize_pillar(leg.get("pillar"))
        platform = str(leg.get("platform") or "manual").lower()
        client_id = str(leg.get("entity_id") or "humble_solutions")
        find = _get_or_create_find(
            db,
            client_id=client_id,
            pillar=pillar,
            platform=platform,
            external_id=str(leg.get("source_ref") or f"legacy-{leg['id']}"),
            url=str(leg.get("source_url") or ""),
            title=str(leg.get("title") or "")[:510],
            body=str(leg.get("context_preview") or ""),
            origin=str(leg.get("origin") or "manual"),
        )
        decision = _DECISION_MAP.get(str(leg.get("status") or "pending"), "pending")
        opp = OpportunityRecord(
            client_id=client_id,
            find_id=find.id,
            pillar=pillar,
            score=max(1, min(10, int(leg.get("intent_score") or 7))),
            reasons_json=["Migrated from legacy queue"],
            matched_service=pillar,
            status="in_inbox" if decision == "pending" else decision,
        )
        db.add(opp)
        db.flush()
        draft_text = str(leg.get("draft_text") or "")
        edited = str(leg.get("edited_text") or "")
        ai_mode = str(leg.get("ai_mode") or "practice")
        draft = DraftRecord(
            client_id=client_id,
            opportunity_id=opp.id,
            pillar=pillar,
            kind="reply",
            text=edited.strip() or draft_text,
            versions_json=[draft_text] + ([edited] if edited else []),
            ai_mode=ai_mode if ai_mode in ("real", "practice", "none") else "practice",
        )
        db.add(draft)
        db.flush()
        db.add(
            InboxItemRecord(
                client_id=client_id,
                draft_id=draft.id,
                opportunity_id=opp.id,
                approval_queue_id=leg["id"],
                pillar=pillar,
                source_ref=str(leg.get("source_ref") or ""),
                platform=platform,
                channel_label=str(leg.get("channel_label") or ""),
                source_url=str(leg.get("source_url") or ""),
                title=str(leg.get("title") or "")[:510],
                context_preview=str(leg.get("context_preview") or ""),
                draft_text=draft_text,
                edited_text=edited,
                matched_case_study_id=str(leg.get("matched_case_study_id") or ""),
                intent_score=int(leg.get("intent_score") or 7),
                safety_flags_json=_as_json(leg.get("safety_flags_json"), []),
                origin=str(leg.get("origin") or "manual"),
                ai_mode=draft.ai_mode,
                send_mode=str(leg.get("send_mode") or "not_sent"),
                decision=decision,
                reason=str(leg.get("reviewer_notes") or ""),
                reviewed_by=str(leg.get("reviewed_by") or ""),
                published_at=_as_dt(leg.get("published_at")),
                publish_result_json=_as_json(leg.get("publish_result_json"), {}),
                decided_at=_as_dt(leg.get("reviewed_at")),
            )
        )
        copied += 1
    db.flush()
    return copied


def _migrate_qa_opportunities(db: Session) -> tuple[int, dict[int, int]]:
    """Copy legacy Communities finds; return (copied, legacy_id -> opportunities.id)."""
    copied = 0
    id_map: dict[int, int] = {}
    for leg in _rows(db, "qa_opportunities"):
        client_id = str(leg.get("entity_id") or "humble_solutions")
        platform = str(leg.get("platform") or "web").lower()
        existing = db.scalars(
            select(FindRecord).where(
                FindRecord.client_id == client_id,
                FindRecord.platform == platform,
                FindRecord.external_id == str(leg.get("external_id")),
            )
        ).first()
        find = existing or _get_or_create_find(
            db,
            client_id=client_id,
            pillar="communities",
            platform=platform,
            external_id=str(leg.get("external_id")),
            url=str(leg.get("url") or ""),
            title=str(leg.get("title") or "")[:510],
            body=str(leg.get("body") or ""),
            origin=str(leg.get("origin") or "live"),
            raw_json={**_as_json(leg.get("raw_json"), {}), "author": leg.get("author") or "", "legacy_qa_opportunity_id": leg["id"]},
        )
        if existing is None:
            copied += 1
        opp = db.scalars(select(OpportunityRecord).where(OpportunityRecord.find_id == find.id)).first()
        if opp is None:
            score = max(1, min(10, int(leg.get("intent_score") or 1)))
            opp = OpportunityRecord(
                client_id=client_id,
                find_id=find.id,
                pillar="communities",
                score=score,
                reasons_json=[str(leg.get("triage_rationale") or "Migrated from legacy Communities table")],
                matched_service=str(leg.get("matched_service") or ""),
                region=str(leg.get("region_match") or "global"),
                status=_QA_STATUS_MAP.get(str(leg.get("status") or "new"), "found"),
            )
            db.add(opp)
            db.flush()
        id_map[int(leg["id"])] = opp.id
    db.flush()
    return copied, id_map


def _migrate_qa_outcomes(db: Session, opp_map: dict[int, int]) -> int:
    done: set[int] = set()
    for meta in db.scalars(select(OutcomeRecord.metadata_json)).all():
        if isinstance(meta, dict) and meta.get("legacy_qa_outcome_id") is not None:
            done.add(int(meta["legacy_qa_outcome_id"]))
    copied = 0
    for leg in _rows(db, "qa_outcomes"):
        if int(leg["id"]) in done:
            continue
        opp_id: int | None = None
        client_id = ""
        if leg.get("approval_id"):
            inbox = db.get(InboxItemRecord, int(leg["approval_id"]))
            if inbox is not None:
                opp_id = inbox.opportunity_id
                client_id = inbox.client_id
        if opp_id is None and leg.get("opportunity_id"):
            opp_id = opp_map.get(int(leg["opportunity_id"]))
        if opp_id is not None and not client_id:
            opp = db.get(OpportunityRecord, opp_id)
            client_id = opp.client_id if opp else ""
        if not client_id:
            continue  # orphan row: nothing to attach to
        stage = str(leg.get("outcome_stage") or "posted")
        db.add(
            OutcomeRecord(
                client_id=client_id,
                opportunity_id=opp_id,
                replied=stage in ("op_replied", "dm_started", "call_booked", "won"),
                call_booked=stage in ("call_booked", "won"),
                metadata_json={
                    "legacy_qa_outcome_id": int(leg["id"]),
                    "outcome_stage": stage,
                    "platform": leg.get("platform") or "",
                    "utm_link": leg.get("utm_link") or "",
                    "notes": leg.get("notes") or "",
                    "deal_id": leg.get("deal_id"),
                    "approval_id": leg.get("approval_id"),
                },
                recorded_at=_as_dt(leg.get("logged_at")) or datetime.now(timezone.utc),
            )
        )
        copied += 1
    db.flush()
    return copied


def _migrate_pipeline_runs(db: Session) -> int:
    from core.workflow.pillars import normalize_pillar

    copied = 0
    for leg in _rows(db, "pipeline_runs"):
        marker = f"[legacy pipeline_run {leg['id']}]"
        exists = db.scalars(select(RunRecord.id).where(RunRecord.summary.like(f"%{marker}%"))).first()
        if exists is not None:
            continue
        db.add(
            RunRecord(
                client_id=str(leg.get("entity_id") or "humble_solutions"),
                workflow=f"{normalize_pillar(leg.get('pillar'))}_legacy_scan",
                trigger=str(leg.get("trigger") or "manual"),
                counts_json={
                    "found": int(leg.get("ingested_count") or 0),
                    "triaged": int(leg.get("triaged_count") or 0),
                    "qualified": int(leg.get("qualified_count") or 0),
                    "drafted": int(leg.get("drafted_count") or 0),
                },
                status=str(leg.get("status") or "completed"),
                summary=f"{leg.get('summary') or ''} {marker}".strip(),
                started_at=_as_dt(leg.get("started_at")) or datetime.now(timezone.utc),
                finished_at=_as_dt(leg.get("finished_at")),
            )
        )
        copied += 1
    db.flush()
    return copied


def migrate_legacy_tables(eng: Engine, *, drop: bool = False) -> dict[str, Any]:
    """Copy any legacy rows into the core tables (idempotent); optionally drop the legacy tables."""
    insp = inspect(eng)
    present = [t for t in LEGACY_TABLES if insp.has_table(t)]
    report: dict[str, Any] = {"present": present, "copied": {}, "dropped": []}
    if not present:
        return report

    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as db:
        if "approval_queue" in present:
            report["copied"]["approval_queue"] = _migrate_approval_queue(db)
        opp_map: dict[int, int] = {}
        if "qa_opportunities" in present:
            copied, opp_map = _migrate_qa_opportunities(db)
            report["copied"]["qa_opportunities"] = copied
        if "qa_outcomes" in present:
            report["copied"]["qa_outcomes"] = _migrate_qa_outcomes(db, opp_map)
        if "pipeline_runs" in present:
            report["copied"]["pipeline_runs"] = _migrate_pipeline_runs(db)
        db.commit()

    if drop:
        with eng.begin() as conn:
            for table in LEGACY_TABLES:  # order respects FKs (qa_outcomes first)
                if table in present:
                    conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
                    report["dropped"].append(table)
    return report
