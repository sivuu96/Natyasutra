"""Copy the old site's pictures into the new file storage (S3), once (review of 2026-12-09).

The legacy load recorded the old site's files by name, as storage keys legacy/<area>/<file>, but the
files stayed on the old server. The old site kept each picture column in its own folder
(programme/cover_img, programme/share_img, ...), and files of the same name in different folders are
different pictures (a class's cover and its share picture). So this works in two steps:

1. Place: each recorded picture gets the key of its exact old file, legacy/<old folder>/<file>, found
   from the old column it came from (COLUMN_FOLDERS, FIELD_FOLDERS). Where the load made one media
   record stand for several old pictures (the same name used as cover and share), the record is split:
   each use gets a record for its own picture.
2. Copy: each placed picture goes into the bucket under its key, with its web sizes, as an upload does
   (admin/app/uploads.py). Media records get their type, width and height.

Files the old site no longer has are listed with the records that use them (report "missing"), so
they can be fixed or removed in the admin. Audio files and documents are copied only with --all
(found by name), without web sizes. It can run again: placed keys stay put, and files already in the
bucket are skipped.

Usage, on the server (its AWS role writes to the bucket), from /opt/natyasutra/src:
    set -a; . /etc/natyasutra-migrate.env; set +a
    admin/.venv/bin/python db/copy_legacy_files.py --folder /tmp/uploads.zip --bucket <bucket> \\
        --report /tmp/legacy-files.json            # a dry run: says what it would do
    ... the same with --apply                       # places and copies

--folder takes the old site's uploads folder, or the zip of it. It reads the database from
MIGRATE_DATABASE_URL (or DATABASE_URL).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import create_engine, inspect, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "admin"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

LEGACY = "legacy/"
PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

# Where the old site kept each column's pictures, under its uploads folder, in order of preference.
# Worked out on 2026-12-09 from the old database against the uploads folder: each column's files
# are in its own folder. GUESSED: the evidence was thin, so those pictures are listed to check by eye.
COLUMN_FOLDERS = {
    "tb_programme.cover_image": ["programme/cover_img"],
    "tb_programme.banner_img": ["programme/banner_img"],
    "tb_programme.home_page_image": ["programme/home_page_img"],
    "tb_programme.share_img": ["programme/share_img"],
    "tb_programme.music_section_thumb": ["music-channel/cover_img", "programme/cover_img"],
    "tb_freeclass.cover_image": ["freeclass/cover_img"],
    "tb_freeclass.home_page_image": ["freeclass/home_page_img"],
    "tb_freeclass.share_img": ["freeclass/share_img"],
    "tb_music_album.cover_image": ["music-channel/cover_img"],
    "tb_music_album.banner_image": ["music-channel/main_img"],
    "tb_music_album.share_image": ["music-channel/share_img"],
    "tb_product.cover_image": ["product/cover_img"],
    "tb_product.share_image": ["product/share_img"],
    "tb_product.share_img": ["product/share_img"],
    "tb_pages.cover_image": ["page/cover_img"],
    "tb_pages.share_image": ["page/share_img"],
    "tb_latest_updates.cover_image": ["latestupdates"],
    "tb_latest_updates.share_image": ["latestupdates/share-image"],
    "tb_video.custom_video_thumb": ["vimeo", "video"],
    "tb_vgallery.home_page_image": ["videogallery"],
    "tb_category.thumb_image": ["category/cover_img"],
    "tb_category.share_img": ["category/share_img"],
    "tb_category.detailed_page_image": ["category/main_img"],
    "tb_category.mudra_image": ["category/mudra_img", "category/mudra_img-17-06-2022"],
    "tb_category_cover_images": ["category/cover_img"],
}
GUESSED = {"tb_programme.music_section_thumb", "tb_category.thumb_image"}

# Picture keys kept outside cnt_media: (table, column) -> the key's area -> folders.
FIELD_FOLDERS = {
    ("usr_contributor_profiles", "profile_image_key"): {"guru": ["guru/profile_img"],
                                                        "artist": ["musicartist/profile_image"]},
    ("usr_contributor_profiles", "banner_image_key"): {"guru": ["guru/banner_img"]},
    ("usr_contributor_profiles", "share_image_key"): {"guru": ["guru/share_img"],
                                                      "artist": ["musicartist/share_image"]},
    ("usr_contributor_descriptions", "image_key"): {"guru": ["guru/description_img"]},
    ("usr_contributor_categories", "profile_image_key"): {"guru": ["guru/custom_thumb"]},
    ("usr_profiles", "profile_image_key"): {"student": ["student"]},
    ("eng_feedback", "image_key"): {"feedback": ["feedback"]},
    ("txn_shipment", "proof_image_key"): {"delivery": ["delivery_details"]},
    # programmes' share pictures (tb_level.share_img, ninth review, 2026-12-11): their folder is not known
    ("dim_level", "share_image_key"): {"level": ["level/share_img", "level"]},
}
# Fields whose folder is not known: a file found nowhere else is taken by its name when exactly one picture
# in the uploads has it, and listed to check by eye.
BY_NAME_FIELDS = {("dim_level", "share_image_key")}


def uses() -> dict[tuple[str, str], list[str]]:
    """(an item's old table, the role a picture plays on it) -> the old columns it came from."""
    from migrate_legacy_rest import IMAGE_COLUMNS  # the load's own mapping
    found: dict[tuple[str, str], list[str]] = defaultdict(list)
    for table, (_, _, columns) in IMAGE_COLUMNS.items():
        for column, role in columns.items():
            found[(table, role)].append(f"{table}.{column}")
    for column, role in (("thumb_image", "thumbnail"), ("share_img", "share"), ("detailed_page_image", "banner"),
                         ("mudra_image", "gallery")):  # migrate_category_pages
        found[("tb_category", role)].append(f"tb_category.{column}")
    found[("tb_category", "cover")].append("tb_category_cover_images")
    return found


# ---------- the old files ----------

class OldFiles:
    """The old site's uploads, from the folder or its zip. Paths are relative to the uploads folder."""

    def __init__(self, where: Path):
        self.zip = zipfile.ZipFile(where) if where.is_file() else None
        if self.zip:
            names = [i.filename for i in self.zip.infolist() if not i.is_dir()]
            self.prefix = "uploads/" if names and all(n.startswith("uploads/") for n in names) else ""
            relative = [n[len(self.prefix):] for n in names]
        else:
            self.folder = where / "uploads" if (where / "uploads").is_dir() else where
            relative = [p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*") if p.is_file()]
        self.exact = {r.lower(): r for r in relative}
        self.by_name: dict[str, list[str]] = defaultdict(list)
        for r in relative:
            self.by_name[PurePosixPath(r).name.lower()].append(r)

    def find(self, key: str, folders: list[str]) -> str | None:
        """The old file for a key, in the first of the folders that has one of its name."""
        name = PurePosixPath(key).name.lower()
        for folder in folders:
            found = self.exact.get(f"{folder}/{name}".lower())
            if found:
                return found
        return None

    def read(self, relative: str) -> bytes:
        if self.zip:
            return self.zip.read(self.prefix + relative)
        return (self.folder / relative).read_bytes()


def is_picture(key: str) -> bool:
    return PurePosixPath(key).suffix.lower() in PICTURES


# ---------- step 1: place ----------

@dataclass
class MediaPlan:
    media_id: int
    old_key: str
    creator: str | None  # the old column the load made the record for
    # new key (None: no file) -> the uses (item, role, item's old table, item's old id) that show it
    groups: dict[str | None, list[tuple]] = field(default_factory=dict)
    columns: dict[str | None, set[str]] = field(default_factory=dict)


def plan_media(conn, files: OldFiles) -> list[MediaPlan]:
    table_of = uses()
    media = conn.execute(text(
        "SELECT m.item_id, m.storage_key, i.legacy_table FROM cnt_media m JOIN cnt_item i ON i.id = m.item_id "
        "WHERE m.storage_key LIKE 'legacy/%' ORDER BY m.item_id")).all()
    used: dict[int, list[tuple]] = defaultdict(list)
    for row in conn.execute(text(
            "SELECT im.media_id, im.item_id, im.role, i.legacy_table, i.legacy_id FROM cnt_item_media im "
            "JOIN cnt_item i ON i.id = im.item_id JOIN cnt_media m ON m.item_id = im.media_id "
            "WHERE m.storage_key LIKE 'legacy/%' ORDER BY im.item_id, im.role")).all():
        used[int(row.media_id)].append((int(row.item_id), row.role, row.legacy_table, row.legacy_id))
    plans = []
    for media_id, key, creator in media:
        if not is_picture(key):
            continue
        plan = MediaPlan(int(media_id), key, creator)
        for use in used.get(int(media_id)) or [None]:
            columns = (table_of.get((use[2], use[1])) if use else None) or ([creator] if creator else [])
            found = files.find(key, [f for c in columns for f in COLUMN_FOLDERS.get(c, [])])
            new_key = LEGACY + found if found else None
            plan.groups.setdefault(new_key, [])
            if use:
                plan.groups[new_key].append(use)
            plan.columns.setdefault(new_key, set()).update(columns)
        plans.append(plan)
    return plans


def field_folders(area_folders: dict[str, list[str]], area: str) -> list[str]:
    """The folders for a key's area: legacy/artist/x.jpg, or once placed legacy/musicartist/..."""
    return area_folders.get(area) or [f for fs in area_folders.values() for f in fs if f.split("/")[0] == area]


def plan_fields(conn, files: OldFiles) -> list[tuple[str, str, str, str | None, bool]]:
    """(table, column, old key, new key or None, found by name only) for picture keys kept outside cnt_media."""
    plans = []
    schema = inspect(conn)
    for (table, column), area_folders in FIELD_FOLDERS.items():
        if not schema.has_table(table) or column not in {c["name"] for c in schema.get_columns(table)}:
            continue
        for (key,) in conn.execute(text(
                f"SELECT DISTINCT {column} FROM {table} WHERE {column} LIKE 'legacy/%'")).all():
            if is_picture(key):
                found = files.find(key, field_folders(area_folders, key.split("/")[1]))
                by_name = False
                if found is None and (table, column) in BY_NAME_FIELDS:
                    same = [f for f in files.by_name.get(PurePosixPath(key).name.lower(), []) if is_picture(f)]
                    found, by_name = (same[0], True) if len(same) == 1 else (None, False)
                plans.append((table, column, key, LEGACY + found if found else None, by_name))
    return plans


def split_off(conn, plan: MediaPlan, new_key: str, uses_: list[tuple]) -> int:
    """A new media record for the uses that show another old picture than the record they shared."""
    original = conn.execute(text("SELECT slug, title FROM cnt_item WHERE id = :i"), {"i": plan.media_id}).one()
    folder = re.sub(r"[^a-z0-9]+", "-", PurePosixPath(new_key).parent.name.lower()).strip("-")
    base = f"{original.slug}-{folder}"[:180]
    slug, n = base, 1
    while conn.execute(text("SELECT 1 FROM cnt_item WHERE kind = 'media' AND slug = :s"), {"s": slug}).first():
        n += 1
        slug = f"{base}-{n}"
    column = sorted(plan.columns.get(new_key) or {""})[0][:40] or None
    legacy_id = uses_[0][3]
    if column is None or legacy_id is None or conn.execute(text(
            "SELECT 1 FROM cnt_item WHERE legacy_table = :t AND legacy_id = :i"), {"t": column, "i": legacy_id}).first():
        column, legacy_id = None, None
    roles = ", ".join(sorted({u[1] for u in uses_}))
    now = datetime.now()
    conn.execute(text(
        "INSERT INTO cnt_item (kind, slug, title, short_description, status, visibility, language_id, "
        "published_from, published_to, meta_title, meta_description, legacy_table, legacy_id, created_at, "
        "created_by, updated_at, updated_by) "
        "SELECT kind, :slug, :title, short_description, status, visibility, language_id, published_from, "
        "published_to, meta_title, meta_description, :lt, :li, :now, created_by, :now, updated_by "
        "FROM cnt_item WHERE id = :i"),
        {"slug": slug, "title": f"{original.title} ({roles})"[:255], "lt": column, "li": legacy_id, "now": now,
         "i": plan.media_id})
    new_id = conn.execute(text("SELECT id FROM cnt_item WHERE kind = 'media' AND slug = :s"), {"s": slug}).scalar_one()
    conn.execute(text(
        "INSERT INTO cnt_media (item_id, media_type, source, external_ref, storage_key, alt_text, track_type_id) "
        "SELECT :n, media_type, source, external_ref, :k, alt_text, track_type_id FROM cnt_media WHERE item_id = :i"),
        {"n": new_id, "k": new_key, "i": plan.media_id})
    for item_id, role, *_ in uses_:
        conn.execute(text("UPDATE cnt_item_media SET media_id = :n WHERE item_id = :it AND media_id = :m AND role = :r"),
                     {"n": new_id, "it": item_id, "m": plan.media_id, "r": role})
    return int(new_id)


def place(conn, files: OldFiles, apply: bool, report: dict) -> set[str]:
    """Step 1. Returns the keys of the pictures whose old file is known (as they are after placing)."""
    found: set[str] = set()
    for plan in plan_media(conn, files):
        placed = [k for k in plan.groups if k is not None]
        if not placed:
            report["missing"].append({"key": plan.old_key, "media": plan.media_id, "used_by": _users(conn, plan.media_id)})
            continue
        # The record keeps the picture of the column the load made it for, else the one most uses show.
        keep = next((k for k in placed if plan.creator in plan.columns.get(k, ())),
                    max(placed, key=lambda k: len(plan.groups[k])))
        if plan.groups.get(None):  # some uses have no file of their own: they keep showing this record
            report["missing"].append({"key": plan.old_key, "media": plan.media_id, "partly": True,
                                      "used_by": [f"item {u[0]} ({u[1]})" for u in plan.groups[None]]})
        if keep != plan.old_key:
            report["placed"].append({"media": plan.media_id, "from": plan.old_key, "to": keep})
            if apply:
                conn.execute(text("UPDATE cnt_media SET storage_key = :k WHERE item_id = :i"),
                             {"k": keep, "i": plan.media_id})
        for new_key in placed:
            found.add(new_key)
            if plan.columns.get(new_key, set()) & GUESSED:
                report["check_by_eye"].append({"media": plan.media_id, "key": new_key})
            if new_key != keep:
                entry = {"media": plan.media_id, "to": new_key,
                         "uses": [f"item {u[0]} ({u[1]})" for u in plan.groups[new_key]]}
                if apply:
                    entry["new_media"] = split_off(conn, plan, new_key, plan.groups[new_key])
                report["split"].append(entry)
    for table, column, old_key, new_key, by_name in plan_fields(conn, files):
        if new_key is None:
            report["missing"].append({"key": old_key, "used_by": [f"{table}.{column}"]})
            continue
        found.add(new_key)
        if by_name:
            report["check_by_eye"].append({"field": f"{table}.{column}", "key": new_key})
        if new_key != old_key:
            report["placed"].append({"field": f"{table}.{column}", "from": old_key, "to": new_key})
            if apply:
                conn.execute(text(f"UPDATE {table} SET {column} = :n WHERE {column} = :o"), {"n": new_key, "o": old_key})
    return found


def _users(conn, media_id: int) -> list[str]:
    """Where a picture shows: as an item's image, or as a photo in a gallery."""
    shown = [f"{r.kind} {r.id} {r.title} ({r.role})" for r in conn.execute(text(
        "SELECT i.id, i.kind, i.title, im.role FROM cnt_item_media im JOIN cnt_item i ON i.id = im.item_id "
        "WHERE im.media_id = :m ORDER BY i.id"), {"m": media_id}).all()]
    shown += [f"{r.kind} {r.id} {r.title} (photo)" for r in conn.execute(text(
        "SELECT i.id, i.kind, i.title FROM cnt_membership ms JOIN cnt_item i ON i.id = ms.collection_item_id "
        "WHERE ms.item_id = :m ORDER BY i.id"), {"m": media_id}).all()]
    return shown or [f"media {media_id}, not used anywhere"]


# ---------- step 2: copy ----------

def other_files(conn, files: OldFiles, include_all: bool, report: dict) -> dict[str, str]:
    """Audio files and documents (cnt_media keys that are not pictures): key -> old file, with --all."""
    chosen = {}
    for media_id, title, key in conn.execute(text(
            "SELECT m.item_id, i.title, m.storage_key FROM cnt_media m JOIN cnt_item i ON i.id = m.item_id "
            "WHERE m.storage_key LIKE 'legacy/%' ORDER BY m.item_id")).all():
        if is_picture(key):
            continue
        candidates = files.by_name.get(PurePosixPath(key).name.lower(), [])
        if not candidates:
            report["missing"].append({"key": key, "media": int(media_id), "used_by": [title]})
        elif not include_all:
            report["skipped_not_picture"].append(key)
        elif len(candidates) > 1:
            report["unclear"].append({"key": key, "files": candidates[:5]})
        else:
            chosen[key] = candidates[0]
    return chosen


def copy(engine, files: OldFiles, store, todo: dict[str, str], apply: bool, report: dict) -> None:
    """Copy each key's old file (todo: key -> old file), committing after each."""
    from app.content import ValidationError
    from app.uploads import make_web_sizes

    for key, relative in sorted(todo.items()):
        if not apply:
            report["copied"].append({"key": key, "from": relative, "dry_run": True})
            continue
        picture = is_picture(key)
        with engine.begin() as conn:
            sized = conn.execute(text("SELECT 1 FROM cnt_media WHERE storage_key = :k AND width IS NULL"),
                                 {"k": key}).first() is None
            if store.exists(key) and (sized or not picture):
                report["already_there"].append(key)
                continue
            data = files.read(relative)
            content_type = (PICTURES.get(PurePosixPath(key).suffix.lower()) or mimetypes.guess_type(key)[0]
                            or "application/octet-stream")
            if picture:
                try:
                    facts = make_web_sizes(store, key, data)
                except ValidationError as exc:
                    report["not_a_picture"].append({"key": key, "why": str(exc)})
                    continue
                conn.execute(text("UPDATE cnt_media SET mime_type = :m, width = :w, height = :h WHERE storage_key = :k"),
                             {"m": facts.mime_type, "w": facts.width, "h": facts.height, "k": key})
            store.write(key, data, content_type)  # the original last: present means finished
            report["copied"].append({"key": key, "from": relative})


def run(engine, files: OldFiles, store, *, apply: bool, include_all: bool = False) -> dict:
    report: dict[str, list] = {name: [] for name in (
        "placed", "split", "check_by_eye", "copied", "already_there", "missing", "unclear", "skipped_not_picture",
        "not_a_picture")}
    with engine.begin() as conn:  # placing is all or nothing
        pictures = place(conn, files, apply, report)
        others = other_files(conn, files, include_all, report)
    todo = {key: files.exact[key[len(LEGACY):].lower()] for key in pictures}
    copy(engine, files, store, {**todo, **others}, apply, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True, help="the old site's uploads folder, or its zip")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--all", action="store_true", help="also audio files and documents")
    parser.add_argument("--apply", action="store_true", help="place and copy (without it, a dry run)")
    parser.add_argument("--report", help="write the report here (JSON)")
    args = parser.parse_args()

    url = os.environ.get("MIGRATE_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        print("Set MIGRATE_DATABASE_URL (or DATABASE_URL).", file=sys.stderr)
        return 2
    where = Path(args.folder)
    if not where.exists():
        print(f"{where} is not there.", file=sys.stderr)
        return 2
    from app.uploads import S3Storage
    store = S3Storage(args.bucket, args.region) if args.apply else None
    report = run(create_engine(url), OldFiles(where), store, apply=args.apply, include_all=args.all)
    summary = {name: len(rows) for name, rows in report.items()}
    print(("Done" if args.apply else "Dry run, would do") + f": {summary}")
    if args.report:
        Path(args.report).write_text(json.dumps({"summary": summary, **report}, indent=2), encoding="utf-8")
        print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
