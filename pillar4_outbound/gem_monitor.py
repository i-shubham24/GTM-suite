"""Pillar 4 GeM Portal & Government Contract Tender Evaluator."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.db.models import ApprovalItem, OutboundLead
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import GeMTenderScoreResult
from pillar4_outbound.interfaces import GeMTenderAlert


class GeMMonitor:
    """Scores GeM Portal tenders (1-10) via Gemini and queues bid-ready checklists."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def evaluate_tenders(
        self,
        tenders: list[dict[str, str]],
        *,
        entity_id: str = "assignxperts",
        min_score: int = 7,
    ) -> list[GeMTenderAlert]:
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=False)
        alerts: list[GeMTenderAlert] = []

        for row in tenders:
            tender_id = str(row.get("tender_id", "GEM-TENDER"))
            title = str(row.get("title", ""))
            dept = str(row.get("department", "Public Sector"))
            deadline = str(row.get("deadline", "TBD"))
            scope = str(row.get("scope", title))

            exec_res = self.router.run(
                tier="triage_fast",
                task_name="tender_parsing",
                pillar="pillar4_outbound",
                entity_id=entity_id,
                system_prompt="Evaluate GeM Portal / Govt tender fit (1-10) and extract eligibility checklist.",
                user_prompt=f"{entity_ctx}\nTENDER_ID: {tender_id}\nTENDER_TITLE: {title}\nDEPT: {dept}\nSCOPE: {scope}",
                schema=GeMTenderScoreResult,
            )
            res = exec_res.parsed
            ai_mode = "practice" if exec_res.meta.provider == "mock" else "real"
            origin = str(row.get("origin") or "manual")

            if res.fit_score < min_score:
                continue

            alert = GeMTenderAlert(
                tender_id=tender_id,
                title=title,
                department=dept,
                deadline=deadline,
                eligibility_summary=res.eligibility_summary,
                fit_score=res.fit_score,
            )
            alerts.append(alert)

            self.db.add(
                OutboundLead(
                    entity_id=entity_id,
                    track="gem_portal",
                    company_name=dept,
                    region="IN",
                    icp_score=res.fit_score,
                    audit_summary=f"{tender_id}: {res.eligibility_summary}",
                    origin=origin,
                    status="qualified",
                )
            )
            checklist_md = "\n".join(f"- [ ] {step}" for step in res.action_checklist)
            self.db.add(
                ApprovalItem(
                    pillar="pillar4_outbound",
                    entity_id=entity_id,
                    source_ref=f"gem:{tender_id}",
                    platform="gem_portal",
                    channel_label=f"GeM Tender · {dept}",
                    source_url=str(row.get("url", "")),
                    title=f"GeM Bid Review: {title}",
                    context_preview=f"Tender ID: {tender_id} | Deadline: {deadline}\n{res.eligibility_summary}",
                    draft_text=f"Bid Action Checklist for {tender_id}:\n{checklist_md}",
                    intent_score=res.fit_score,
                    safety_flags_json=["gem_portal", "bid_no_bid"],
                    status="pending",
                    origin=origin,
                    ai_mode=ai_mode,
                    send_mode="not_sent",
                )
            )
        self.db.commit()
        return alerts
