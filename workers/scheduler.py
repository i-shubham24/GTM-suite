"""Unified 24/7 background polling worker running workflows across all GTM pillars."""

from __future__ import annotations

import logging
import signal
import threading
from datetime import datetime, timezone

from sqlalchemy import select

from core.config import get_settings
from core.db.connection import SessionLocal, init_db
from core.db.models import QASetting, QAWatchlist
from core.jobs.runner import UnifiedJobRunner
from core.knowledge_base import KnowledgeBase
from pillar3_qa.live_finder import InAppLiveFinder
from pillar3_qa.pipeline import Pillar3Pipeline

logger = logging.getLogger(__name__)


class GTMWorker:
    """Background polling loop executing unified Phase 1 workflows and Pillar 3 monitoring."""

    def __init__(self, interval_minutes: int | None = None, include_fixtures: bool = False) -> None:
        settings = get_settings()
        self.interval_seconds = max(1, (interval_minutes or settings.pillar3_poll_interval_minutes)) * 60
        self.include_fixtures = include_fixtures
        self._stop_event = threading.Event()
        self.last_run_at: datetime | None = None
        self.last_summary: str = ""

    def run_once(self) -> str:
        init_db()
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
                    job_run = runner.run_workflow("jobs_find_check", trigger="schedule", limit=5)
                    comm_run = runner.run_workflow("communities_find_check", trigger="schedule", limit=5)
                    out_run = runner.run_workflow("outbound_reply_sorter", trigger="schedule", limit=5)
                    tend_run = runner.run_workflow("tenders_find_read", trigger="schedule", limit=5)

                    run = Pillar3Pipeline().run_scan(
                        db,
                        entity_id=ent.id,
                        include_fixtures=self.include_fixtures,
                        trigger="worker_scheduler",
                    )
                    top_kw = db.scalar(
                        select(QAWatchlist.keyword).where(
                            QAWatchlist.entity_id == ent.id,
                            QAWatchlist.is_negative.is_(False),
                            QAWatchlist.enabled.is_(True),
                        )
                    )
                    live_note = ""
                    if top_kw and not self.include_fixtures:
                        try:
                            live_res = InAppLiveFinder().search_and_triage(
                                db,
                                query=top_kw,
                                entity_id=ent.id,
                                scope="hn",
                                auto_draft=True,
                                limit_per_source=2,
                            )
                            live_note = f", live={live_res['drafted_count']} drafted"
                        except Exception:  # noqa: BLE001
                            live_note = ""
                    summaries.append(
                        f"[{ent.id}] {run.summary}{live_note} | "
                        f"jobs={job_run.counts_json.get('qualified', 0)}/{job_run.counts_json.get('found', 0)}, "
                        f"comm={comm_run.counts_json.get('qualified', 0)}/{comm_run.counts_json.get('found', 0)}, "
                        f"out={out_run.counts_json.get('qualified', 0)}/{out_run.counts_json.get('found', 0)}, "
                        f"tenders={tend_run.counts_json.get('qualified', 0)}/{tend_run.counts_json.get('found', 0)}"
                    )
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    logger.warning("Worker scan failed for %s: %s", ent.id, exc)
                    summaries.append(f"{ent.id}: error")

            self.last_run_at = datetime.now(timezone.utc)
            self.last_summary = " | ".join(summaries) or "No client workspaces active."
            logger.info("Worker scan finished: %s", self.last_summary)
            return self.last_summary

    def stop(self) -> None:
        self._stop_event.set()

    def run_forever(self) -> None:
        logger.info("Starting 24/7 unified GTM worker (interval=%ss)", self.interval_seconds)

        def _handle_sig(_signum: int, _frame: object) -> None:
            self.stop()

        try:
            signal.signal(signal.SIGINT, _handle_sig)
            signal.signal(signal.SIGTERM, _handle_sig)
        except ValueError:
            pass  # non-main thread

        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Worker iteration failed: %s", exc)
            self._stop_event.wait(self.interval_seconds)
