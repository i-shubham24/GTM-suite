"""Unified multi-pillar job runner enforcing active_pillars, 3 Lead Gates, honest counts & Run logs."""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.connectors.factory import resolve_connector
from core.connectors.registry import sync_client_connections
from core.db.models import (
    ClientDocumentVault,
    InboxItemRecord,
    OutboundLead,
    RunRecord,
    SendRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import evaluate_lead_gates
from core.workflow.pillars import get_client_active_pillars, is_pillar_active_for_client

WORKFLOW_PILLARS: dict[str, str] = {
    "jobs_find_check": "jobs",
    "communities_find_check": "communities",
    "content_competitor_watch": "content",
    "content_results_reader": "content",
    "outbound_lead_find": "outbound",
    "outbound_reply_sorter": "outbound",
    "tenders_find_read": "tenders",
    "offline_shop_scan": "offline",
    "inbound_desk": "inbound",
    "daily_planner": "shared",
    # Run history only (scheduled by their own modules, not by UnifiedJobRunner.run_workflow):
    "communities_finder": "communities",
    "gmail_ingest": "shared",
    "calendar_sync": "shared",
    # Sprint 9 money jobs (core/money/scheduled.py); pausable from the kill-switch panel.
    "money_weekly_report": "shared",
    "money_followups": "shared",
    "money_commissions": "shared",
    "money_case_studies": "shared",
}
SCHEDULED_ELSEWHERE: frozenset[str] = frozenset({
    "communities_finder", "gmail_ingest", "calendar_sync", "money_weekly_report", "money_followups", "money_commissions",
})

DEFAULT_WORKFLOW_SCHEDULE: list[dict[str, Any]] = [
    {"workflow": "jobs_find_check", "pillar": "jobs", "schedule": "every 30 min", "cadence_minutes": 30, "label": "Jobs: Find + Check"},
    {"workflow": "communities_find_check", "pillar": "communities", "schedule": "every 30 min", "cadence_minutes": 30, "label": "Communities: Find + Check"},
    {"workflow": "content_competitor_watch", "pillar": "content", "schedule": "daily 07:00", "cadence_minutes": 1440, "label": "Content: Competitor Watch"},
    {"workflow": "content_results_reader", "pillar": "content", "schedule": "48h & 7d after posting (content tick)", "cadence_minutes": 720, "label": "Content: Results Reader"},
    {"workflow": "outbound_lead_find", "pillar": "outbound", "schedule": "daily 09:00", "cadence_minutes": 1440, "label": "Outbound: Find Leads"},
    {"workflow": "outbound_reply_sorter", "pillar": "outbound", "schedule": "every 15 min (mailbox) + reply webhook", "cadence_minutes": 15, "label": "Outbound: Reply Sorter"},
    {"workflow": "tenders_find_read", "pillar": "tenders", "schedule": "daily 08:00 & 18:00 IST", "cadence_minutes": 720, "label": "Tenders: Find + Read"},
    {"workflow": "offline_shop_scan", "pillar": "offline", "schedule": "daily 09:00", "cadence_minutes": 1440, "label": "Offline: Shop Finder"},
    {"workflow": "inbound_desk", "pillar": "inbound", "schedule": "real-time / 5 min", "cadence_minutes": 5, "label": "Inbound Desk: First Reply"},
    {"workflow": "daily_planner", "pillar": "shared", "schedule": "live; 08:30 digest (team tick)", "cadence_minutes": 1440, "label": "Daily Planner (Today list)"},
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UnifiedJobRunner:
    """Runs any pillar workflow through 7-step WorkflowEngine, 3 Lead Gates, HelperRunner & Connectors."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)
        sync_client_connections(self.db, self.client_id)
        self.engine = WorkflowEngine(self.db, self.client_id)
        self.helpers = HelperRunner(self.db, self.client_id)

    def run_workflow(
        self,
        workflow: str,
        *,
        trigger: str = "button",
        limit: int = 10,
        query: str = "",
        max_retries: int = 2,
    ) -> RunRecord:
        pillar = WORKFLOW_PILLARS.get(workflow)
        if pillar is None:
            raise ValueError(f"Unknown workflow '{workflow}'")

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

        # Rule 9: Only run workflows belonging to client's active_pillars
        if pillar != "shared" and not is_pillar_active_for_client(self.db, self.client_id, pillar):
            run.status = "skipped"
            run.summary = f"Skipped '{workflow}': pillar '{pillar}' is inactive for {self.client_id}."
            run.warnings_json = [run.summary]
            run.finished_at = utcnow()
            self.db.commit()
            self.db.refresh(run)
            return run

        from core.workflow.accuracy import is_workflow_paused, raise_alert

        # Kill switch: a paused workflow does not run at all.
        if is_workflow_paused(self.db, self.client_id, workflow):
            run.status = "paused"
            run.summary = f"Workflow '{workflow}' is paused for {self.client_id}; nothing was run."
            run.warnings_json = [run.summary]
            run.finished_at = utcnow()
            self.db.commit()
            self.db.refresh(run)
            return run

        started = time.perf_counter()
        within_budget, alert_90, spent_mo, cap_mo = self.helpers._monthly_budget_status()
        warnings: list[str] = []
        if alert_90 and within_budget:
            warnings.append(f"Monthly AI budget >= 90% (${spent_mo:.2f} / ${cap_mo:.2f}).")

        last_err = ""
        for attempt in range(max_retries):
            try:
                counts, wf_warnings = self._dispatch(
                    workflow=workflow,
                    run_id=run.id,
                    limit=limit,
                    query=query,
                    prefer_real=within_budget,
                )
                warnings.extend(wf_warnings)
                run.counts_json = counts
                run.warnings_json = warnings
                # Mark completed_with_warnings whenever an AI error or fallback warning occurred
                has_ai_error = any("ai error" in w.lower() for w in warnings)
                run.status = "completed_with_warnings" if has_ai_error else "completed"
                run.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
                run.finished_at = utcnow()
                run.summary = self._plain_summary(workflow, counts)
                connector_errors = [w for w in wf_warnings if " error" in w.lower() and "ai error" not in w.lower()]
                if connector_errors:
                    raise_alert(
                        self.db,
                        client_id=self.client_id,
                        kind="connector_error",
                        message=f"{workflow}: {connector_errors[0][:300]}",
                    )
                self.db.commit()
                self.db.refresh(run)
                return run
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
                warnings.append(f"Attempt {attempt + 1} failed: {last_err}")

        run.status = "failed"
        run.warnings_json = warnings + [f"Failed after {max_retries} attempts; alert sent."]
        run.summary = f"{workflow} failed: {last_err}"
        run.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        run.finished_at = utcnow()
        raise_alert(
            self.db,
            client_id=self.client_id,
            kind="run_failed",
            severity="critical",
            message=f"Run {run.id} ({workflow}) failed after {max_retries} attempts: {last_err[:300]}",
        )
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
            "content_results_reader": f"Results Reader checked {found} posted item(s)",
            "outbound_lead_find": f"Lead Finder checked {found} companies, {qual} verified ICP fits, {drafted} emails drafted",
            "outbound_reply_sorter": f"Reply Sorter checked {found} new mailbox message(s), {qual} replies to our emails",
            "tenders_find_read": f"Tender Finder checked {found} tenders, {qual} eligible bids prepared",
            "offline_shop_scan": f"Shop Finder checked {found} local stores, {qual} strong website pitches",
            "inbound_desk": f"Inbound Desk checked {found} message(s), drafted {drafted} fast replies",
            "daily_planner": f"Daily Planner organized {found} Today task(s)",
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
                workflow=workflow,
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
                workflow=workflow,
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
        if workflow == "outbound_lead_find":
            return self._run_find_score_draft(
                pillar="outbound",
                workflow=workflow,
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
        if workflow == "outbound_reply_sorter":
            from pillars.outbound.outbound_flow.mailbox_replies import poll_mailbox_replies

            polled = poll_mailbox_replies(self.db, only_client=self.client_id, prefer_real=prefer_real)
            interested = int(polled["categories"].get("interested", 0))
            return {
                "found": polled["checked"],
                "qualified": polled["matched"],
                "skipped": polled["skipped"],
                "drafted": interested,
                "in_inbox": interested,
            }, polled["warnings"]
        if workflow == "inbound_desk":
            return self._run_find_score_draft(
                pillar="inbound",
                workflow=workflow,
                service="inbound",
                check_helper="lead_checker_threads",
                write_helper="inbound_replier",
                draft_kind="reply",
                run_id=run_id,
                limit=limit,
                query=query,
                prefer_real=prefer_real,
                text_key="reply_text",
            )
        if workflow == "tenders_find_read":
            return self._run_tenders(run_id=run_id, limit=limit, query=query, prefer_real=prefer_real)
        if workflow == "content_competitor_watch":
            return self._run_content_competitors(run_id=run_id, prefer_real=prefer_real)
        if workflow == "offline_shop_scan":
            return self._run_offline_shops(run_id=run_id, limit=limit, query=query)
        if workflow == "content_results_reader":
            posted = self.db.scalars(
                scoped_select(
                    SendRecord,
                    self.client_id,
                    SendRecord.pillar == "content",
                    SendRecord.send_mode == "api",
                )
            ).all()
            if not posted:
                return {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}, []
            out, _, wf_w = self.helpers.run_with_meta(
                "results_reader",
                {"title": f"Analyze {len(posted)} live content posts", "post_ids": [p.id for p in posted]},
                run_id=run_id,
                prefer_real=prefer_real,
            )
            return {"found": len(posted), "qualified": len(posted), "skipped": 0, "drafted": 0, "in_inbox": 0}, wf_w
        if workflow == "gmail_ingest":
            from core.team.gmail_ingest import ingest_all

            t = ingest_all(self.db, self.client_id)["totals"]
            return {"found": t.get("new", 0), "qualified": t.get("inbound_lead", 0) + t.get("thread_reply", 0), "skipped": t.get("ignored", 0), "drafted": 0, "in_inbox": 0}, []
        if workflow == "calendar_sync":
            from core.team.jobs import sync_calendar

            c = sync_calendar(self.db, self.client_id, trigger="button")["counts"]
            return {"found": c["events"], "qualified": c["logged"], "skipped": 0, "drafted": c["briefs"], "in_inbox": 0}, []
        if workflow == "communities_finder":
            from pillars.communities.communities.finder import run_finder

            run_finder(self.db, self.client_id, trigger="button")
            return {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}, ["Communities finder ran; see its own run row."]
        if workflow == "daily_planner":
            tasks = self.build_today_tasks(max_items=15)
            return {"found": len(tasks), "qualified": len(tasks), "skipped": 0, "drafted": 0, "in_inbox": 0}, []
        raise ValueError(f"Unknown workflow '{workflow}'")

    def _run_find_score_draft(
        self,
        *,
        pillar: str,
        workflow: str,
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
        params: dict[str, Any] = {"query": query, "limit": limit}
        alert_jobs: list[dict[str, Any]] = []
        if pillar == "jobs":
            # Upwork / Fiverr alert emails read by the Gmail ingest job reach the connector as email_alerts.
            from core.team.gmail_ingest import take_pending_alert_jobs

            alert_jobs = take_pending_alert_jobs(self.db, self.client_id)
            params["email_alerts"] = alert_jobs
        fetched = connector.fetch(client_id=self.client_id, params=params)
        if alert_jobs:
            have = {str(r.get("external_id")) for r in fetched.items}
            extra = [j for j in alert_jobs if str(j.get("external_id")) not in have]
            fetched.items = extra + list(fetched.items)
        run_warnings = list(fetched.warnings)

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
            title = str(row.get("title") or row.get("company_name") or row.get("requested_service") or "")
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

            scored, _, score_w = self.helpers.run_with_meta(
                check_helper, row, run_id=run_id, prefer_real=prefer_real
            )
            run_warnings.extend(score_w)
            raw_score = int(scored["score"])

            gate = evaluate_lead_gates(
                self.db,
                client_id=self.client_id,
                title=title,
                body=body,
                score=raw_score,
                email=email_val,
                website_url=str(row.get("website") or row.get("url") or ""),
                company_name=str(row.get("company_name") or ""),
                inquiry_type=str(row.get("inquiry_type") or ""),
                requested_service=str(row.get("requested_service") or scored.get("matched_service") or ""),
                current_find_id=find.id,
                budget_usd=float(row["budget_usd"]) if isinstance(row.get("budget_usd"), (int, float)) else None,
            )

            reasons = list(scored.get("reasons", []))
            if gate.dedup_audit_note:
                reasons.append(gate.dedup_audit_note)

            opp = self.engine.score_find(
                find,
                score=raw_score,
                reasons=reasons,
                matched_service=str(scored.get("matched_service", "")),
                region=str(scored.get("region", "global")),
                tier=gate.tier,
                tier_signals=list(scored.get("tier_signals", [])) or gate.tier_signals,
                assigned_owner=gate.kept_owner,
            )

            if opp.status == "qualified":
                # Gate 1 rule: Outbound never cold-emails a company already in talks elsewhere
                if pillar == "outbound" and gate.dedup_matched:
                    counts["skipped"] += 1
                    continue

                counts["qualified"] += 1
                item_warnings = list(score_w)

                if not gate.may_ai_speak:
                    draft_text = f"[HUMAN HANDOFF REQUIRED] {gate.ai_block_reason}\nOriginal message: {body[:300]}"
                    ai_mode = "none"
                    safety_flags = ["human_only_gate", f"tier_{gate.tier}"]
                    confidence, conf_reasons = 0.0, [f"Human only: {gate.ai_block_reason}"]
                else:
                    written, ai_mode, write_w = self.helpers.run_with_meta(
                        write_helper,
                        {**row, "matched_service": opp.matched_service, "score": raw_score},
                        run_id=run_id,
                        prefer_real=prefer_real,
                    )
                    run_warnings.extend(write_w)
                    item_warnings.extend(write_w)
                    draft_text = str(written.get(text_key) or written.get("summary") or "")
                    safety_flags = [f"tier_{gate.tier}"]
                    confidence = float(written.get("confidence", 0.5) or 0.0)
                    conf_reasons = list(written.get("confidence_reasons", []))
                    if written.get("handoff_to_human"):
                        safety_flags.append("human_only")

                source_text = "\n".join(
                    [title, body] + [str(v) for k, v in row.items() if isinstance(v, (str, int, float)) and not k.startswith("expected")]
                )
                draft = self.engine.save_draft(
                    opp,
                    kind=draft_kind,
                    text=draft_text,
                    ai_mode=ai_mode,
                    checks_passed={
                        **({"warnings": item_warnings} if item_warnings else {}),
                        "confidence": confidence,
                        "confidence_reasons": conf_reasons,
                        "source_text": source_text[:4000],
                    },
                )
                counts["drafted"] += 1
                self.engine.push_to_inbox(
                    opp,
                    draft,
                    assignee=gate.kept_owner,
                    priority=9 if gate.tier == 1 else 5,
                    channel_label=str(row.get("channel_label") or email_val or find.platform),
                    safety_flags=safety_flags,
                    workflow_name=workflow,
                    human_only=not gate.may_ai_speak,
                )
                counts["in_inbox"] += 1
            elif opp.status == "skipped":
                counts["skipped"] += 1
        return counts, run_warnings

    def _run_tenders(self, *, run_id: int, limit: int, query: str, prefer_real: bool) -> tuple[dict[str, int], list[str]]:
        fetched = resolve_connector(self.db, self.client_id, "gem_apify").fetch(
            client_id=self.client_id, params={"query": query, "limit": limit}
        )
        run_warnings = list(fetched.warnings)
        vault_docs = self.db.scalars(scoped_select(ClientDocumentVault, self.client_id)).all()
        max_turnover = max([float(d.turnover_inr or 0.0) for d in vault_docs], default=2_500_000.0)
        has_msme = any(d.doc_type in ("msme", "startup_india") and d.verified for d in vault_docs)

        counts = {"found": 0, "qualified": 0, "skipped": 0, "drafted": 0, "in_inbox": 0}
        for row in fetched.items:
            counts["found"] += 1
            req_turnover = float(row.get("turnover_required_inr") or 0.0)
            msme_ok = bool(row.get("msme_exemption", False)) and has_msme
            if req_turnover > 0 and max_turnover < req_turnover and not msme_ok:
                enriched_checks = list(row.get("eligibility_checks") or [])
                enriched_checks.append({
                    "rule": f"Vault Turnover Check (need INR {req_turnover:,.0f}, vault INR {max_turnover:,.0f})",
                    "passed": False,
                    "source_page": 1,
                })
                row = {**row, "eligibility_checks": enriched_checks}

            find, _ = self.engine.ingest_find(
                pillar="tenders",
                platform="gem_portal",
                external_id=str(row["bid_number"]),
                url=str(row.get("url") or ""),
                title=f"{row['bid_number']} · {row['title']}",
                body=f"Dept: {row.get('department')} | Deadline: {row.get('deadline')}",
                origin=fetched.origin,
                raw_json=row,
            )
            res, ai_mode, tw = self.helpers.run_with_meta("tender_reader", row, run_id=run_id, prefer_real=prefer_real)
            run_warnings.extend(tw)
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
                    checks_passed={"warnings": tw} if tw else {},
                )
                counts["drafted"] += 1
                self.engine.push_to_inbox(
                    opp,
                    draft,
                    channel_label=row.get("department", "GeM Portal"),
                    workflow_name="tenders_find_read",
                )
                counts["in_inbox"] += 1
            else:
                counts["skipped"] += 1
        return counts, run_warnings

    def _run_content_competitors(self, *, run_id: int, prefer_real: bool) -> tuple[dict[str, int], list[str]]:
        fetched = resolve_connector(self.db, self.client_id, "youtube").fetch(
            client_id=self.client_id, params={"limit": 5}
        )
        run_warnings = list(fetched.warnings)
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
                    origin=fetched.origin,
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
                    res, ai_mode, sw = self.helpers.run_with_meta(
                        "script_writer",
                        {"title": find.title, "body": find.body},
                        run_id=run_id,
                        prefer_real=prefer_real,
                    )
                    run_warnings.extend(sw)
                    draft = self.engine.save_draft(
                        opp,
                        kind="script",
                        text=f"Adapted Script Draft for Outlier '{find.title}' ({mult}x):\n{res.get('summary', '')}",
                        ai_mode=ai_mode,
                        checks_passed={"warnings": sw} if sw else {},
                    )
                    counts["drafted"] += 1
                    self.engine.push_to_inbox(
                        opp,
                        draft,
                        channel_label=ch.get("profile_handle", "YouTube"),
                        workflow_name="content_competitor_watch",
                    )
                    counts["in_inbox"] += 1
                else:
                    counts["skipped"] += 1
        return counts, run_warnings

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
                self.engine.push_to_inbox(
                    opp,
                    draft,
                    channel_label=row.get("area", "Local Route"),
                    workflow_name="offline_shop_scan",
                )
                counts["in_inbox"] += 1
            else:
                counts["skipped"] += 1
        return counts, fetched.warnings

    def build_today_tasks(self, max_items: int = 15) -> list[dict[str, Any]]:
        """Compile up to 15 actionable plain-English Today tasks strictly from unified Inbox + open scoped Leads."""
        tasks: list[dict[str, Any]] = []
        active_pillars = set(get_client_active_pillars(self.db, self.client_id))

        pending_inbox = self.db.scalars(
            scoped_select(InboxItemRecord, self.client_id, InboxItemRecord.decision == "pending")
            .order_by(desc(InboxItemRecord.intent_score), desc(InboxItemRecord.id))
            .limit(8)
        ).all()
        for item in pending_inbox:
            tasks.append({
                "id": f"inbox-{item.id}",
                "title": f"Review & Approve ({item.platform}): {item.title[:80]}",
                "pillar": item.pillar,
                "origin": item.origin,
                "score": item.intent_score,
                "action_label": "Open Inbox",
                "target_tab": "inbox",
            })

        if len(tasks) < max_items:
            leads = self.db.scalars(
                scoped_select(OutboundLead, self.client_id, OutboundLead.status.in_(("new", "qualified", "drafted")))
                .order_by(desc(OutboundLead.icp_score), desc(OutboundLead.id))
                .limit(max_items - len(tasks))
            ).all()
            for lead in leads:
                is_gem = lead.track == "gem_portal"
                lead_pillar = "tenders" if is_gem else "outbound"
                if lead_pillar not in active_pillars:
                    continue
                tasks.append({
                    "id": f"lead-{lead.id}",
                    "title": f"{'Review tender' if is_gem else 'Check lead'}: {lead.company_name}",
                    "pillar": lead_pillar,
                    "origin": lead.origin,
                    "score": lead.icp_score,
                    "action_label": "Open Govt Tenders" if is_gem else "Open Outbound",
                    "target_tab": "gem_portal" if is_gem else "outbound",
                })

        if not tasks:
            tasks.append({
                "id": "starter-scan",
                "title": "Run Find + Check across active workflows to fill today's Inbox",
                "pillar": "shared",
                "origin": "manual",
                "score": 8,
                "action_label": "Open Connections",
                "target_tab": "clients",
            })

        return tasks[:max_items]
