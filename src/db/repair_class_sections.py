"""Repair: put classes into sections, mark workshops, and make free albums free, on a database
loaded before class sections existed.

Needs 018_class_sections.sql applied first (db/migrate.py). The rules are in class_sections.py, the
same ones the full load now runs at its end. A second run changes nothing. One transaction.

Usage (from the src/ folder):
    LEGACY_DATABASE_URL=... DATABASE_URL=... python db/repair_class_sections.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parent))
import class_sections  # noqa: E402


def run(legacy_url: str, target_url: str):
    with create_engine(legacy_url).connect() as legacy, create_engine(target_url).begin() as target:
        return class_sections.apply(legacy, target)


def main() -> int:
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    counts = run(legacy_url, target_url)
    print("Done. " + (", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "Nothing to change."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
