"""Repair: give the audio on videos the file names the second legacy load dropped.

The first version of migrate_legacy_rest.py kept tb_music.url only when it was a web link. Almost
every row holds a bare file name instead ('Sivoham.mp3', a file on the old server), so those audio
rows were loaded with no file at all. This sets storage_key = legacy/audio/<file> and source =
'upload' on them, as the corrected load does.

It only touches audio rows loaded from tb_music that still have neither a file nor a link, so a
second run changes nothing. One transaction.

Usage (from the src/ folder):
    LEGACY_DATABASE_URL=... DATABASE_URL=... python db/repair_video_audio.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import legacy_rules as r  # noqa: E402
from migrate_legacy_rest import _file_key  # noqa: E402

UPDATE = text(
    "UPDATE cnt_media m JOIN cnt_item i ON i.id = m.item_id "
    "SET m.source = 'upload', m.storage_key = :k "
    "WHERE i.legacy_table = 'tb_music' AND i.legacy_id = :id AND m.media_type = 'audio' "
    "AND m.storage_key IS NULL AND m.external_ref IS NULL")


def run(legacy_url: str, target_url: str) -> int:
    with create_engine(legacy_url).connect() as legacy:
        params = [{"id": int(row.id), "k": _file_key("audio", name)}
                  for row in legacy.execute(text("SELECT id, url FROM tb_music"))
                  if (name := r.bare_file_name(row.url))]
    changed = 0
    with create_engine(target_url).begin() as target:
        for p in params:
            changed += target.execute(UPDATE, p).rowcount
    return changed


def main() -> int:
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    print(f"Done. {run(legacy_url, target_url)} audio rows given their file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
