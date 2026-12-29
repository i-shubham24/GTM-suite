"""Weekly Substack Digest compiler built from winning Pillar 3 Q/A threads."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import ApprovalItem, SubstackDigest
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import DigestResult


def generate_weekly_digest(
    db: Session,
    *,
    entity_id: str = "humble_solutions",
    week_label: str | None = None,
    limit: int = 8,
    approval_ids: list[int] | None = None,
    force_llm_mode: str | None = None,
) -> SubstackDigest:
    """Compile recent approved/copy-ready/posted Q&A answers into a Substack newsletter draft."""
    now = datetime.now(timezone.utc)
    resolved_week = week_label or now.strftime("%Y-W%W")

    if approval_ids:
        items = list(
            db.scalars(
                select(ApprovalItem)
                .where(ApprovalItem.id.in_(approval_ids), ApprovalItem.entity_id == entity_id)
                .order_by(ApprovalItem.intent_score.desc(), ApprovalItem.created_at.desc())
            ).all()
        )
    else:
        items = list(
            db.scalars(
                select(ApprovalItem)
                .where(
                    ApprovalItem.pillar == "pillar3_qa",
                    ApprovalItem.entity_id == entity_id,
                    ApprovalItem.status.in_(["approved", "copy_ready", "published"]),
                )
                .order_by(ApprovalItem.intent_score.desc(), ApprovalItem.created_at.desc())
                .limit(limit)
            ).all()
        )
    if not items:
        # Fallback to top pending items if nothing approved yet so operators can preview
        items = list(
            db.scalars(
                select(ApprovalItem)
                .where(
                    ApprovalItem.pillar == "pillar3_qa",
                    ApprovalItem.entity_id == entity_id,
                )
                .order_by(ApprovalItem.intent_score.desc(), ApprovalItem.created_at.desc())
                .limit(limit)
            ).all()
        )

    kb = KnowledgeBase()
    entity_ctx = kb.build_prompt_context(entity_id, include_case_studies=True)
    snippets = "\n\n".join(
        f"[{idx + 1}] ({item.platform} / score {item.intent_score}/10) Q: {item.title}\n"
        f"Answer: {(item.edited_text or item.draft_text)[:900]}"
        for idx, item in enumerate(items)
    )

    system_prompt = (
        "You are an editorial B2B newsletter writer turning high-signal community Q&A threads "
        "into a crisp, actionable weekly Substack digest in Markdown."
    )
    user_prompt = (
        f"{entity_ctx}\n\n"
        f"WEEK_LABEL: {resolved_week}\n"
        f"SOURCE_QA_THREADS ({len(items)}):\n{snippets or 'No threads yet; draft a framework issue.'}\n\n"
        "Compile a cohesive weekly Substack digest highlighting recurring technical & growth lessons."
    )

    router = LLMRouter(db=db, force_mode=force_llm_mode)
    result = router.run(
        tier="craft_nuance",
        task_name="substack_digest_synthesis",
        pillar="pillar3_qa",
        entity_id=entity_id,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=DigestResult,
    ).parsed

    digest = SubstackDigest(
        entity_id=entity_id,
        week_label=resolved_week,
        title=result.title,
        source_approval_ids_json=[i.id for i in items],
        markdown_draft=result.markdown_body,
        status="draft",
    )
    db.add(digest)
    db.commit()
    db.refresh(digest)
    return digest
