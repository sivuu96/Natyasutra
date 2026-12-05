"""Repair: give classes the main teacher that the second legacy load filed as a co-teacher.

tb_programme.guru_id is empty on most classes; the old site kept the teacher in
tb_programme_artist. The first version of migrate_legacy_rest.py loaded every active link there as
a co-teacher, so most classes had no main teacher and showed "needs attention". This makes the
oldest active link's teacher the main teacher, as the corrected load does, on classes that have no
main teacher.

Free classes have only a typed teacher name. The first load matched it whole and exactly, so lists
("A, B and C") and near spellings ("Omcherry" for "Omchery") found no one. This matches them as
the corrected load does. A second run changes nothing. One transaction.

Usage (from the src/ folder):
    LEGACY_DATABASE_URL=... DATABASE_URL=... python db/repair_class_teachers.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrate_legacy_rest import (  # noqa: E402
    credit_typed_teachers, load_context, main_teacher, people_by_name, teacher_links)


def run(legacy_url: str, target_url: str) -> tuple[int, int, int]:
    """Returns (classes given a main teacher, of which had several to choose from, free classes matched)."""
    with create_engine(legacy_url).connect() as legacy:
        links = teacher_links(legacy)
        typed = {int(c["id"]): c["guru_text"] for c in legacy.execute(text(
            "SELECT id, guru_text FROM tb_freeclass WHERE guru_id IS NULL OR guru_id = 0")).mappings()}
    promoted = several = free = 0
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
        people = people_by_name(target)
        for legacy_id, guru_text in typed.items():
            item = ctx.item("tb_freeclass", legacy_id)
            if item is not None and main_teacher(target, ctx, item) is None:
                free += credit_typed_teachers(target, ctx, None, item, legacy_id, guru_text, people) > 0
    return promoted, several, free


def main() -> int:
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    promoted, several, free = run(legacy_url, target_url)
    print(f"Done. {promoted} classes given their main teacher ({several} had several teachers; "
          f"the first linked was chosen, so check those). {free} free classes matched to their teacher.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
