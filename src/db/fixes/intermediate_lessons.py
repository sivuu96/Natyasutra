"""One-off data change before Intermediate Lessons is sold as its two parts (decided 2026-12-12).

Lesson 27.2 Ladi (Jhaptaal) - Explanation and Demonstration is in Intermediate Lessons but in neither part:
Part II has a lesson of that name, but it plays a Vimeo video that no longer exists. This points Part II's
lesson at the video Intermediate Lessons plays (Class_272 on Vimeo), with its length. Everyone with
Part II can then watch it, and "Sell as parts" finds no paid lesson left out.

If Intermediate Lessons was already sold as parts, the pack is also given the class's own Published date
(22 Mar 2020) in place of the day it was made.

The change goes into the lesson's history under the account given. A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/intermediate_lessons.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/intermediate_lessons.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import select  # noqa: E402

from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Account, Collection, Item, Media, Membership  # noqa: E402

PART_TWO = "Part II - Intermediate Lessons"
WHOLE = "Intermediate Lessons"
BROKEN = "https://player.vimeo.com/video/396626763"   # gone from Vimeo
RIGHT = "https://player.vimeo.com/video/396626978"    # Class_272_Ladi (Jhaptaal)_Explanation and Demonstration


def _lessons(db, class_title: str, ref: str) -> list[tuple[Item, Media]]:
    cls = (select(Item.id).join(Collection, Collection.item_id == Item.id)
           .where(Item.title == class_title, Collection.kind == "programme", Item.deleted_at.is_(None)))
    return list(db.execute(select(Item, Media).join(Media, Media.item_id == Item.id)
                           .join(Membership, Membership.item_id == Item.id)
                           .where(Membership.collection_item_id.in_(cls), Media.external_ref == ref,
                                  Item.deleted_at.is_(None))).all())


def fix_video(db, actor, apply: bool) -> int:
    source = _lessons(db, WHOLE, RIGHT)
    if not source:
        print("  Intermediate Lessons has no lesson with the Class_272 video: nothing changed.")
        return 0
    length = source[0][1].duration_s
    broken = _lessons(db, PART_TWO, BROKEN)
    for lesson, media in broken:
        print(f"  lesson {lesson.id} {lesson.title}: video {media.external_ref} -> {RIGHT} ({length} s)")
        if apply:
            log_change(db, lesson, actor, {"video": (media.external_ref, RIGHT),
                                           "length (seconds)": (media.duration_s, length)})
            media.external_ref, media.duration_s = RIGHT, length
    if apply:
        db.commit()
    return len(broken)


def pack_date(db, actor, apply: bool) -> int:
    whole = db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Item.title == WHOLE, Collection.kind == "programme", Item.deleted_at.is_(None))).scalars().first()
    if whole is None or whole.published_from is None:
        return 0
    packs = [p for p in db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Item.title == WHOLE, Collection.kind == "collection", Item.deleted_at.is_(None),
        Item.published_from > whole.published_from)).scalars()]
    for pack in packs:
        print(f"  pack {pack.id} {pack.title}: published {pack.published_from:%d %b %Y} -> {whole.published_from:%d %b %Y}")
        if apply:
            log_change(db, pack, actor, {"published from": (pack.published_from, whole.published_from)})
            pack.published_from = whole.published_from
    if apply:
        db.commit()
    return len(packs)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args[0].strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args[0]}.")
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    print(f"Part II lessons given the right video: {fix_video(db, actor, apply)}")
    print(f"Packs given the class's Published date: {pack_date(db, actor, apply)}")
    db.close()


if __name__ == "__main__":
    main()
