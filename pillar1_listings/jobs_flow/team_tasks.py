"""Small team-task store (Today items with a due date) shared by the jobs and outbound flows.

There is no task table yet, so tasks live in ``sources`` rows with ``source_type="team_task"``
(``active`` = open). Recommended later: a real ``tasks`` table (see the Sprint 4/5 report).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillar1_listings.jobs_flow.common import iso, parse_iso, utcnow

SRC_TASK = "team_task"


def task_dict(row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    due = parse_iso(cfg.get("due_at"))
    return {
        "id": row.id,
        "pillar": row.pillar,
        "kind": cfg.get("kind", ""),
        "title": cfg.get("title", row.query),
        "details": cfg.get("details", {}),
        "checklist": cfg.get("checklist", []),
        "owner": cfg.get("owner", ""),
        "ref": cfg.get("ref", ""),
        "due_at": iso(due),
        "overdue": bool(due and due < utcnow() and row.active),
        "done": not row.active,
        "done_by": cfg.get("done_by", ""),
        "done_at": cfg.get("done_at"),
        "created_at": iso(row.created_at),
    }


def create_task(
    db: Session,
    client_id: str,
    *,
    pillar: str,
    kind: str,
    title: str,
    due_at: datetime | None = None,
    owner: str = "",
    ref: str = "",
    details: dict[str, Any] | None = None,
    checklist: list[dict[str, Any]] | None = None,
    dedupe_key: str = "",
) -> tuple[SourceRecord, bool]:
    """Create an open task. With ``dedupe_key`` an existing task (open or done) with that key is reused."""
    cid = require_client_id(client_id)
    if dedupe_key:
        for row in db.scalars(scoped_select(SourceRecord, cid, SourceRecord.source_type == SRC_TASK, SourceRecord.pillar == pillar)).all():
            if (row.config_json or {}).get("dedupe_key") == dedupe_key:
                return row, False
    row = SourceRecord(
        client_id=cid,
        pillar=pillar,
        source_type=SRC_TASK,
        query=title[:500],
        schedule="once",
        active=True,
        config_json={
            "kind": kind,
            "title": title[:500],
            "due_at": iso(due_at),
            "owner": owner,
            "ref": ref,
            "details": details or {},
            "checklist": checklist or [],
            "dedupe_key": dedupe_key,
        },
    )
    db.add(row)
    db.flush()
    return row, True


def list_tasks(db: Session, client_id: str, *, pillar: str | None = None, kind: str | None = None, open_only: bool = True) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    stmt = scoped_select(SourceRecord, cid, SourceRecord.source_type == SRC_TASK)
    if pillar:
        stmt = stmt.where(SourceRecord.pillar == pillar)
    if open_only:
        stmt = stmt.where(SourceRecord.active.is_(True))
    rows = db.scalars(stmt.order_by(SourceRecord.id.desc())).all()
    out = [task_dict(r) for r in rows if not kind or (r.config_json or {}).get("kind") == kind]
    out.sort(key=lambda t: (t["done"], t["due_at"] or "9999"))
    return out


def complete_task(db: Session, client_id: str, task_id: int, *, by: str = "operator", checklist_done: list[str] | None = None) -> dict[str, Any]:
    row = verify_client_record(db, SourceRecord, task_id, client_id)
    if row is None or row.source_type != SRC_TASK:
        raise KeyError(f"Task {task_id} not found for this client")
    cfg = dict(row.config_json or {})
    if checklist_done is not None:
        done = set(checklist_done)
        cfg["checklist"] = [{**c, "done": c.get("key") in done or bool(c.get("done"))} for c in cfg.get("checklist", [])]
    cfg["done_by"] = by
    cfg["done_at"] = iso(utcnow())
    row.config_json = cfg
    row.active = False
    db.flush()
    return task_dict(row)
