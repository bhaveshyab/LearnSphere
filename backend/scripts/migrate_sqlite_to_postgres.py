"""Copy the local SQLite LearnSphere database into a Postgres (Supabase) database.

Usage:
    .venv/Scripts/python.exe backend/scripts/migrate_sqlite_to_postgres.py --source backend/data/learnsphere.db --target "postgresql+psycopg://..." [--dry-run]

Notes:
- Creates all tables in the target from the SQLAlchemy models, then copies rows table by table in
  foreign-key order. Rows that already exist (same primary key) are skipped, so the script is safe
  to run again and never overwrites target data.
- Reads only. The SQLite file is not changed.
- Not tested against a live Supabase project from the build machine; run --dry-run first.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

import app.models  # noqa: F401,E402  (registers all tables)
from app.database import Base  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy LearnSphere data from SQLite to Postgres.")
    parser.add_argument("--source", default=str(ROOT / "data" / "learnsphere.db"))
    parser.add_argument("--target", default="", help="Postgres URL, e.g. postgresql+psycopg://user:pass@host:5432/postgres")
    parser.add_argument("--dry-run", action="store_true", help="Only read the source and report row counts.")
    args = parser.parse_args()
    if not args.dry_run and not args.target:
        parser.error("--target is required unless --dry-run is set")

    src_path = Path(args.source).resolve()
    if not src_path.exists():
        print(f"Source database not found: {src_path}")
        return 1
    src = create_engine(f"sqlite:///{src_path.as_posix()}")

    tables = list(Base.metadata.sorted_tables)
    if args.dry_run:
        print("Dry run: source row counts")
        for table in tables:
            with src.connect() as conn:
                count = conn.execute(select(func.count()).select_from(table)).scalar() or 0
            if count:
                print(f"  {table.name}: {count}")
        print(f"Dry run complete. {len(tables)} tables in the model.")
        return 0

    dst = create_engine(args.target, future=True)
    Base.metadata.create_all(dst)
    print(f"Target tables ready ({len(tables)} tables). Copying rows…")

    total = 0
    for table in tables:
        with src.connect() as sconn:
            rows = [dict(r._mapping) for r in sconn.execute(select(table))]
        if not rows:
            continue
        with dst.begin() as dconn:
            for start in range(0, len(rows), 500):
                chunk = rows[start:start + 500]
                stmt = pg_insert(table).values(chunk).on_conflict_do_nothing()
                dconn.execute(stmt)
        total += len(rows)
        print(f"  {table.name}: {len(rows)} rows copied (existing keys skipped)")
    print(f"Done. {total} rows copied. Run backend/supabase/security.sql in Supabase next.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
