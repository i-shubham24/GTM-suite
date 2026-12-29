"""Pillar 1 Job-Fit Scorer & Proposal Drafter (Upwork, Fiverr, Freelancer, Toptal)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.db.models import ApprovalItem
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import JobFitDraftResult
from pillar1_listings.interfaces import JobListing, JobScorerInterface, ProposalDraft


class ListingScorer(JobScorerInterface):
    """Scores freelance marketplace listings (1-10) and drafts AMC-aware proposals into Approval Desk."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def score_and_draft(
        self,
        listing: JobListing,
        *,
        entity_id: str = "humble_solutions",
        queue_for_approval: bool = True,
    ) -> ProposalDraft:
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=True)
        exec_res = self.router.run(
            tier="craft_nuance",
            task_name="platform_proposal_draft",
            pillar="pillar1_listings",
            entity_id=entity_id,
            system_prompt=(
                "Score freelance marketplace listing fit (1-10) and write a concise, diagnostic proposal "
                "with an optional post-launch Tech AMC / growth retainer angle."
            ),
            user_prompt=(
                f"{entity_ctx}\n\n"
                f"PLATFORM: {listing.platform}\n"
                f"JOB_TITLE: {listing.title}\n"
                f"BUDGET: {listing.budget_label}\n"
                f"REGION: {listing.client_region}\n"
                f"DESCRIPTION: {listing.description[:2500]}"
            ),
            schema=JobFitDraftResult,
        )
        res = exec_res.parsed
        ai_mode = "practice" if exec_res.meta.provider == "mock" else "real"

        proposal = ProposalDraft(
            job_external_id=listing.external_id,
            fit_score=res.fit_score,
            matched_service=res.matched_service,
            cover_letter=res.cover_letter,
            amc_upsell_angle=res.amc_upsell_angle,
        )
        if queue_for_approval and res.fit_score >= 7:
            self.db.add(
                ApprovalItem(
                    pillar="pillar1_listings",
                    entity_id=entity_id,
                    source_ref=f"{listing.platform}:{listing.external_id}",
                    platform=listing.platform,
                    channel_label=listing.channel_label or f"{listing.platform.replace('_', ' ').title()} ({listing.budget_label or 'Proposal'})",
                    source_url=listing.url,
                    title=listing.title[:510],
                    context_preview=f"{listing.description[:900]}\n\nAMC Upsell Angle: {res.amc_upsell_angle}",
                    draft_text=res.cover_letter,
                    intent_score=res.fit_score,
                    safety_flags_json=["proposal_draft", "copy_only_platform"],
                    status="pending",
                    origin=listing.origin or "manual",
                    ai_mode=ai_mode,
                    send_mode="not_sent",
                )
            )
            self.db.commit()
        return proposal
