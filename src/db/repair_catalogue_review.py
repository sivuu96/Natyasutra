"""Repair: apply the first catalogue review (catalogue_review.py) to a database loaded before it.

Moves each class's practice audio to its class, turns the old free classes (and the free Culture
class "India: Our Heritage, Our Pride") into free video playlists, deletes the Neela Varnam draft,
gives live items the date they went live on the old site, publishes the teacher and artist pages
that were public, gives each class trailer its YouTube link, makes the old site's long pages
articles with headings, fills the Latest list from the old site's What's new, gives programmes their old web
addresses and hides old leftover art forms and programmes, gives gurus, artists and programmes
the old site's search-engine title and description, puts the gallery sections in the old site's order,
gives the video gallery's Instagram reels their links, gives music categories their old web
addresses and search-engine text, merges the two people the old site kept twice, and sorts artists
into kinds (Dance, Music, Beyond Dance) with their main art form and guru level. Needs
020_catalogue_review.sql, 021_second_review.sql, 022_programme_addresses.sql, 023_third_review.sql,
024_dance_music_galleries.sql and 025_artists.sql applied first
(db/migrate.py; the deploy does it). A second run changes nothing. One transaction.

Usage (from the src/ folder):
    LEGACY_DATABASE_URL=... DATABASE_URL=... python db/repair_catalogue_review.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalogue_review  # noqa: E402


def run(legacy_url: str, target_url: str):
    with create_engine(legacy_url).connect() as legacy, create_engine(target_url).begin() as target:
        return catalogue_review.apply(legacy, target), catalogue_review.notes(target)


def main() -> int:
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    counts, notes = run(legacy_url, target_url)
    print("Done. " + (", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "Nothing to change."))
    print("To look at: " + ", ".join(f"{k}: {v}" for k, v in notes.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
