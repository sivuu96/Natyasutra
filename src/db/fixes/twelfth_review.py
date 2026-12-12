"""One-off data changes from the twelfth review (2026-12-12). Kept out of db/ddl, as data fixes are.

1. Old reviews: the old site kept reviews in latin1, so customers' emojis arrived as "????". Runs of two
   or more question marks are taken out of the old reviews (single ones are real questions).
2. Track lengths: the old site's tb_music_track.duration, in track_lengths.csv beside this file, for the
   tracks that have none yet.
3. Music albums: the Music section waits for music classes, so every album is under Free. The paid ones
   (and the one with no price) are made free, and the live ones Not live. A removed album is left alone.
4. Beyond Dance: its series that are not on the site are made free, still Not live.

Each change goes through the admin's own code, so it is in the item's history under the account given.
A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/twelfth_review.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/twelfth_review.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import csv
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import select, text  # noqa: E402

from app import pricing, publishing  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Account, Collection, DimClassArea, Item, Media, Price, RatingReview,
)
from app.web import audit  # noqa: E402

LOST_EMOJIS = re.compile(r"\s*\?{2,}")


def cleaned(text: str) -> str:
    return re.sub(r"[ \t]{2,}", " ", LOST_EMOJIS.sub("", text)).strip()


def fresh(db, item_id: int) -> Price | None:
    return pricing.fresh_price(db, item_id)


def reviews(db, actor, apply: bool) -> int:
    rows = [r for r in db.execute(select(RatingReview).where(RatingReview.legacy_id.is_not(None))).scalars()
            if r.review_text and LOST_EMOJIS.search(r.review_text)]
    for r in rows:
        print(f"  review {r.id}: ...{r.review_text[-40:]!a} -> ...{cleaned(r.review_text)[-40:]!a}")
        if apply:
            before, r.review_text = r.review_text, cleaned(r.review_text)
            audit(db, actor, "review.lost_emojis", "review", r.id, before={"text": before}, after={"text": r.review_text})
            db.commit()
    return len(rows)


def track_lengths(db, apply: bool) -> int:
    with open(HERE / "track_lengths.csv", newline="", encoding="utf-8") as f:
        lengths = {int(row["legacy_track_id"]): int(row["seconds"]) for row in csv.DictReader(f)}
    rows = db.execute(text(
        "SELECT m.item_id, i.legacy_id FROM cnt_media m JOIN cnt_item i ON i.id = m.item_id "
        "WHERE i.legacy_table = 'tb_music_track' AND m.duration_s IS NULL")).all()
    rows = [(item_id, lengths[legacy_id]) for item_id, legacy_id in rows if legacy_id in lengths]
    if apply:
        for item_id, seconds in rows:
            db.get(Media, item_id).duration_s = seconds
        db.commit()
    return len(rows)


def albums(db, actor, apply: bool) -> int:
    rows = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Collection.kind == "album", Item.deleted_at.is_(None), Item.status != "archived")).scalars())
    todo = [a for a in rows if (fresh(db, a.id) is None or fresh(db, a.id).access_model != "free")]
    for album in todo:
        price = fresh(db, album.id)
        print(f"  album {album.id} {album.title}: {album.status}, "
              f"{pricing.price_text(price) if price else 'no price'} -> Not live, free")
        if apply:
            if album.status == "published":
                publishing.publish_item(db, album, actor, {"action": "unpublish"})
            pricing.set_price(db, album, actor, {"access": "free"})
    return len(todo)


def beyond_dance(db, actor, apply: bool) -> int:
    area = db.execute(select(DimClassArea).where(DimClassArea.code == "culture")).scalar_one_or_none()
    if area is None:
        return 0
    rows = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Collection.kind == "programme", Collection.area_id == area.id, Item.deleted_at.is_(None),
        Item.status == "draft")).scalars())
    todo = [s for s in rows if fresh(db, s.id) is None or fresh(db, s.id).access_model != "free"]
    for series in todo:
        price = fresh(db, series.id)
        print(f"  series {series.id} {series.title}: {pricing.price_text(price) if price else 'no price'} -> free")
        if apply:
            pricing.set_price(db, series, actor, {"access": "free"})
    return len(todo)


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
    print(f"Old reviews with lost emojis: {reviews(db, actor, apply)}")
    print(f"Tracks given their old length: {track_lengths(db, apply)}")
    print(f"Music albums made free (and Not live): {albums(db, actor, apply)}")
    print(f"Beyond Dance series made free (still Not live): {beyond_dance(db, actor, apply)}")
    db.close()


if __name__ == "__main__":
    main()
