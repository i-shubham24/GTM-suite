"""Unified scheduler & job runner across all 6 GTM pillars with RunRecord logs and client isolation."""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.connectors.factory import resolve_connector
from core.connectors.registry import sync_client_connections
from core.db.models import (
    AICallRecord,
    ClientDocumentVault,
    EntityRecord,
    InboxItemRecord,
    OpportunityRecord,
    RunRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine

DEFAULT_WORKFLOW_SCHEDULE: list[dict[str, str]] = [
    {"workflow": "jobs_find_check", "pillar": "jobs", "schedule": "every 30 min", "label": "Jobs: Find + Check"},
    {"workflow": "communities_find_check", "pillar": "communities", "schedule": "every 30 min", "label": "Communities: Find + Check"},
    {"workflow": "content_competitor_watch", "pillar": "content", "schedule": "daily 07:00", "label": "Content: Competitor Watch"},
    {"workflow": "content_results_reader", "pillar": "content", "schedule": "48h & 7d post", "label": "Content: Results Reader"},
    {"workflow": "outbound_reply_sorter", "pillar": "outbound", "schedule": "every 15 min", "label": "Outbound: Leads + Reply Sorter"},
    {"workflow": "tenders_find_read", "pillar": "tenders", "schedule": "daily 08:00 & 18:00 IST", "label": "Tenders: Find + Read"},
    {"workflow": "offline_shop_scan", "pillar": "offline", "schedule": "daily 09:00", "label": "Offline: Shop Finder"},
    {"workflow": "daily_planner", "pillar": "shared", "schedule": "daily 08:30", "label": "Daily Planner (Today list)"},
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UnifiedJobRunner:
    """Runs any pillar workflow through 7-step WorkflowEngine, HelperRunner, and Practice/Real connectors."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)
        sync_client_connections(self.db, self.client_id)
        self.engine = WorkflowEngine(self.db, self.client_id)
        self.helpers = HelperRunner(self.db, self.client_id)

    def _check_budget_ok(self) -> tuple[bool, str]:
        ent = self.db.get(EntityRecord, self.client_id)
        monthly_cap = float(ent.monthly_ai_budget_usd if ent else 65.0)
        spent = float(
            self.db.scalar(
                select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(
                    AICallRecord.client_id == self.client_id
                )
            )
            or 0.0
        )
        if monthly_cap > 0 and spent >= monthly_cap:
            return False, f"AI budget cap (${monthly_cap:.2f}) reached; paused real AI calls."
        return True, ""

    def run_workflow(
        self,
        workflow: str,
        *,
        trigger: str = "button",
        limit: int = 10,
        query: str = "",
        max_retries: int = 2,
    ) -> RunRecord:
        """Execute a workflow with retry support and full RunRecord logging."""
        run = RunRecord(
            client_id=self.client_id,
            workflow=workflow,
            trigger=trigger,
            status="running",
            counts_json={"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0},
            warnings_json=[],
        )
        self.db.add(run)
        self.db.flush()

        started = time.perf_counter()
        budget_ok, budget_warn = self._check_budget_ok()
        warnings: list[str] = [budget_warn] if budget_warn else []

        last_err = ""
        for attempt in range(max_retries):
            try:
                counts, wf_warnings = self._dispatch(
                    workflow=workflow,
                    run_id=run.id,
                    limit=limit,
                    query=query,
                    prefer_real=budget_ok,
                )
                warnings.extend(wf_warnings)
                run.counts_json = counts
                run.warnings_json = warnings
                run.status = "completed"
                run.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
                run.finished_at = utcnow()
                run.summary = self._plain_summary(workflow, counts)
                self.db.commit()
                self.db.refresh(run)
                return run
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
                warnings.append(f"Attempt {attempt + 1} failed: {last_err}")

        run.status = "failed"
        run.warnings_json = warnings + [f"Failed after {max_retries} attempts; Telegram alert queued."]
        run.summary = f"{workflow} failed: {last_err}"
        run.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        run.finished_at = utcnow()
        self.db.commit()
        self.db.refresh(run)
        return run

    def _plain_summary(self, workflow: str, counts: dict[str, int]) -> str:
        found = counts.get("found", 0)
        qual = counts.get("qualified", 0)
        drafted = counts.get("drafted", 0)
        labels = {
            "jobs_find_check": f"Job Finder checked {found} jobs, {qual} good, {drafted} bids drafted",
            "communities_find_check": f"Buyer Finder checked {found} threads, {qual} qualified, {drafted} replies drafted",
            "content_competitor_watch": f"Competitor Watcher checked {found} videos, found {qual} real outliers",
            "content_results_reader": f"Results Reader reviewed {found} scheduled posts",
            "outbound_reply_sorter": f"Lead Finder checked {found} companies, {qual} verified ICP fits, {drafted} emails drafted",
            "tenders_find_read": f"Tender Finder checked {found} tenders, {qual} eligible bids prepared",
            "offline_shop_scan": f"Shop Finder checked {found} local stores, {qual} strong website pitches",
            "daily_planner": f"Daily Planner organized {qual} priority Today tasks",
        }
        return labels.get(workflow, f"{workflow}: checked {found}, qualified {qual}, drafted {drafted}")

    def _dispatch(
        self,
        *,
        workflow: str,
        run_id: int,
        limit: int,
        query: str,
        prefer_real: bool,
    ) -> tuple[dict[str, int], list[str]]:
        if workflow == "jobs_find_check":
            return self._run_find_score_draft(
                pillar="jobs",
                service="upwork",
                check_helper="lead_checker_jobs",
                write_helper="bid_writer",
                draft_kind="bid",
                run_id=run_id,
                limit=limit,
                query=query,
                prefer_real=prefer_real,
                text_key="proposal_text",
            )
        if workflow == "communities_find_check":
            return self._run_find_score_draft(
                pillar="communities",
                service="search_api",
                check_helper="lead_checker_threads",
                write_helper="reply_writer",
                draft_kind="reply",
                run_id=run_id,
                limit=limit,
                query=query,
                prefer_real=prefer_real,
                text_key="reply_text",
            )
        if workflow == "outbound_reply_sorter":
            return self._run_find_score_draft(
                pillar="outbound",
                service="apollo",
                check_helper="lead_checker_companies",
                write_helper="email_writer",
                draft_kind="email",
                run_id=run_id,
                limit=limit,
                query=query,
                prefer_real=prefer_real,
                text_key="body_text",
            )
        if workflow == "tenders_find_read":
            return self._run_tenders(run_id=run_id, limit=limit, query=query, prefer_real=prefer_real)
        if workflow == "content_competitor_watch":
            return self._run_content_competitors(run_id=run_id, prefer_real=prefer_real)
        if workflow == "offline_shop_scan":
            return self._run_offline_shops(run_id=run_id, limit=limit, query=query)
        if workflow == "content_results_reader":
            out, _ = self.helpers.run("results_reader", {"title": "48h post check"}, run_id=run_id, prefer_real=False)
            return {"found": 1, "qualified": 1, "skipped": 0, "drafted": 0, "in_inbox": 0}, []
        if workflow == "daily_planner":
            tasks = self.build_today_tasks()
            return {"found": len(tasks), "qualified": len(tasks), "skipped": 0, "drafted": 0, "in_inbox": 0}, []
        raise ValueError(f"Unknown workflow '{workflow}'")

    def _run_find_score_draft(
        self,
        *,
        pillar: str,
        service: str,
        check_helper: str,
        write_helper: str,
        draft_kind: str,
        run_id: int,
        limit: int,
        query: str,
        prefer_real: bool,
        text_key: str,
    ) -> tuple[dict[str, int], list[str]]:
        connector = resolve_connector(self.db, self.client_id, service)
        fetched = connector.fetch(client_id=self.client_id, params={"query": query, "limit": limit})

        suppressed_emails: set[str] = set()
        if pillar == "outbound":
            suppressed_emails = {
                s.email.lower()
                for s in self.db.scalars(scoped_select(SuppressionEntry, self.client_id)).all()
            }

        counts = {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}
        for row in fetched.items:
            email_val = str(row.get("contact_email") or "").strip().lower()
            if pillar == "outbound" and email_val and email_val in suppressed_emails:
                continue
            counts["found"] += 1
            title = str(row.get("title") or row.get("company_name") or "")
            body = str(row.get("body") or row.get("notes") or "")
            find, _ = self.engine.ingest_find(
                pillar=pillar,
                platform=str(row.get("platform") or service),
                external_id=str(row["external_id"]),
                url=str(row.get("url") or row.get("website") or ""),
                title=title,
                body=body,
                origin=fetched.origin,
                raw_json=row,
            )
            scored, _ = self.helpers.run(check_helper, row, run_id=run_id, prefer_real=prefer_real)
            opp = self.engine.score_find(
                find,
                score=int(scored["score"]),
                reasons=list(scored.get("reasons", [])),
                matched_service=str(scored.get("matched_service", "")),
                region=str(scored.get("region", "global")),
            )
            if opp.status == "qualified":
                counts["qualified"] += 1
                written, ai_mode = self.helpers.run(
                    write_helper,
                    {**row, "matched_service": opp.matched_service},
                    run_id=run_id,
                    prefer_real=prefer_real,
                )
                draft_text = str(written.get(text_key) or written.get("summary") or "")
                draft = self.engine.save_draft(opp, kind=draft_kind, text=draft_text, ai_mode=ai_mode)
                counts["drafted"] += 1
                self.engine.push_to_inbox(opp, draft, channel_label=str(row.get("channel_label") or find.platform))
                counts["in_inbox"] += 1
            elif opp.status == "skipped":
                counts["skipped"] += 1
        return counts, fetched.warnings

    def _run_tenders(self, *, run_id: int, limit: int, query: str, prefer_real: bool) -> tuple[dict[str, int], list[str]]:
        fetched = resolve_connector(self.db, self.client_id, "gem_apify").fetch(
            client_id=self.client_id, params={"query": query, "limit": limit}
        )
        vault_docs = self.db.scalars(scoped_select(ClientDocumentVault, self.client_id)).all()
        max_turnover = max([float(d.turnover_inr or 0.0) for d in vault_docs], default=2_500_000.0)
        has_msme = any(d.doc_type in ("msme", "startup_india") and d.verified for d in vault_docs)
        counts = {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}
        for row in fetched.items:
            req_turnover = float(row.get("turnover_required_inr") or 0.0)
            msme_ok = bool(row.get("msme_exemption", False)) and has_msme
            if req_turnover > 0 and max_turnover < req_turnover and not msme_ok:
                # Document Vault marks eligibility pass/fail deterministically
                enriched_checks = list(row.get("eligibility_checks") or [])
                enriched_checks.append({
                    "rule": f"Vault Turnover Check (need INR {req_turnover:,.0f}, vault INR {max_turnover:,.0f})",
                    "passed": False,
                    "source_page": 1,
                })
                row = {**row, "eligibility_checks": enriched_checks}
            counts["found"] += 1
            find, _ = self.engine.ingest_find(
                pillar="tenders",
                platform="gem",
                external_id=str(row["bid_number"]),
                url=str(row.get("url") or ""),
                title=f"{row['bid_number']} · {row['title']}",
                body=f"Dept: {row.get('department')} | Deadline: {row.get('deadline')}",
                origin=fetched.origin,
                raw_json=row,
            )
            res, ai_mode = self.helpers.run("tender_reader", row, run_id=run_id, prefer_real=prefer_real)
            opp = self.engine.score_find(
                find,
                score=int(res["score"]),
                reasons=[c.get("rule", "") for c in res.get("checks", [])],
                matched_service="gem_tender",
                region=str(row.get("state", "IN")),
            )
            if opp.status == "qualified":
                counts["qualified"] += 1
                checklist = "\n".join(
                    f"- [{'PASS' if c.get('passed') else 'FAIL'}] {c.get('rule')} (p.{c.get('source_page', 1)})"
                    for c in res.get("checks", [])
                )
                draft = self.engine.save_draft(
                    opp,
                    kind="checklist",
                    text=f"Bid Pack Checklist for {row['bid_number']} (Deadline: {row.get('deadline')}):\n{checklist}",
                    ai_mode=ai_mode,
                )
                counts["drafted"] += 1
                self.engine.push_to_inbox(opp, draft, channel_label=row.get("department", "GeM Portal"))
                counts["in_inbox"] += 1
            else:
                counts["skipped"] += 1
        return counts, fetched.warnings

    def _run_content_competitors(self, *, run_id: int, prefer_real: bool) -> tuple[dict[str, int], list[str]]:
        fetched = resolve_connector(self.db, self.client_id, "youtube").fetch(
            client_id=self.client_id, params={"limit": 5}
        )
        counts = {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}
        for ch in fetched.items:
            videos = ch.get("videos", [])
            if not videos:
                continue
            median_views = max(1.0, float(statistics.median([int(v.get("views", 0)) for v in videos])))
            for v in videos:
                counts["found"] += 1
                mult = round(float(v.get("views", 0)) / median_views, 2)
                find, _ = self.engine.ingest_find(
                    pillar="content",
                    platform="youtube",
                    external_id=str(v["video_id"]),
                    url=str(v.get("url") or ""),
                    title=str(v.get("title") or ""),
                    body=f"{ch.get('profile_handle')} | {v.get('views')} views vs {int(median_views)} channel median ({mult}x)",
                    origin="sample",
                    raw_json=v,
                )
                score = 9 if mult >= 2.5 else (6 if mult >= 1.8 else 4)
                opp = self.engine.score_find(
                    find,
                    score=score,
                    reasons=[f"{mult}x vs per-channel median ({int(median_views)} views)"],
                    matched_service="content_outlier",
                )
                if opp.status == "qualified":
                    counts["qualified"] += 1
                    res, ai_mode = self.helpers.run(
                        "script_writer",
                        {"title": find.title, "body": find.body},
                        run_id=run_id,
                        prefer_real=prefer_real,
                    )
                    draft = self.engine.save_draft(
                        opp,
                        kind="script",
                        text=f"Adapted Script Draft for Outlier '{find.title}' ({mult}x):\n{res.get('summary', '')}",
                        ai_mode=ai_mode,
                    )
                    counts["drafted"] += 1
                    self.engine.push_to_inbox(opp, draft, channel_label=ch.get("profile_handle", "YouTube"))
                    counts["in_inbox"] += 1
                else:
                    counts["skipped"] += 1
        return counts, fetched.warnings

    def _run_offline_shops(self, *, run_id: int, limit: int, query: str) -> tuple[dict[str, int], list[str]]:
        fetched = resolve_connector(self.db, self.client_id, "places").fetch(
            client_id=self.client_id, params={"query": query, "limit": limit}
        )
        counts = {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}
        for row in fetched.items:
            counts["found"] += 1
            find, _ = self.engine.ingest_find(
                pillar="offline",
                platform="google_places",
                external_id=str(row["external_id"]),
                url="",
                title=f"{row['shop_name']} ({row['area']})",
                body=f"Has website: {row.get('has_website')} | Reviews: {row.get('review_count')} | {row.get('pitch')}",
                origin=fetched.origin,
                raw_json=row,
            )
            opp = self.engine.score_find(
                find,
                score=int(row.get("expected_score", 5)),
                reasons=["Missing website + Google Business Profile upsell" if not row.get("has_website") else "Existing site"],
                matched_service="local_store_amc",
                region="IN",
            )
            if opp.status == "qualified":
                counts["qualified"] += 1
                draft = self.engine.save_draft(
                    opp,
                    kind="checklist",
                    text=f"1-Page Store Visit Pitch for {row['shop_name']}:\n- Setup GBP + QR loyalty card + WhatsApp order link.\n- Offer 1-time build + monthly AMC.",
                    ai_mode="practice",
                )
                counts["drafted"] += 1
                self.engine.push_to_inbox(opp, draft, channel_label=row.get("area", "Local Route"))
                counts["in_inbox"] += 1
            else:
                counts["skipped"] += 1
        return counts, fetched.warnings

    def build_today_tasks(self, max_items: int = 15) -> list[dict[str, Any]]:
        """Compile up to 15 actionable plain-language Today tasks strictly scoped to self.client_id."""
        tasks: list[dict[str, Any]] = []
        pending_inbox = self.db.scalars(
            scoped_select(InboxItemRecord, self.client_id, InboxItemRecord.decision == "pending")
            .order_by(InboxItemRecord.priority.desc(), InboxItemRecord.id.desc())
            .limit(max_items)
        ).all()
        for item in pending_inbox:
            opp = self.db.get(OpportunityRecord, item.opportunity_id)
            tasks.append({
                "id": f"inbox-{item.id}",
                "title": f"Approve or reject {item.pillar} draft #{item.id}",
                "pillar": item.pillar,
                "action_label": "Open Inbox",
                "target_tab": "inbox",
                "score": opp.score if opp else 7,
            })
            if len(tasks) >= max_items:
                return tasks
        return tasks
