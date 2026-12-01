"""Apply the schema files in db/ddl/ to the target MySQL database, once each.

Usage (from the src/ folder):
    DATABASE_URL=mysql+pymysql://user:pass@host:3306/natyasutra python db/migrate.py

Each file runs in order. Its name is recorded in schema_migrations, so re-running
is safe: applied files are skipped. Statements are split on ';' at the end of a
line, so keep one statement per ';' and avoid ';' inside comments.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

DDL_DIR = Path(__file__).parent / "ddl"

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


def main() -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    applied = apply(url)
    if applied:
        print("Applied: " + ", ".join(applied))
    else:
        print("Nothing to apply. Schema is up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
