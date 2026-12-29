"""Pillar 4 Sequence & Cold Call Brief Studio (AssignXperts / AssignX & Offline 20% Partner)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.db.models import ApprovalItem
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import OutboundCopyResult
from pillar4_outbound.interfaces import (
    ColdCallBrief,
    EmailSequence,
    OutboundWriterInterface,
    ProspectProfile,
)


class OutboundSequenceStudio(OutboundWriterInterface):
    """Generates personalized cold email sequences and 60s cold call briefs via Claude."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def _generate_pack(self, prospect: ProspectProfile) -> tuple[OutboundCopyResult, str]:
        entity_ctx = self.kb.build_prompt_context(prospect.entity_id, include_case_studies=True)
        exec_res = self.router.run(
            tier="craft_nuance",
            task_name="outbound_email_sequence",
            pillar="pillar4_outbound",
            entity_id=prospect.entity_id,
            system_prompt=(
                "Write concise, non-generic B2B cold emails (< 110 words per step) and a scannable "
                "60-second cold call brief grounded in prospect signals."
            ),
            user_prompt=(
                f"{entity_ctx}\n\n"
                f"COMPANY: {prospect.company_name}\n"
                f"CONTACT: {prospect.contact_name} ({prospect.contact_role})\n"
                f"REGION: {prospect.region}\n"
                f"TRACK: {prospect.track}\n"
                f"TRIGGERS: {', '.join(prospect.trigger_signals)}"
            ),
            schema=OutboundCopyResult,
        )
        ai_mode = "practice" if exec_res.meta.provider == "mock" else "real"
        return exec_res.parsed, ai_mode

    def build_sequence_and_brief(
        self,
        prospect: ProspectProfile,
        queue_for_approval: bool = True,
    ) -> tuple[EmailSequence, ColdCallBrief]:
        """Generate email sequence + cold call brief in a single Claude call."""
        pack, ai_mode = self._generate_pack(prospect)
        subjects = pack.subject_lines or [f"Quick workflow question for {prospect.company_name}"]
        seq = EmailSequence(prospect=prospect, subject_lines=subjects, steps=pack.email_steps)
        if queue_for_approval:
            rendered = "\n\n".join(
                f"Step {i + 1} | Subject: {subjects[min(i, len(subjects) - 1)]}\n{step}"
                for i, step in enumerate(pack.email_steps)
            )
            self.db.add(
                ApprovalItem(
                    pillar="pillar4_outbound",
                    entity_id=prospect.entity_id,
                    source_ref=f"outbound:{prospect.track}",
                    platform="email",
                    channel_label=f"{prospect.track} ({prospect.region})",
                    source_url=prospect.website,
                    title=f"Outbound Sequence: {prospect.company_name}",
                    context_preview=f"Contact: {prospect.contact_name} <{prospect.contact_email}>\nTriggers: {', '.join(prospect.trigger_signals)}",
                    draft_text=rendered,
                    intent_score=max(1, min(10, prospect.icp_score or 8)),
                    safety_flags_json=["outbound_sequence", prospect.track],
                    status="pending",
                    origin="live" if prospect.website.startswith("http") else "manual",
                    ai_mode=ai_mode,
                    send_mode="not_sent",
                )
            )
            self.db.commit()
        brief = ColdCallBrief(
            prospect=prospect,
            opener=pack.call_opener,
            diagnostic_questions=pack.diagnostic_questions,
            likely_objections=pack.likely_objections,
        )
        return seq, brief

    def build_sequence(self, prospect: ProspectProfile, queue_for_approval: bool = True) -> EmailSequence:
        seq, _brief = self.build_sequence_and_brief(prospect, queue_for_approval=queue_for_approval)
        return seq

    def build_call_brief(self, prospect: ProspectProfile) -> ColdCallBrief:
        pack, _ai_mode = self._generate_pack(prospect)
        return ColdCallBrief(
            prospect=prospect,
            opener=pack.call_opener,
            diagnostic_questions=pack.diagnostic_questions,
            likely_objections=pack.likely_objections,
        )
