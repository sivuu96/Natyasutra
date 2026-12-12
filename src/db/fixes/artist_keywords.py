"""One-off data change: the old site's search keywords for artists become their tags (decided 2026-12-12).

Classes, art forms and programmes got their old keywords as tags when they were loaded. Artists had no
tags then, so theirs stayed in the old database; artist_keywords.csv beside this file holds them (41 gurus
and music artists, from tb_guru_basics and tb_music_artist). Each artist gets the keywords as tags, added to
any typed already. An artist kept twice on the old site (merged here) gets both records' keywords.

Tags are for the site's own search; search engines are not given them. Each change is in the artist's
history under the account given. A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/artist_keywords.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/artist_keywords.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import select, text  # noqa: E402

from app import items, people  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Account, Contributor  # noqa: E402
from app.web import audit  # noqa: E402

CSV = HERE / "artist_keywords.csv"


def keywords_by_artist(db, rows) -> dict[int, list[str]]:
    """Artist id (the record kept, after merging) -> the keywords from the old site, in order, each once."""
    found: dict[int, list[str]] = {}
    for row in rows:
        artist_id = db.execute(text("SELECT id FROM usr_contributors WHERE legacy_table = :t AND legacy_id = :i"),
                               {"t": row["legacy_table"], "i": int(row["legacy_id"])}).scalar()
        person = db.get(Contributor, artist_id) if artist_id else None
        while person is not None and person.merged_into_id:
            person = db.get(Contributor, person.merged_into_id)
        if person is None or person.deleted_at is not None:
            continue
        found.setdefault(person.id, []).extend(items.typed_tags(row["keywords"]))
    return found


def add_keywords(db, actor, apply: bool, rows) -> int:
    changed = 0
    for artist_id, words in sorted(keywords_by_artist(db, rows).items()):
        person = db.get(Contributor, artist_id)
        before = people.contributor_tags(db, artist_id)
        have = {items.tag_slug(t) for t in before.split(", ") if t}
        new = [w for w in items.typed_tags(", ".join(words)) if items.tag_slug(w) not in have]
        if not new:
            continue
        changed += 1
        print(f"  {person.display_name} (artist {artist_id}): {len(new)} tags, such as {', '.join(new[:3])}")
        if apply:
            change = people.set_contributor_tags(db, person, ", ".join([t for t in before.split(", ") if t] + new))
            if change:
                audit(db, actor, "contributor.update", "contributor", person.id,
                      before={"tags": change[0]}, after={"tags": change[1]})
    if apply:
        db.commit()
    return changed


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args[0].strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args[0]}.")
    with open(CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    print(f"Artists given their old keywords as tags: {add_keywords(db, actor, apply, rows)}")
    db.close()


if __name__ == "__main__":
    main()
