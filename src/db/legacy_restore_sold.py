"""Bring back, into the new export, the classes and albums its cleanup removed that customers bought.

The full export of 8 December 2026 was cleaned up by the old site's team: 81 classes and 6 albums are
gone. Customers bought some of them (the Gita Govinda ashtapadi parts, Neela Varnam ...), and some still
have access, until 2028. The business decided (2026-12-08) that those come back as removed items: not on
the site, not for sale, but there, so every order stays whole and every customer keeps what they paid
for. This copies them, with what makes them up, from the first export (studio/existing-app/db.sql),
into the new export's database, before the loads run:

- a class (tb_programme): its description sections, video links, teachers, prices, practice audio and
  revenue split settings (with their lines);
- an album (tb_music_album): its tracks, artists, categories and prices.

Only rows the new export does not have are copied (by id), so nothing the cleanup changed is undone.
Each restored class and album is listed in zz_restored_for_orders, which db/migrate_legacy_sales.py
reads to mark them removed once everything is loaded. Safe to run again: a second run copies nothing.

Usage (from the src/ folder, after the new export is loaded into LEGACY_DATABASE_URL and the first
export into OLD_LEGACY_DATABASE_URL, and before db/migrate_legacy.py):
    LEGACY_DATABASE_URL=mysql+pymysql://user:pass@host/natya_legacy \\
    OLD_LEGACY_DATABASE_URL=mysql+pymysql://user:pass@host/natya_legacy_old \\
    python db/legacy_restore_sold.py
"""

from __future__ import annotations

import os
import sys
from collections import Counter

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

# What makes up a class or an album: (table, the column that points at it, extra condition).
CLASS_PARTS = (
    ("tb_programme_description", "item_id", "item_type = 1"),
    ("tb_programme_video", "programme_id", None),
    ("tb_programme_artist", "programme_id", None),
    ("tb_cost_package", "item_id", "item_type = '1'"),
    ("tb_music", "item_id", "item_type = 1"),
    ("tb_revenue_settings_new", "product_id", "item_type = 1"),
)
ALBUM_PARTS = (
    ("tb_music_track", "album_id", None),
    ("tb_music_album_artist", "album_id", None),
    ("tb_music_album_category", "album_id", None),
    ("tb_music_package", "album_id", None),
)
RESTORED = "zz_restored_for_orders"


def _columns(conn: Connection, table: str) -> list[str]:
    return [row[0] for row in conn.execute(text(f"SHOW COLUMNS FROM `{table}`"))]


def _ids(conn: Connection, sql: str) -> set[int]:
    return {int(row[0]) for row in conn.execute(text(sql)) if row[0] is not None}


def _copy(old: Connection, new: Connection, table: str, where: str, params: dict, counts: Counter) -> list[int]:
    """Copy the old rows matching `where` that the new export does not have. Return the ids copied."""
    columns = _columns(new, table)
    if columns != _columns(old, table):
        raise RuntimeError(f"{table} has different columns in the two exports; stop and compare them.")
    present = _ids(new, f"SELECT id FROM `{table}`")
    rows = [dict(r) for r in old.execute(text(f"SELECT * FROM `{table}` WHERE {where}"), params).mappings()]
    rows = [r for r in rows if int(r["id"]) not in present]
    if rows:
        names = ", ".join(f"`{c}`" for c in columns)
        values = ", ".join(f":{c}" for c in columns)
        new.execute(text(f"INSERT INTO `{table}` ({names}) VALUES ({values})"), rows)
        counts[table] += len(rows)
    return [int(r["id"]) for r in rows]


def restore(old: Connection, new: Connection) -> Counter:
    counts: Counter = Counter()
    # the exports hold zero dates ('0000-00-00'), as the dump itself allows them
    new.execute(text("SET SESSION sql_mode = 'NO_AUTO_VALUE_ON_ZERO'"))
    new.execute(text(f"CREATE TABLE IF NOT EXISTS {RESTORED} (legacy_table VARCHAR(40) NOT NULL, "
                     "legacy_id INT NOT NULL, PRIMARY KEY (legacy_table, legacy_id))"))
    for table, item_type, parts, owner in (("tb_programme", "1", CLASS_PARTS, "programme"),
                                           ("tb_music_album", "4", ALBUM_PARTS, "album")):
        bought = _ids(new, f"SELECT DISTINCT item_id FROM tb_purchase_items WHERE item_type = '{item_type}'")
        missing = sorted(bought - _ids(new, f"SELECT id FROM `{table}`"))
        if not missing:
            continue
        found = _copy(old, new, table, "id IN :ids", {"ids": tuple(missing)}, counts)
        lost = sorted(set(missing) - set(found))
        if lost:
            counts[f"{owner}_bought_but_in_neither_export"] += len(lost)
            print(f"{table}: bought but in neither export: {lost}", file=sys.stderr)
        for legacy_id in found:
            new.execute(text(f"INSERT IGNORE INTO {RESTORED} (legacy_table, legacy_id) VALUES (:t, :i)"),
                        {"t": table, "i": legacy_id})
        restored = sorted(_ids(new, f"SELECT legacy_id FROM {RESTORED} WHERE legacy_table = '{table}'"))
        if not restored:
            continue
        for part, column, condition in parts:
            where = f"`{column}` IN :ids" + (f" AND {condition}" if condition else "")
            _copy(old, new, part, where, {"ids": tuple(restored)}, counts)
        if table == "tb_programme":
            settings = _ids(new, "SELECT id FROM tb_revenue_settings_new WHERE item_type = 1 AND product_id IN "
                                 f"(SELECT legacy_id FROM {RESTORED} WHERE legacy_table = 'tb_programme')")
            if settings:
                _copy(old, new, "tb_revenue_settings_new_head_split", "revenue_settings_new_id IN :ids",
                      {"ids": tuple(settings)}, counts)
            # the videos those classes link to, if the cleanup removed any
            videos = _ids(new, "SELECT DISTINCT video_id FROM tb_programme_video WHERE programme_id IN "
                               f"(SELECT legacy_id FROM {RESTORED} WHERE legacy_table = 'tb_programme')")
            if videos:
                _copy(old, new, "tb_video", "id IN :ids", {"ids": tuple(videos)}, counts)
    return counts


def main() -> int:
    new_url, old_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("OLD_LEGACY_DATABASE_URL")
    if not new_url or not old_url:
        print("Set LEGACY_DATABASE_URL (the new export) and OLD_LEGACY_DATABASE_URL (the first export)",
              file=sys.stderr)
        return 2
    with create_engine(old_url).connect() as old, create_engine(new_url).begin() as new:
        counts = restore(old, new)
    print("Restored:", dict(counts) if counts else "nothing (already done)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
