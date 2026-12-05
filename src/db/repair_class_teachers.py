"""Repair: give classes the main teacher that the second legacy load filed as a co-teacher.

tb_programme.guru_id is empty on most classes; the old site kept the teacher in
tb_programme_artist. The first version of migrate_legacy_rest.py loaded every active link there as
a co-teacher, so most classes had no main teacher and showed "needs attention". This makes the
oldest active link's teacher the main teacher, as the corrected load does, on classes that have no
main teacher. A second run changes nothing. One transaction.

Usage (from the src/ folder):
    LEGACY_DATABASE_URL=... DATABASE_URL=... python db/repair_class_teachers.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrate_legacy_rest import load_context, main_teacher, teacher_links  # noqa: E402


def run(legacy_url: str, target_url: str) -> tuple[int, int]:
    """Returns (classes given a main teacher, of which had several teachers to choose from)."""
    with create_engine(legacy_url).connect() as legacy:
        links = teacher_links(legacy)
    promoted = several = 0
    with create_engine(target_url).begin() as target:
        ctx = load_context(target)
        for programme_id, programme_links in links.items():
            item = ctx.item("tb_programme", programme_id)
            if item is None or main_teacher(target, ctx, item) is not None:
                continue
            for _link_id, guru_id in programme_links:
                person = ctx.person("tb_guru_basics", guru_id)
                changed = person and target.execute(text(
                    "UPDATE cnt_item_contributor SET role_id = :primary, display_order = 0 "
                    "WHERE item_id = :i AND contributor_id = :c AND role_id = :co"),
                    {"primary": ctx.roles["primary"], "co": ctx.roles["co_teacher"], "i": item, "c": person}).rowcount
                if changed:
                    promoted += 1
                    several += len(programme_links) > 1
                    break
    return promoted, several


def main() -> int:
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    promoted, several = run(legacy_url, target_url)
    print(f"Done. {promoted} classes given their main teacher ({several} had several teachers; "
          "the first linked was chosen, so check those).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
