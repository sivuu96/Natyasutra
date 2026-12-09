"""Copy the old site's pictures into the new file storage (S3), once (review of 2026-12-09).

The legacy load recorded the old site's files by name, as storage keys legacy/<area>/<file> (covers,
banners, gallery photos, guru pictures, ...), but the files themselves stayed on the old server. This
copies them from a folder holding the old site's uploads (unzipped) into the bucket, under the same
keys, and makes each picture's web sizes as an upload does (admin/app/uploads.py). Pictures stored
in cnt_media also get their type, width and height.

Which keys: every value starting with legacy/ in any storage_key or *image_key column of the
database. Which file: the one in the folder with the same file name. When several files share the
name, the one whose folder path mentions the key's area (guru, gallery, ...) is used; otherwise the
key is listed as unclear and skipped. The report lists what was copied, missing and unclear.

Pictures only, unless --all (then audio files and documents are copied too, without web sizes).
Files already in the bucket are skipped, so it can run again after adding missing files.

Usage, on the server (its AWS role writes to the bucket), from /opt/natyasutra/src:
    set -a; . /etc/natyasutra-migrate.env; set +a
    admin/.venv/bin/python db/copy_legacy_files.py --folder /tmp/old-uploads --bucket <bucket> \\
        --report /tmp/legacy-files.json            # a dry run: says what it would copy
    ... the same with --apply                       # copies

It reads the database from MIGRATE_DATABASE_URL (or DATABASE_URL).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "admin"))

PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def legacy_keys(conn) -> set[str]:
    columns = conn.execute(text(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND (column_name = 'storage_key' OR column_name LIKE '%image_key')")).all()
    keys: set[str] = set()
    for table, column in columns:
        keys.update(r[0] for r in conn.execute(text(
            f"SELECT DISTINCT `{column}` FROM `{table}` WHERE `{column}` LIKE 'legacy/%'")).all())
    return keys


def index_folder(folder: Path) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = defaultdict(list)
    for path in folder.rglob("*"):
        if path.is_file():
            found[path.name.lower()].append(path)
    return found


def pick(key: str, files: dict[str, list[Path]], folder: Path) -> tuple[Path | None, str]:
    """The file for a key legacy/<area>/<name>: (path, '') or (None, why)."""
    parts = key.split("/", 2)
    if len(parts) < 3:
        return None, "not a legacy/<area>/<file> key"
    area, name = parts[1], parts[2]
    candidates = files.get(Path(name).name.lower(), [])
    if not candidates:
        return None, "missing"
    if len(candidates) == 1:
        return candidates[0], ""
    near = [p for p in candidates if area.lower() in str(p.relative_to(folder)).lower()]
    if len(near) == 1:
        return near[0], ""
    return None, "unclear: " + ", ".join(str(p.relative_to(folder)) for p in candidates[:5])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True, help="the old site's uploads, unzipped")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--all", action="store_true", help="also audio files and documents")
    parser.add_argument("--apply", action="store_true", help="copy (without it, a dry run)")
    parser.add_argument("--report", help="write the report here (JSON)")
    args = parser.parse_args()

    from app.content import ValidationError
    from app.uploads import S3Storage, make_web_sizes

    url = os.environ.get("MIGRATE_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        print("Set MIGRATE_DATABASE_URL (or DATABASE_URL).", file=sys.stderr)
        return 2
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"{folder} is not a folder.", file=sys.stderr)
        return 2
    engine = create_engine(url)
    store = S3Storage(args.bucket, args.region) if args.apply else None
    files = index_folder(folder)
    report: dict[str, list] = {"copied": [], "already_there": [], "skipped_not_picture": [], "missing": [],
                               "unclear": [], "not_a_picture": []}
    with engine.begin() as conn:
        keys = sorted(legacy_keys(conn))
        for key in keys:
            suffix = Path(key).suffix.lower()
            picture = suffix in PICTURES
            if not picture and not args.all:
                report["skipped_not_picture"].append(key)
                continue
            path, why = pick(key, files, folder)
            if path is None:
                report["missing" if why == "missing" else "unclear"].append({"key": key, "why": why})
                continue
            if not args.apply:
                report["copied"].append({"key": key, "from": str(path.relative_to(folder)), "dry_run": True})
                continue
            if store.exists(key):
                report["already_there"].append(key)
                continue
            data = path.read_bytes()
            content_type = PICTURES.get(suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if picture:
                try:
                    facts = make_web_sizes(store, key, data)
                except ValidationError as exc:
                    report["not_a_picture"].append({"key": key, "why": str(exc)})
                    continue
                conn.execute(text("UPDATE cnt_media SET mime_type = :m, width = :w, height = :h WHERE storage_key = :k"),
                             {"m": facts.mime_type, "w": facts.width, "h": facts.height, "k": key})
            store.write(key, data, content_type)  # the original last: present means finished
            report["copied"].append({"key": key, "from": str(path.relative_to(folder))})
    summary = {name: len(rows) for name, rows in report.items()}
    print(("Copied" if args.apply else "Would copy") + f": {summary}")
    if args.report:
        Path(args.report).write_text(json.dumps({"summary": summary, **report}, indent=2), encoding="utf-8")
        print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
