"""Weekly Substack Digest compiler built from winning Communities Q&A answers."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import InboxItemRecord, SubstackDigest
from core.models.scope import scoped_select


def generate_weekly_digest(
    db: Session,
    *,
    entity_id: str = "humble_solutions",
    week_label: str | None = None,
    limit: int = 8,
    approval_ids: list[int] | None = None,
    force_llm_mode: str | None = None,
) -> SubstackDigest:
    """Compile approved or pending Communities answers into a Substack newsletter draft."""
    now = datetime.now(timezone.utc)
    resolved_week = week_label or now.strftime("%Y-W%W")

    if approval_ids:
        items = list(
            db.scalars(
                scoped_select(InboxItemRecord, entity_id, InboxItemRecord.id.in_(approval_ids))
                .order_by(InboxItemRecord.intent_score.desc(), InboxItemRecord.created_at.desc())
            ).all()
        )
    else:
        items = list(
            db.scalars(
                scoped_select(
                    InboxItemRecord,
                    entity_id,
                    InboxItemRecord.pillar == "communities",
                    InboxItemRecord.decision.in_(["approved", "handed_off", "sent"]),
                )
                .order_by(InboxItemRecord.intent_score.desc(), InboxItemRecord.created_at.desc())
                .limit(limit)
            ).all()
        )
    if not items:
        items = list(
            db.scalars(
                scoped_select(InboxItemRecord, entity_id, InboxItemRecord.pillar == "communities")
                .order_by(InboxItemRecord.intent_score.desc(), InboxItemRecord.created_at.desc())
                .limit(limit)
            ).all()
        )

    runner = HelperRunner(db, entity_id)
    runner.run(
        "weekly_report",
        {"title": f"Weekly Community Digest {resolved_week}", "thread_count": len(items)},
        prefer_real=force_llm_mode != "mock",
    )

    sections = "\n\n".join(
        f"## {idx + 1}. {item.title}\n{(item.edited_text or item.draft_text)[:700]}"
        for idx, item in enumerate(items)
    )
    markdown_body = (
        f"# Founder Tech & Growth Field Notes ({resolved_week})\n\n"
        + (sections or "No community threads approved yet this week.")
    )

    digest = SubstackDigest(
        entity_id=entity_id,
        week_label=resolved_week,
        title=f"Founder Tech & Growth Field Notes ({resolved_week})",
        source_approval_ids_json=[i.id for i in items],
        markdown_draft=markdown_body,
        status="draft",
    )
    db.add(digest)
    db.commit()
    db.refresh(digest)
    return digest
