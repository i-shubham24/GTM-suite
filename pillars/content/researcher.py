"""Content Engine Researcher: imports high-intent buyer questions and ranks weekly topics via HelperRunner."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentQuestion, ContentTrend, FindRecord, OpportunityRecord
from core.knowledge_base import KnowledgeBase
from core.models.scope import scoped_select
from pillars.content.interfaces import ResearcherInterface, TrendTopic


class ContentResearcher(ResearcherInterface):
    """Populates `content_questions` and `content_trends` through unified HelperRunner."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def import_pillar3_questions(self, entity_id: str = "humble_solutions", min_score: int = 7, limit: int = 20) -> int:
        opps = list(
            self.db.scalars(
                scoped_select(
                    OpportunityRecord,
                    entity_id,
                    OpportunityRecord.pillar == "communities",
                    OpportunityRecord.score >= min_score,
                )
                .order_by(OpportunityRecord.score.desc())
                .limit(limit)
            ).all()
        )
        added = 0
        for opp in opps:
            find = self.db.get(FindRecord, opp.find_id)
            if find is None:
                continue
            exists = self.db.scalar(
                select(ContentQuestion.id).where(ContentQuestion.linked_opportunity_id == opp.id)
            )
            if exists is not None:
                continue
            self.db.add(
                ContentQuestion(
                    entity_id=entity_id,
                    source_platform=find.platform,
                    question_text=find.title,
                    demand_score=opp.score,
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
        self.import_pillar3_questions(entity_id=entity_id)
        questions = list(
            self.db.scalars(
                select(ContentQuestion)
                .where(ContentQuestion.entity_id == entity_id)
                .order_by(ContentQuestion.demand_score.desc())
                .limit(15)
            ).all()
        )
        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        topics: list[TrendTopic] = []

        if not questions:
            seeds = list(seed_signals or [])
            if not seeds:
                try:
                    ent = KnowledgeBase().get_entity(entity_id)
                    seeds = [f"{s.name} for {ent.target_regions[0] if ent.target_regions else 'B2B'} buyers" for s in ent.service_lines[:3]]
                except Exception:  # noqa: BLE001
                    seeds = ["Shopify Core Web Vitals speed audit", "Monthly Tech AMC retainer ROI", "White-label agency development partner"]
            for sig in seeds[:limit]:
                res, _ = runner.run("topic_finder", {"title": sig, "channel": target_channel}, prefer_real=prefer_real)
                sc = int(res.get("score", 7))
                self.db.add(
                    ContentTrend(
                        entity_id=entity_id,
                        channel=target_channel,
                        topic=sig,
                        outlier_score=float(sc),
                        metadata_json={"keywords": [sig.lower()], "angle": res.get("summary", "")},
                    )
                )
                topics.append(TrendTopic(channel=target_channel, topic=sig, keyword_cluster=[sig.lower()], demand_score=sc))  # type: ignore[arg-type]
        else:
            for q in questions[:limit]:
                runner.run("topic_finder", {"title": q.question_text, "channel": target_channel}, prefer_real=prefer_real)
                self.db.add(
                    ContentTrend(
                        entity_id=entity_id,
                        channel=target_channel,
                        topic=q.question_text,
                        outlier_score=float(q.demand_score),
                        metadata_json={"keywords": [q.source_platform], "angle": f"Buyer question from {q.source_platform}"},
                    )
                )
                topics.append(
                    TrendTopic(
                        channel=target_channel,  # type: ignore[arg-type]
                        topic=q.question_text,
                        keyword_cluster=[q.source_platform],
                        demand_score=q.demand_score,
                    )
                )
        self.db.commit()
        return topics
