"""Pillar 5 Govt Tenders (GeM Portal) Evaluator routed via HelperRunner and WorkflowEngine."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import OutboundLead
from core.workflow.engine import WorkflowEngine
from pillars.outbound.interfaces import GeMTenderAlert


class GeMMonitor:
    """Scores GeM Portal tenders (1-10) via tender_reader helper and queues bid checklists."""

    def __init__(self, db: Session, force_llm_mode: str | None = None) -> None:
        self.db = db
        self.force_llm_mode = force_llm_mode

    def evaluate_tenders(
        self,
        tenders: list[dict[str, str]],
        *,
        entity_id: str = "assignxperts",
        min_score: int = 7,
    ) -> list[GeMTenderAlert]:
        runner = HelperRunner(self.db, entity_id)
        prefer_real = self.force_llm_mode != "mock"
        eng = WorkflowEngine(self.db, entity_id)
        alerts: list[GeMTenderAlert] = []

        for row in tenders:
            tender_id = str(row.get("tender_id") or row.get("bid_number") or "GEM-TENDER")
            title = str(row.get("title", ""))
            dept = str(row.get("department", "Public Sector"))
            deadline = str(row.get("deadline", "TBD"))
            scope = str(row.get("scope", title))

            res, ai_mode = runner.run(
                "tender_reader",
                {"bid_number": tender_id, "title": f"{title} {scope}", "deadline": deadline},
                prefer_real=prefer_real,
            )
            score = int(res["score"])
            origin = str(row.get("origin") or "manual")

            if score < min_score:
                continue

            checks = list(res.get("checks", []))
            elig_summary = f"Tender check ({score}/10) for '{title}': decision={res.get('decision', 'bid')}."
            alert = GeMTenderAlert(
                tender_id=tender_id,
                title=title,
                department=dept,
                deadline=deadline,
                eligibility_summary=elig_summary,
                fit_score=score,
            )
            alerts.append(alert)

            self.db.add(
                OutboundLead(
                    entity_id=entity_id,
                    track="gem_portal",
                    company_name=dept,
                    region="IN",
                    icp_score=score,
                    audit_summary=f"{tender_id}: {elig_summary}",
                    origin=origin,
                    status="qualified",
                )
            )
            checklist_md = "\n".join(
                f"- [{'PASS' if c.get('passed') else 'FAIL'}] {c.get('rule', 'Verify eligibility')} (p.{c.get('source_page', 1)})"
                for c in (checks or [{"rule": "Verify EMD exemption / MSME status", "passed": True, "source_page": 1}])
            )
            find, _ = eng.ingest_find(
                pillar="tenders",
                platform="gem_portal",
                external_id=tender_id,
                url=str(row.get("url", "")),
                title=f"GeM Bid Review: {title}",
                body=f"Tender ID: {tender_id} | Deadline: {deadline}\n{elig_summary}",
                origin=origin if origin in ("live", "sample", "manual", "import") else "manual",
            )
            opp = eng.score_find(
                find,
                score=score,
                reasons=[elig_summary],
                matched_service="gem_contracts",
                region="IN",
            )
            draft = eng.save_draft(
                opp,
                kind="checklist",
                text=f"Bid Action Checklist for {tender_id} (Deadline: {deadline}):\n{checklist_md}",
                ai_mode=ai_mode,
            )
            eng.push_to_inbox(
                opp,
                draft,
                source_ref=f"gem:{tender_id}",
                channel_label=f"GeM Tender · {dept}",
                safety_flags=["gem_portal", "bid_no_bid"],
                workflow_name="tenders_find_read",
            )
        self.db.commit()
        return alerts
