"""Pillar 4 Prospect Enricher & ICP Scorer backed by HelperRunner and Gate 1 Dedup."""

from __future__ import annotations

import re

import httpx
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import OutboundLead
from core.workflow.gates import evaluate_lead_gates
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
    """Scores prospects (1-10) via HelperRunner, runs Gate 1 dedup, and persists qualified leads."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def enrich_and_score(
        self,
        raw_prospects: list[dict],
        *,
        entity_id: str = "assignxperts",
        fetch_live_sites: bool = False,
        min_score: int = 7,
    ) -> list[ProspectProfile]:
        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        enriched: list[ProspectProfile] = []

        for raw in raw_prospects:
            company = str(raw.get("company_name", "")).strip()
            website = str(raw.get("website", "")).strip()
            track = str(raw.get("track", "cold_email"))
            email = str(raw.get("contact_email", "")).strip()
            site_text = _fetch_site_snippet(website) if (fetch_live_sites and website) else ""

            res, _ = runner.run(
                "lead_checker_companies",
                {
                    "company_name": company,
                    "website": website,
                    "notes": str(raw.get("notes", "")),
                    "site_snippet": site_text,
                    "region": str(raw.get("region", "US")),
                },
                prefer_real=prefer_real,
            )
            score = int(res["score"])
            reasons = list(res.get("reasons", []))
            gate = evaluate_lead_gates(
                self.db,
                client_id=entity_id,
                title=company,
                body=str(raw.get("notes", "")),
                score=score,
                email=email,
                website_url=website,
                company_name=company,
            )

            profile = ProspectProfile(
                entity_id=entity_id,
                track=track,  # type: ignore[arg-type]
                company_name=company,
                website=website,
                region=str(raw.get("region", "US")),
                contact_name=str(raw.get("contact_name", "")),
                contact_role=str(raw.get("contact_role", "")),
                contact_email=email,
                trigger_signals=reasons[:3],
                icp_score=score,
            )

            should_keep = score >= min_score and not gate.dedup_matched
            status = "qualified" if should_keep else "filtered_out"
            origin = str(raw.get("origin") or ("live" if fetch_live_sites else "manual"))
            self.db.add(
                OutboundLead(
                    entity_id=entity_id,
                    track=profile.track,
                    company_name=profile.company_name,
                    contact_name=profile.contact_name,
                    contact_email=profile.contact_email,
                    region=profile.region,
                    icp_score=score,
                    audit_summary="; ".join(reasons) + (f" ({gate.dedup_audit_note})" if gate.dedup_audit_note else ""),
                    origin=origin,
                    status=status,
                )
            )
            if should_keep:
                enriched.append(profile)

        self.db.commit()
        return enriched
