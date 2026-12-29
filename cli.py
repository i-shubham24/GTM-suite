"""CLI runner for scheduled Pillar 3 scans, digest compilation, and dashboard server."""

from __future__ import annotations

import argparse
import json
import sys

from core.ai.eval import evaluate_all_helpers
from core.db.connection import SessionLocal, init_db
from core.db.migrate_to_postgres import migrate_sqlite_to_postgres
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

    worker_cmd = sub.add_parser("worker", help="Run 24/7 unified multi-pillar polling worker")
    worker_cmd.add_argument("--interval", type=int, default=None, help="Polling interval in minutes")
    worker_cmd.add_argument("--once", action="store_true", help="Execute one worker cycle and exit")
    worker_cmd.add_argument("--fixtures", action="store_true")

    eval_cmd = sub.add_parser("eval-helpers", help="Run golden-set quality gate across all 23 AI helpers")
    eval_cmd.add_argument("--entity", default="humble_solutions")
    eval_cmd.add_argument("--real", action="store_true", help="Evaluate against real configured AI models")
    eval_cmd.add_argument("--threshold", type=float, default=0.85)

    pg_cmd = sub.add_parser("migrate-pg", help="Copy existing SQLite rows to a PostgreSQL DATABASE_URL")
    pg_cmd.add_argument("--source", default="sqlite:///./data/gtm.db")
    pg_cmd.add_argument("--target", required=True)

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

    if args.command == "eval-helpers":
        with SessionLocal() as db:
            report = evaluate_all_helpers(
                db,
                client_id=args.entity,
                prefer_real=args.real,
                pass_threshold=args.threshold,
            )
            print(json.dumps(report, indent=2))
            return 0 if report["all_passed"] else 1

    if args.command == "migrate-pg":
        counts = migrate_sqlite_to_postgres(args.source, args.target)
        print(json.dumps(counts, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
