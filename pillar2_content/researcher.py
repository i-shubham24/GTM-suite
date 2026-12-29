"""Pillar 2 Researcher: syncs Pillar 3 buyer questions and ranks trends via Gemini Flash."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import ContentQuestion, ContentTrend, QAOpportunity
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import TrendClusterResult
from pillar2_content.interfaces import ResearcherInterface, TrendTopic


class ContentResearcher(ResearcherInterface):
    """Populates `content_questions` (`questions.db` parity) and `content_trends` (`trends.db` parity)."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def import_pillar3_questions(self, entity_id: str = "humble_solutions", min_score: int = 7, limit: int = 20) -> int:
        """Promote high-intent Pillar 3 Q/A threads into Pillar 2 `content_questions`."""
        opps = list(
            self.db.scalars(
                select(QAOpportunity)
                .where(QAOpportunity.entity_id == entity_id, QAOpportunity.intent_score >= min_score)
                .order_by(QAOpportunity.intent_score.desc())
                .limit(limit)
            ).all()
        )
        added = 0
        for opp in opps:
            exists = self.db.scalar(
                select(ContentQuestion.id).where(ContentQuestion.linked_opportunity_id == opp.id)
            )
            if exists is not None:
                continue
            self.db.add(
                ContentQuestion(
                    entity_id=entity_id,
                    source_platform=opp.platform,
                    question_text=opp.title,
                    demand_score=opp.intent_score,
                    linked_opportunity_id=opp.id,
                )
            )
            added += 1
        self.db.commit()
        return added

    def discover_trends(
        self,
        entity_id: str = "humble_solutions",
        limit: int = 10,
        target_channel: str = "youtube",
        seed_signals: list[str] | None = None,
    ) -> list[TrendTopic]:
        """Use Gemini Flash to cluster buyer questions & signals into ranked topics."""
        self.import_pillar3_questions(entity_id=entity_id)
        questions = list(
            self.db.scalars(
                select(ContentQuestion)
                .where(ContentQuestion.entity_id == entity_id)
                .order_by(ContentQuestion.demand_score.desc())
                .limit(15)
            ).all()
        )
        question_block = "\n".join(f"- [{q.source_platform} | {q.demand_score}/10] {q.question_text}" for q in questions)
        seed_block = "\n".join(f"- {s}" for s in (seed_signals or []))
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=False)

        res = self.router.run(
            tier="triage_fast",
            task_name="trend_clustering",
            pillar="pillar2_content",
            entity_id=entity_id,
            system_prompt="Cluster buyer pain questions and market signals into high-converting organic content topics (score 1-10).",
            user_prompt=(
                f"{entity_ctx}\n"
                f"TARGET_CHANNEL: {target_channel}\n"
                f"BUYER_QUESTIONS:\n{question_block or 'None yet'}\n"
                f"SEED_SIGNALS:\n{seed_block or 'General SMB & Agency tech/growth trends'}"
            ),
            schema=TrendClusterResult,
        ).parsed

        topics: list[TrendTopic] = []
        for item in res.trends[:limit]:
            self.db.add(
                ContentTrend(
                    entity_id=entity_id,
                    channel=item.channel,
                    topic=item.topic,
                    outlier_score=float(item.demand_score),
                    metadata_json={"keywords": item.keywords, "angle": item.angle},
                )
            )
            topics.append(
                TrendTopic(
                    channel=item.channel,
                    topic=item.topic,
                    keyword_cluster=item.keywords,
                    demand_score=item.demand_score,
                )
            )
        self.db.commit()
        return topics
