"""Pillar 1 Job-Fit Scorer & Proposal Drafter backed by HelperRunner and WorkflowEngine."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.workflow.engine import WorkflowEngine
from pillar1_listings.interfaces import JobListing, JobScorerInterface, ProposalDraft


class ListingScorer(JobScorerInterface):
    """Scores freelance marketplace listings (1-10) and queues AMC-aware proposals into unified Inbox."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def score_and_draft(
        self,
        listing: JobListing,
        *,
        entity_id: str = "humble_solutions",
        queue_for_approval: bool = True,
    ) -> ProposalDraft:
        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        job_payload = {
            "title": listing.title,
            "body": listing.description,
            "platform": listing.platform,
            "budget": listing.budget_label,
            "region": listing.client_region,
        }
        scored, _, sw = runner.run_with_meta("lead_checker_jobs", job_payload, prefer_real=prefer_real)
        fit_score = int(scored["score"])
        matched_service = str(scored.get("matched_service", "none"))

        written, ai_mode, ww = runner.run_with_meta(
            "bid_writer",
            {**job_payload, "matched_service": matched_service},
            prefer_real=prefer_real,
        )
        cover_letter = str(written["proposal_text"])
        amc_angle = "Include optional 30-day warranty transitioning into monthly Tech AMC."

        proposal = ProposalDraft(
            job_external_id=listing.external_id,
            fit_score=fit_score,
            matched_service=matched_service,
            cover_letter=cover_letter,
            amc_upsell_angle=amc_angle,
        )
        if queue_for_approval and fit_score >= 7:
            eng = WorkflowEngine(self.db, entity_id)
            find, _ = eng.ingest_find(
                pillar="jobs",
                platform=listing.platform,
                external_id=listing.external_id,
                url=listing.url,
                title=listing.title[:510],
                body=f"{listing.description[:900]}\n\nAMC Upsell Angle: {amc_angle}",
                origin=listing.origin or "manual",
            )
            opp = eng.score_find(
                find,
                score=fit_score,
                reasons=list(scored.get("reasons", [])),
                matched_service=matched_service,
                region=listing.client_region or "global",
                tier_signals=list(scored.get("tier_signals", [])),
            )
            warnings = sw + ww
            draft = eng.save_draft(
                opp,
                kind="bid",
                text=cover_letter,
                ai_mode=ai_mode,
                checks_passed={"warnings": warnings} if warnings else {},
            )
            eng.push_to_inbox(
                opp,
                draft,
                source_ref=f"{listing.platform}:{listing.external_id}",
                channel_label=listing.channel_label or f"{listing.platform.replace('_', ' ').title()} ({listing.budget_label or 'Proposal'})",
                safety_flags=["proposal_draft", "copy_only_platform"],
                workflow_name="jobs_find_check",
            )
            self.db.commit()
        return proposal
