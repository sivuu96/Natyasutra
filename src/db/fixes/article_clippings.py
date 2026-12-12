"""One-off: the old site's newspaper clippings (PDFs) for Media coverage (review of 2026-12-13).

The old site kept a PDF of each piece of media coverage in its uploads/media folder. article_clippings.csv
beside this file lists them: the old article's number and the file's name (21). Each PDF is copied from the
old site's uploads folder (or the zip of it) into file storage under legacy/media/<file name>, and the
article's clipping is set to it. A file already in storage is not copied again; an article that already
has a clipping is left alone. A second run finds nothing to do.

Usage (from the src/ folder; on the server its AWS role writes to the bucket):
    DATABASE_URL=... python db/fixes/article_clippings.py anitha@invis.in --folder /tmp/uploads.zip --bucket <bucket>
    ... the same with --apply                       # copies and sets them
On a developer's machine, leave out --bucket to use the local storage folder.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import select, text  # noqa: E402

from app import uploads  # noqa: E402
from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Account, Article, Item  # noqa: E402

LIST = HERE / "article_clippings.csv"


class Source:
    """The old uploads folder, or the zip of it: the files under its media folder, by name."""

    def __init__(self, path: str):
        self.zip = zipfile.ZipFile(path) if path.lower().endswith(".zip") else None
        self.folder = None if self.zip else Path(path)
        if self.zip:
            self.names = {n.rsplit("/", 1)[-1]: n for n in self.zip.namelist() if "/media/" in f"/{n}"}

    def read(self, name: str) -> bytes | None:
        if self.zip:
            return self.zip.read(self.names[name]) if name in self.names else None
        for path in (self.folder / "media" / name, self.folder / "uploads" / "media" / name):
            if path.is_file():
                return path.read_bytes()
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("actor")
    parser.add_argument("--folder", required=True)
    parser.add_argument("--bucket", default="")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    store = uploads.S3Storage(args.bucket, args.region) if args.bucket else uploads.storage()
    if store is None:
        sys.exit("No file storage: give --bucket.")
    source = Source(args.folder)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args.actor.strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args.actor}.")
    with open(LIST, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    print("Changing:" if args.apply else "Would change (run with --apply to do it):")
    done = copied = 0
    missing = []
    for row in rows:
        item_id = db.execute(text("SELECT id FROM cnt_item WHERE legacy_table = 'tb_latest_updates' AND legacy_id = :i "
                                  "AND kind = 'article' AND deleted_at IS NULL"), {"i": int(row["update_id"])}).scalar()
        article = db.get(Article, item_id) if item_id else None
        if article is None or article.clipping_key:
            continue
        key = f"{uploads.LEGACY}media/{row['file']}"
        there = store.exists(key)
        data = None if there else source.read(row["file"])
        if not there and (data is None or not data.startswith(b"%PDF")):
            missing.append(row["file"])
            continue
        item = db.get(Item, item_id)
        print(f"  {item.title[:60]}: {row['file'][:50]}{'' if there else ' (copied)'}")
        done += 1
        copied += 0 if there else 1
        if args.apply:
            if not there:
                store.write(key, data, "application/pdf")
            article.clipping_key = key
            log_change(db, item, actor, {"clipping": (None, key)})
            db.commit()
    for name in missing:
        print(f"  NOT FOUND in the folder: {name}")
    print(f"Clippings set: {done} ({copied} copied into storage), not found: {len(missing)}")
    db.close()


if __name__ == "__main__":
    main()
