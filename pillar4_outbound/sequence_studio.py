"""Pillar 4 Sequence & Cold Call Brief Studio routed via HelperRunner and WorkflowEngine."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.workflow.engine import WorkflowEngine
from pillar4_outbound.interfaces import (
    ColdCallBrief,
    EmailSequence,
    OutboundWriterInterface,
    ProspectProfile,
)


class OutboundSequenceStudio(OutboundWriterInterface):
    """Generates personalized cold email sequences and 60s call briefs into unified Inbox."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def _generate_pack(self, prospect: ProspectProfile) -> tuple[dict, dict, str]:
        runner = HelperRunner(self.db, prospect.entity_id)
        prefer_real = self.force_llm_mode != "mock"
        payload = {
            "company_name": prospect.company_name,
            "contact_name": prospect.contact_name,
            "notes": ", ".join(prospect.trigger_signals) or "Workflow handoff automation",
            "region": prospect.region,
            "track": prospect.track,
        }
        email_res, ai_mode = runner.run("email_writer", payload, prefer_real=prefer_real)
        call_res, _ = runner.run("call_prep", payload, prefer_real=prefer_real)
        return email_res, call_res, ai_mode

    def build_sequence_and_brief(
        self,
        prospect: ProspectProfile,
        queue_for_approval: bool = True,
    ) -> tuple[EmailSequence, ColdCallBrief]:
        email_res, call_res, ai_mode = self._generate_pack(prospect)
        subjects = [str(email_res.get("subject") or f"Quick question for {prospect.company_name}")]
        steps = [
            str(email_res.get("body_text") or ""),
            f"Quick follow-up on {prospect.company_name}'s workflow handoffs. Happy to send a tailored 3-bullet review. Reply STOP to opt out.",
        ]
        seq = EmailSequence(prospect=prospect, subject_lines=subjects, steps=steps)

        if queue_for_approval:
            rendered = "\n\n".join(
                f"Step {i + 1} | Subject: {subjects[min(i, len(subjects) - 1)]}\n{step}"
                for i, step in enumerate(steps)
            )
            eng = WorkflowEngine(self.db, prospect.entity_id)
            find, _ = eng.ingest_find(
                pillar="outbound",
                platform="email",
                external_id=f"out-{abs(hash((prospect.entity_id, prospect.company_name, prospect.contact_email))) % 10_000_000}",
                url=prospect.website,
                title=f"Outbound Sequence: {prospect.company_name}",
                body=f"Contact: {prospect.contact_name} <{prospect.contact_email}>\nTriggers: {', '.join(prospect.trigger_signals)}",
                origin="live" if prospect.website.startswith("http") else "manual",
            )
            opp = eng.score_find(
                find,
                score=max(7, min(10, prospect.icp_score or 8)),
                reasons=list(prospect.trigger_signals) or ["Qualified outbound prospect"],
                matched_service="assignx_saas" if "assign" in prospect.entity_id else "tech_outsourcing",
                region=prospect.region or "US",
            )
            draft = eng.save_draft(opp, kind="email", text=rendered, ai_mode=ai_mode)
            eng.push_to_inbox(
                opp,
                draft,
                source_ref=f"outbound:{prospect.track}",
                channel_label=prospect.contact_email or f"{prospect.track} ({prospect.region})",
                safety_flags=["outbound_sequence", prospect.track],
                workflow_name="outbound_lead_find",
            )
            self.db.commit()

        brand = "AssignXperts (AssignX)" if "assign" in prospect.entity_id else "Humble Solutions"
        brief = ColdCallBrief(
            prospect=prospect,
            opener=f"Hi, reaching out from {brand} regarding {call_res.get('summary', prospect.company_name)}. Quick 20-second question about your workflow handoffs.",
            diagnostic_questions=[
                "How are recurring cross-team tasks tracked and escalated when SLAs slip?",
                "What breaks first when weekly volume spikes?",
            ],
            likely_objections={"We already use spreadsheets/Slack": "We keep structured ownership and SLA nudges on top without slowing teams down."},
        )
        return seq, brief

    def build_sequence(
        self,
        prospect: ProspectProfile,
        queue_for_approval: bool = True,
    ) -> EmailSequence:
        seq, _ = self.build_sequence_and_brief(prospect, queue_for_approval=queue_for_approval)
        return seq

    def build_call_brief(self, prospect: ProspectProfile) -> ColdCallBrief:
        _, brief = self.build_sequence_and_brief(prospect, queue_for_approval=False)
        return brief
