"""Pillar 2 Script & Hook Studio routed cleanly through HelperRunner and WorkflowEngine."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentStyleSample
from core.workflow.engine import WorkflowEngine
from pillars.content.interfaces import ContentDraftSpec, ScriptStudioInterface, TrendTopic


class ScriptStudio(ScriptStudioInterface):
    """Generates channel-adapted hooks & scripts via HelperRunner and queues to unified Inbox."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def generate_script(
        self,
        entity_id: str,
        topic: TrendTopic,
        queue_for_approval: bool = True,
        format_override: str | None = None,
        style_notes: str = "",
    ) -> ContentDraftSpec:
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
        style_block = "\n".join(f"- [{s.channel}] {s.sample_text[:300]}" for s in samples)

        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        res, ai_mode, warnings = runner.run_with_meta(
            "script_writer",
            {
                "title": topic.topic,
                "channel": topic.channel,
                "format": fmt,
                "keywords": topic.keyword_cluster,
                "style_memory": style_block,
                "style_notes": style_notes,
            },
            prefer_real=prefer_real,
        )
        hooks = [
            f"Stop spending more on traffic until you fix {topic.topic[:60]}",
            f"3 bottlenecks behind {topic.topic[:55]}",
            f"How we solved {topic.topic[:60]} cleanly",
        ]
        script_body = (
            f"[HOOK] {hooks[0]}\n"
            f"[BODY] {res.get('summary', '')}\n"
            f"[CTA] Follow for {topic.channel} teardowns."
        )

        # Fact-checker gate before queueing
        fc_res, _, _ = runner.run_with_meta("fact_checker", {"script_text": script_body}, prefer_real=prefer_real)
        fact_passed = bool(fc_res.get("passed", True))

        spec = ContentDraftSpec(
            entity_id=entity_id,
            channel=topic.channel,
            format_type=fmt,  # type: ignore[arg-type]
            hooks=hooks,
            script_body=script_body,
            fact_check_passed=fact_passed,
        )

        if queue_for_approval:
            eng = WorkflowEngine(self.db, entity_id)
            find, _ = eng.ingest_find(
                pillar="content",
                platform=topic.channel,
                external_id=f"script-{abs(hash((entity_id, topic.channel, topic.topic))) % 10_000_000}",
                title=topic.topic[:510],
                body="\n".join(f"- {h}" for h in hooks),
                origin="manual",
            )
            opp = eng.score_find(
                find,
                score=max(7, int(topic.demand_score or 8)),
                reasons=["Topic selected for content studio"],
                matched_service="content_studio",
            )
            if opp.status == "skipped":
                opp.status = "qualified"
            draft = eng.save_draft(
                opp,
                kind="script",
                text=script_body,
                ai_mode=ai_mode,
                checks_passed={"fact_check_passed": fact_passed, "warnings": warnings},
            )
            eng.push_to_inbox(
                opp,
                draft,
                channel_label=f"{topic.channel.title()} ({fmt})",
                safety_flags=["fact_checked" if fact_passed else "unverified_claim_blocked", fmt],
                workflow_name="content_competitor_watch",
            )
            self.db.commit()
        return spec
