"""CLI runner for scheduled Pillar 3 scans, digest compilation, and dashboard server."""

from __future__ import annotations

import argparse
import sys

from core.db.connection import SessionLocal, init_db
from pillar3_qa.digest import generate_weekly_digest
from pillar3_qa.pipeline import Pillar3Pipeline
from workers.scheduler import GTMWorker


def main() -> int:
    parser = argparse.ArgumentParser(description="Modular AI GTM Suite CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    scan_cmd = sub.add_parser("scan-pillar3", help="Run Pillar 3 Q/A discovery, triage, and drafting")
    scan_cmd.add_argument("--entity", default="humble_solutions")
    scan_cmd.add_argument("--fixtures", action="store_true", help="Include offline demo seed feed")
    scan_cmd.add_argument("--fixtures-only", action="store_true", help="Run strictly on offline demo seed feed")
    scan_cmd.add_argument("--max-drafts", type=int, default=15)

    dig_cmd = sub.add_parser("digest", help="Compile weekly Substack digest from approved answers")
    dig_cmd.add_argument("--entity", default="humble_solutions")
    dig_cmd.add_argument("--week", default=None)

    serve_cmd = sub.add_parser("serve", help="Start the Approval Desk FastAPI server")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)

    worker_cmd = sub.add_parser("worker", help="Run 24/7 Pillar 3 polling worker")
    worker_cmd.add_argument("--interval", type=int, default=None, help="Polling interval in minutes")
    worker_cmd.add_argument("--once", action="store_true", help="Execute one worker cycle and exit")
    worker_cmd.add_argument("--fixtures", action="store_true")

    args = parser.parse_args()
    init_db()

    if args.command == "scan-pillar3":
        with SessionLocal() as db:
            run = Pillar3Pipeline().run_scan(
                db,
                entity_id=args.entity,
                include_fixtures=args.fixtures or args.fixtures_only,
                fixtures_only=args.fixtures_only,
                max_drafts=args.max_drafts,
                trigger="cli",
            )
            print(run.summary)
        return 0

    if args.command == "digest":
        with SessionLocal() as db:
            digest = generate_weekly_digest(db, entity_id=args.entity, week_label=args.week)
            print(f"Generated digest #{digest.id}: {digest.title}")
        return 0

    if args.command == "serve":
        import uvicorn

        uvicorn.run("dashboard.api.main:app", host=args.host, port=args.port, reload=False)
        return 0

    if args.command == "worker":
        worker = GTMWorker(interval_minutes=args.interval, include_fixtures=args.fixtures)
        if args.once:
            print(worker.run_once())
        else:
            worker.run_forever()
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
