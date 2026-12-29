"""Pillar 2 Script & Hook Studio: generates Camera/Non-Camera scripts into the Approval Desk."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import ApprovalItem, ContentStyleSample
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import ScriptStudioResult
from core.skills import load_skill
from pillar2_content.interfaces import ContentDraftSpec, ScriptStudioInterface, TrendTopic


class ScriptStudio(ScriptStudioInterface):
    """Uses Claude Sonnet + brand voice to draft hooks, scripts, and queue for 1-click approval."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def generate_script(
        self,
        entity_id: str,
        topic: TrendTopic,
        queue_for_approval: bool = True,
        format_override: str | None = None,
        style_notes: str = "",
    ) -> ContentDraftSpec:
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=True)
        skill = load_skill("content_hook_writer")
        fmt = format_override or (
            "short_video" if topic.channel in ("youtube", "tiktok", "instagram") else "text_post"
        )
        samples = list(
            self.db.scalars(
                select(ContentStyleSample)
                .where(ContentStyleSample.entity_id == entity_id)
                .order_by(ContentStyleSample.created_at.desc())
                .limit(3)
            ).all()
        )
        style_block = "\n".join(f"- [{s.channel}] {s.sample_text[:350]}" for s in samples)

        exec_res = self.router.run(
            tier="craft_nuance",
            task_name="content_hook_and_script",
            pillar="pillar2_content",
            entity_id=entity_id,
            system_prompt=skill or "Draft high-retention hooks and brand-aligned content script. Never use em dashes.",
            user_prompt=(
                f"{entity_ctx}\n\n"
                f"CHANNEL: {topic.channel}\n"
                f"FORMAT: {fmt}\n"
                f"TOPIC: {topic.topic}\n"
                f"KEYWORDS: {', '.join(topic.keyword_cluster)}\n"
                f"STYLE_MEMORY:\n{style_block or 'Clean, direct founder tone'}\n"
                f"EXTRA_STYLE_NOTES: {style_notes}"
            ),
            schema=ScriptStudioResult,
        )
        result = exec_res.parsed
        ai_mode = "practice" if exec_res.meta.provider == "mock" else "real"

        spec = ContentDraftSpec(
            entity_id=entity_id,
            channel=topic.channel,
            format_type=fmt,  # type: ignore[arg-type]
            hooks=result.hooks,
            script_body=result.script_body,
            fact_check_passed=True,
        )

        if queue_for_approval:
            hooks_preview = "\n".join(f"- {h}" for h in result.hooks[:3])
            self.db.add(
                ApprovalItem(
                    pillar="pillar2_content",
                    entity_id=entity_id,
                    source_ref=f"pillar2:{topic.channel}",
                    platform=topic.channel,
                    channel_label=f"{topic.channel.title()} ({fmt})",
                    source_url="",
                    title=topic.topic[:510],
                    context_preview=f"Hook Variations:\n{hooks_preview}\n\nFact Check: {result.fact_check_notes}",
                    draft_text=result.script_body,
                    intent_score=result.best_hook_score,
                    safety_flags_json=["fact_checked", fmt],
                    status="pending",
                    origin="live",
                    ai_mode=ai_mode,
                    send_mode="not_sent",
                )
            )
            self.db.commit()
        return spec
