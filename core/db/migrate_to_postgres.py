"""Idempotent SQLite-to-PostgreSQL data migration script for Phase 1."""

from __future__ import annotations

import argparse
from typing import Any

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from core.db.models import Base


def normalize_database_url(url: str) -> str:
    """Ensure bare postgresql:// URLs use the psycopg v3 SQLAlchemy driver."""
    clean = (url or "").strip()
    if clean.startswith("postgres://"):
        return "postgresql+psycopg://" + clean[len("postgres://") :]
    if clean.startswith("postgresql://") and "+psycopg" not in clean:
        return "postgresql+psycopg://" + clean[len("postgresql://") :]
    return clean


def migrate_sqlite_to_postgres(source_url: str, target_url: str) -> dict[str, int]:
    """Copy all ORM table rows from source DB into target PostgreSQL DB cleanly."""
    src_engine = create_engine(normalize_database_url(source_url), future=True)
    dst_engine = create_engine(normalize_database_url(target_url), future=True)

    Base.metadata.create_all(bind=dst_engine)
    counts: dict[str, int] = {}

    src_inspector = inspect(src_engine)
    src_tables = set(src_inspector.get_table_names())

    with Session(src_engine) as src_db, Session(dst_engine) as dst_db:
        for table in Base.metadata.sorted_tables:
            if table.name not in src_tables:
                counts[table.name] = 0
                continue
            rows = src_db.execute(select(table)).mappings().all()
            if not rows:
                counts[table.name] = 0
                continue

            existing_dst_count = dst_db.execute(text(f'SELECT COUNT(*) FROM "{table.name}"')).scalar_one()
            if existing_dst_count and int(existing_dst_count) > 0:
                counts[table.name] = int(existing_dst_count)
                continue

            payload: list[dict[str, Any]] = [dict(row) for row in rows]
            dst_db.execute(table.insert(), payload)
            dst_db.commit()
            counts[table.name] = len(payload)

            if dst_engine.dialect.name == "postgresql" and "id" in table.c:
                dst_db.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('\"{table.name}\"', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM \"{table.name}\"), 1), true)"
                    )
                )
                dst_db.commit()

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate GTM Suite SQLite database to PostgreSQL")
    parser.add_argument("--source", default="sqlite:///./data/gtm.db", help="Source SQLAlchemy URL")
    parser.add_argument("--target", required=True, help="Target PostgreSQL URL (postgresql://...)")
    args = parser.parse_args()
    migrated = migrate_sqlite_to_postgres(args.source, args.target)
    for tbl, cnt in migrated.items():
        print(f"{tbl}: {cnt} rows")


if __name__ == "__main__":
    main()
