"""CLI runner for scheduled Pillar 3 scans, digest compilation, and dashboard server."""

from __future__ import annotations

import argparse
import json
import sys

from core.ai.eval import evaluate_all_helpers
from core.db.connection import SessionLocal, init_db
from core.db.migrate_to_postgres import migrate_sqlite_to_postgres
from pillars.communities.digest import generate_weekly_digest
from pillars.communities.pipeline import Pillar3Pipeline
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
    serve_cmd.add_argument("--reload", action="store_true", help="Auto-restart on code changes (dev)")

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

    lx = sub.add_parser("label-export", help="Export recent real Finds/drafts for a helper to CSV for human labelling")
    lx.add_argument("--helper", required=True)
    lx.add_argument("--entity", default=None, help="Client id (default: all clients)")
    lx.add_argument("--out", default=None, help="CSV path (default: data/labels/<helper>.csv)")
    lx.add_argument("--limit", type=int, default=100)
    lx.add_argument("--include-sample", action="store_true", help="Also export sample (practice) items")

    li = sub.add_parser("label-import", help="Import a human-labelled CSV into examples.jsonl / holdout.jsonl (80/20)")
    li.add_argument("--helper", required=True)
    li.add_argument("--file", required=True)

    ml = sub.add_parser("migrate-legacy", help="Copy legacy Communities tables into the core tables")
    ml.add_argument("--drop", action="store_true", help="Drop the legacy tables after copying")

    args = parser.parse_args()
    if args.command == "label-import":
        from core.ai.golden import import_csv

        print(json.dumps(import_csv(args.helper, args.file), indent=2))
        return 0
    init_db()

    if args.command == "label-export":
        from pathlib import Path

        from core.ai.golden import export_csv

        out = args.out or str(Path("data") / "labels" / f"{args.helper}.csv")
        with SessionLocal() as db:
            n = export_csv(db, args.helper, out, client_id=args.entity, limit=args.limit, include_sample=args.include_sample)
        print(f"Exported {n} row(s) to {out}. Fill label_score / label_category / label_decision / label_text, then run label-import.")
        return 0

    if args.command == "migrate-legacy":
        from core.db.connection import engine
        from core.db.legacy_migration import migrate_legacy_tables

        print(json.dumps(migrate_legacy_tables(engine, drop=args.drop), indent=2, default=str))
        return 0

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

        uvicorn.run("dashboard.api.main:app", host=args.host, port=args.port, reload=args.reload)
        return 0

    if args.command == "worker":
        from core.config import assert_production_safe

        assert_production_safe()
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
            from core.workflow.accuracy import store_eval_results

            store_eval_results(db, args.entity, report)
            print(json.dumps(report, indent=2))
            return 0 if report["all_passed"] else 1

    if args.command == "migrate-pg":
        counts = migrate_sqlite_to_postgres(args.source, args.target)
        print(json.dumps(counts, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
