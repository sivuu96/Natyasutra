"""Apply the schema files in db/ddl/ to the target MySQL database, once each.

Usage (from the src/ folder):
    DATABASE_URL=mysql+pymysql://user:pass@host:3306/natyasutra python db/migrate.py

Each file runs in order. Its name is recorded in schema_migrations, so re-running
is safe: applied files are skipped. Statements are split on ';' at the end of a
line, so keep one statement per ';' and avoid ';' inside comments.

The 000_*.sql files are the baseline: the whole schema as it stood when the older
files were squashed into it (db/tools/make_baseline.py). A database built from those
older files, up to SQUASHED_UP_TO, already has that schema: the baseline is recorded
as applied there without running it. A database part way through the older files
must first be brought up to SQUASHED_UP_TO from the git tag before-squash.
New changes go in new files after the baseline, numbered from 048.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

DDL_DIR = Path(__file__).parent / "ddl"
BASELINE_PREFIX = "000_"
SQUASHED_UP_TO = "047_bundles.sql"   # the last of the files the baseline replaced

CREATE_TRACKING = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  filename   VARCHAR(255) NOT NULL,
  applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (filename)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def split_statements(sql: str) -> list[str]:
    """Split a schema file into statements. Comment lines are dropped first."""
    lines = [line for line in sql.splitlines() if not line.strip().startswith("--")]
    body = "\n".join(lines)
    parts = re.split(r";\s*\n", body)
    return [p.strip() for p in parts if p.strip()]


def apply(database_url: str) -> list[str]:
    engine = create_engine(database_url, pool_pre_ping=True)
    applied_now: list[str] = []
    with engine.begin() as conn:
        conn.execute(text(CREATE_TRACKING))
        _recognise_squashed(conn)
    for path in sorted(DDL_DIR.glob("*.sql")):
        with engine.begin() as conn:
            done = conn.execute(
                text("SELECT 1 FROM schema_migrations WHERE filename = :f"),
                {"f": path.name},
            ).first()
            if done:
                continue
            for statement in split_statements(path.read_text(encoding="utf-8")):
                conn.execute(text(statement))
            conn.execute(
                text("INSERT INTO schema_migrations (filename) VALUES (:f)"),
                {"f": path.name},
            )
            applied_now.append(path.name)
    return applied_now


class PartWay(Exception):
    """A database part way through the files the baseline replaced."""


def _recognise_squashed(conn) -> None:
    """On a database built from the older files: record the baseline as applied, without running it."""
    applied = {row[0] for row in conn.execute(text("SELECT filename FROM schema_migrations"))}
    baseline = [p.name for p in sorted(DDL_DIR.glob(f"{BASELINE_PREFIX}*.sql"))]
    if not applied or any(name in applied for name in baseline):
        return
    if SQUASHED_UP_TO not in applied:
        last = max(applied)
        raise PartWay(f"This database stops at {last}, before {SQUASHED_UP_TO}. Apply the rest of the older "
                      "files from the git tag before-squash first, then run this again.")
    for name in baseline:
        conn.execute(text("INSERT INTO schema_migrations (filename) VALUES (:f)"), {"f": name})
    print(f"This database was built from the older files up to {SQUASHED_UP_TO}, so it already has the "
          "baseline schema. Recorded the baseline as applied.")


def main() -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    try:
        applied = apply(url)
    except PartWay as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if applied:
        print("Applied: " + ", ".join(applied))
    else:
        print("Nothing to apply. Schema is up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
