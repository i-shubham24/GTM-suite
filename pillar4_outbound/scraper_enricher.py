"""Pillar 4 Prospect Enricher & ICP Scorer for AssignXperts (AssignX) & Agency Partners."""

from __future__ import annotations

import re

import httpx
from sqlalchemy.orm import Session

from core.db.models import OutboundLead
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import OutboundEnrichResult
from core.skills import load_skill
from pillar4_outbound.interfaces import OutboundEnricherInterface, ProspectProfile


def _fetch_site_snippet(url: str) -> str:
    if not url.startswith("http"):
        return ""
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "AssignXpertsAuditor/0.1"})
            resp.raise_for_status()
            text = re.sub(r"<[^>]+>", " ", resp.text)
            return re.sub(r"\s+", " ", text)[:1500]
    except Exception:
        return ""


class OutboundEnricher(OutboundEnricherInterface):
    """Scores prospects (1-10) via Gemini Flash and persists qualified leads into `outbound_leads`."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.kb = KnowledgeBase()
        self.router = LLMRouter(db=db, force_mode=force_llm_mode)

    def enrich_and_score(
        self,
        raw_prospects: list[dict],
        *,
        entity_id: str = "assignxperts",
        fetch_live_sites: bool = False,
        min_score: int = 7,
    ) -> list[ProspectProfile]:
        entity_ctx = self.kb.build_prompt_context(entity_id, include_case_studies=True)
        skill = load_skill("assignx_site_auditor")
        enriched: list[ProspectProfile] = []

        for raw in raw_prospects:
            company = str(raw.get("company_name", "")).strip()
            website = str(raw.get("website", "")).strip()
            track = str(raw.get("track", "cold_email"))
            site_text = _fetch_site_snippet(website) if (fetch_live_sites and website) else ""

            res = self.router.run(
                tier="triage_fast",
                task_name="lead_enrichment",
                pillar="pillar4_outbound",
                entity_id=entity_id,
                system_prompt=skill or "Audit prospect fit against ICP on a 1-10 scale.",
                user_prompt=(
                    f"{entity_ctx}\n\n"
                    f"COMPANY: {company}\n"
                    f"WEBSITE: {website}\n"
                    f"TRACK: {track}\n"
                    f"SIGNALS: {raw.get('notes', '')}\n"
                    f"SITE_SNAPSHOT: {site_text}"
                ),
                schema=OutboundEnrichResult,
            ).parsed

            profile = ProspectProfile(
                entity_id=entity_id,
                track=track,  # type: ignore[arg-type]
                company_name=company,
                website=website,
                region=str(raw.get("region", "US")),
                contact_name=str(raw.get("contact_name", "")),
                contact_role=str(raw.get("contact_role", "")),
                contact_email=str(raw.get("contact_email", "")),
                trigger_signals=res.trigger_signals,
                icp_score=res.icp_score,
            )

            status = "qualified" if (res.should_target and res.icp_score >= min_score) else "filtered_out"
            origin = str(raw.get("origin") or ("live" if fetch_live_sites else "manual"))
            self.db.add(
                OutboundLead(
                    entity_id=entity_id,
                    track=profile.track,
                    company_name=profile.company_name,
                    contact_name=profile.contact_name,
                    contact_email=profile.contact_email,
                    region=profile.region,
                    icp_score=res.icp_score,
                    audit_summary=res.pain_hypothesis,
                    origin=origin,
                    status=status,
                )
            )
            if status == "qualified":
                enriched.append(profile)

        self.db.commit()
        return enriched
