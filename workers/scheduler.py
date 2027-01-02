"""Unified 24/7 background polling worker honoring per-workflow schedules and active_pillars."""

from __future__ import annotations

import logging
import signal
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import desc

from core.config import get_settings
from core.db.connection import SessionLocal, init_db
from core.db.models import QASetting, RunRecord
from core.jobs.runner import DEFAULT_WORKFLOW_SCHEDULE, UnifiedJobRunner, WORKFLOW_PILLARS
from core.knowledge_base import KnowledgeBase
from core.models.scope import scoped_select
from core.workflow.pillars import is_pillar_active_for_client

logger = logging.getLogger(__name__)

# Generic workflows whose work is now done by a dedicated scheduler (never run both).
# Workflows that run somewhere else, so the generic loop below must not start them:
# - communities / tenders / content results: their own ticks (communities tick, tenders tick, content tick)
# - outbound_reply_sorter: sorted on arrival via /api/webhooks/outbound-reply; it still runs here
#   (mailbox poll every 15 min) when an IMAP mailbox is configured, see _runs_here()
# - daily_planner: Today is built live on every request; the 08:30 digest comes from the team tick
REPLACED_BY_OWN_SCHEDULER: frozenset[str] = frozenset({
    "communities_find_check", "tenders_find_read", "content_results_reader", "outbound_reply_sorter", "daily_planner",
})


def _runs_here(workflow: str) -> bool:
    """The Reply Sorter also polls the shared mailbox (IMAP) when one is configured."""
    if workflow != "outbound_reply_sorter":
        return False
    from core.connectors.real.mailbox import imap_configured

    return imap_configured()


def _should_run_due(db, client_id: str, workflow: str, cadence_minutes: int, now: datetime) -> bool:
    last_run = db.scalars(
        scoped_select(
            RunRecord,
            client_id,
            RunRecord.workflow == workflow,
            RunRecord.status != "skipped",
        )
        .order_by(desc(RunRecord.id))
        .limit(1)
    ).first()
    if last_run is None or last_run.started_at is None:
        return True
    started = last_run.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (now - started) >= timedelta(minutes=cadence_minutes)


class GTMWorker:
    """Single unified scheduler running due workflows per client without duplicate legacy loops."""

    def __init__(self, interval_minutes: int | None = None, include_fixtures: bool = False) -> None:
        settings = get_settings()
        self.interval_seconds = max(1, (interval_minutes or settings.pillar3_poll_interval_minutes)) * 60
        self.include_fixtures = include_fixtures
        self._stop_event = threading.Event()
        self.last_run_at: datetime | None = None
        self.last_summary: str = ""

    def run_once(self) -> str:
        init_db()
        now = datetime.now(timezone.utc)
        summaries: list[str] = []
        kb = KnowledgeBase()
        entities = kb.list_entities()

        with SessionLocal() as db:
            for ent in entities:
                qa_cfg = db.get(QASetting, ent.id)
                if qa_cfg is not None and not qa_cfg.worker_enabled:
                    summaries.append(f"{ent.id}: paused")
                    continue
                try:
                    runner = UnifiedJobRunner(db, ent.id)
                    ran_parts: list[str] = []
                    for sched in DEFAULT_WORKFLOW_SCHEDULE:
                        wf = str(sched["workflow"])
                        if wf in REPLACED_BY_OWN_SCHEDULER and not _runs_here(wf):
                            continue
                        pillar = WORKFLOW_PILLARS.get(wf, "shared")
                        if pillar != "shared" and not is_pillar_active_for_client(db, ent.id, pillar):
                            continue
                        cadence = int(sched.get("cadence_minutes", 30))
                        if not _should_run_due(db, ent.id, wf, cadence, now):
                            continue
                        r = runner.run_workflow(wf, trigger="schedule", limit=5)
                        ran_parts.append(f"{wf}={r.counts_json.get('qualified', 0)}/{r.counts_json.get('found', 0)}")
                    # Communities: the Sprint 6 finder (every 30 min) + 24h / 72h tracker checks. It commits.
                    if is_pillar_active_for_client(db, ent.id, "communities"):
                        try:
                            from pillars.communities.communities.scheduled import run_scheduled_tick

                            tick = run_scheduled_tick(db, ent.id)
                            if tick.get("finder") is not None:
                                ran_parts.append("communities_finder=ran")
                        except Exception as exc:  # noqa: BLE001
                            db.rollback()
                            logger.warning("Communities tick failed for %s: %s", ent.id, exc)
                    # Content studio (Sprints 7-8): daily competitor watch, 48h/7d results, Monday topics.
                    if is_pillar_active_for_client(db, ent.id, "content"):
                        try:
                            from pillars.content.studio.scheduled import run_content_tick

                            ctick = run_content_tick(db, ent.id, now=now)
                            if ctick.get("competitor_watch") is not None:
                                ran_parts.append("content_watch=ran")
                            if ctick.get("topics") is not None:
                                ran_parts.append("content_topics=ran")
                        except Exception as exc:  # noqa: BLE001
                            db.rollback()
                            logger.warning("Content tick failed for %s: %s", ent.id, exc)
                    # Team backbone + Inbound Desk timers: Gmail ingest (10 min), calendar (30 min),
                    # 08:30 digests per person, reply-window checks.
                    try:
                        from core.team.jobs import run_team_tick

                        team = run_team_tick(db, ent.id, now=now)
                        if team.get("gmail"):
                            ran_parts.append("gmail_ingest=ran")
                    except Exception as exc:  # noqa: BLE001
                        db.rollback()
                        logger.warning("Team tick failed for %s: %s", ent.id, exc)
                    # Money (Sprint 9): Monday report 09:00 per person, daily stale/renewal check,
                    # monthly commission rows + payout reminder on the 1st. Respects pause flags and
                    # "Stop all sending" (messages held, drafts never sent).
                    try:
                        from core.money.scheduled import run_money_tick

                        mtick = run_money_tick(db, ent.id, now=now)
                        if mtick.get("weekly_report"):
                            ran_parts.append("monday_report=sent")
                        if mtick.get("followups"):
                            ran_parts.append("followups=checked")
                    except Exception as exc:  # noqa: BLE001
                        db.rollback()
                        logger.warning("Money tick failed for %s: %s", ent.id, exc)
                    # Tenders (Sprint 10): GeM/CPPP pull at 08:00 and 18:00 IST, deadline reminders every tick.
                    if is_pillar_active_for_client(db, ent.id, "tenders"):
                        try:
                            from pillars.tenders.reminders import run_tenders_tick

                            ttick = run_tenders_tick(db, ent.id, now=now)
                            db.commit()
                            if ttick.get("pull"):
                                ran_parts.append("tenders_pull=ran")
                        except Exception as exc:  # noqa: BLE001
                            db.rollback()
                            logger.warning("Tenders tick failed for %s: %s", ent.id, exc)
                    summaries.append(f"[{ent.id}] " + (", ".join(ran_parts) if ran_parts else "up to date"))
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    logger.warning("Worker scan failed for %s: %s", ent.id, exc)
                    summaries.append(f"{ent.id}: error")

            self.last_run_at = now
            self.last_summary = " | ".join(summaries) or "No client workspaces active."
            logger.info("Worker cycle finished: %s", self.last_summary)
            return self.last_summary

    def stop(self) -> None:
        self._stop_event.set()

    def run_forever(self) -> None:
        logger.info("Starting 24/7 unified GTM worker (tick=%ss)", self.interval_seconds)

        def _handle_sig(_signum: int, _frame: object) -> None:
            self.stop()

        try:
            signal.signal(signal.SIGINT, _handle_sig)
            signal.signal(signal.SIGTERM, _handle_sig)
        except ValueError:
            pass

        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Worker iteration failed: %s", exc)
            self._stop_event.wait(self.interval_seconds)
