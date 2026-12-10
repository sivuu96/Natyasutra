"""Load the legacy CodeIgniter data (MySQL) into the new model (MySQL).

Usage (from the src/ folder, against an EMPTY target that already has db/ddl applied):
    LEGACY_DATABASE_URL=mysql+pymysql://user:pass@host/legacy_db \
    DATABASE_URL=mysql+pymysql://user:pass@host/natyasutra \
    python db/migrate_legacy.py --report migration-report.json

The legacy database is the loaded studio/existing-app/db.sql dump.

Safety:
- Refuses to run if the target already holds migrated accounts (legacy_source set),
  so a second run can't duplicate data. Restore an empty database to re-run.
- Everything runs in one transaction. A failure rolls the whole load back.
- The report lists every exclusion, every held row, and every row that needed a
  judgement call, so the content team can check them before go-live.

Business rules come from db/legacy_rules.py and studio/docs/content-model.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

sys.path.insert(0, str(Path(__file__).parent))
import legacy_rules as r  # noqa: E402


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    excluded: list[dict] = field(default_factory=list)
    held: list[dict] = field(default_factory=list)
    review: list[dict] = field(default_factory=list)

    def exclude(self, table: str, legacy_id, reason: str) -> None:
        self.excluded.append({"table": table, "legacy_id": legacy_id, "reason": reason})

    def hold(self, table: str, legacy_id, reason: str) -> None:
        self.held.append({"table": table, "legacy_id": legacy_id, "reason": reason})

    def flag(self, table: str, legacy_id, note: str) -> None:
        self.review.append({"table": table, "legacy_id": legacy_id, "note": note})


def rows(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def insert(conn: Connection, sql: str, **params) -> int:
    return conn.execute(text(sql), params).lastrowid


# --------------------------------------------------------------------------
# Accounts (auth tables)
# --------------------------------------------------------------------------

def migrate_accounts(legacy: Connection, target: Connection, rep: Report) -> int:
    """tb_admin and tb_student become accounts. Return the account that stands for the old site's admin.

    The old site's admin logins are kept as records, with no role, so nobody signs in with them: the
    staff who sign in are the ones in SEED_ADMINS (business answer, 2026-12-08). The old superadmin's
    account is the one loaded content is attributed to.

    Students become customers, without passwords. Staff test accounts (legacy_rules.INTERNAL_EMAIL_DOMAINS)
    are left out. One email registered twice becomes one account (legacy_rules.student_aliases)."""
    old_admin_id = None
    for admin in rows(legacy, "SELECT id, email, user_type, status FROM tb_admin ORDER BY id"):
        email = (admin["email"] or "").strip().lower()
        if not email:
            rep.exclude("tb_admin", admin["id"], "no email")
            continue
        account_id = insert(
            target,
            "INSERT INTO usr_accounts (email, status, legacy_source, legacy_id) "
            "VALUES (:email, 'suspended', 'tb_admin', :legacy_id)",
            email=email, legacy_id=admin["id"],
        )
        rep.counts["accounts_old_admin"] += 1
        if old_admin_id is None and str(admin["user_type"]) == "1":
            old_admin_id = account_id
    if old_admin_id is None:
        raise RuntimeError("No superadmin found in tb_admin. Stop and check the source.")

    students = rows(legacy, "SELECT id, email, status, added_on FROM tb_student ORDER BY id")
    aliases = r.student_aliases(students)
    for student in students:
        email = (student["email"] or "").strip().lower()
        if not email:
            rep.exclude("tb_student", student["id"], "no email")
            continue
        if r.is_internal_email(email):
            rep.exclude("tb_student", student["id"], "staff test account (business answer, 2026-12-08)")
            continue
        if aliases[int(student["id"])] != int(student["id"]):
            rep.flag("tb_student", student["id"], f"same email as student {aliases[int(student['id'])]}: "
                                                  "merged into that account")
            rep.counts["accounts_customer_merged"] += 1
            continue
        # Status meanings for students are not confirmed, so every migrated customer
        # starts as pending. They verify by email before they can sign in.
        account_id = target.execute(text("SELECT id FROM usr_accounts WHERE email = :e"), {"e": email}).scalar()
        if account_id is None:
            account_id = insert(
                target,
                "INSERT INTO usr_accounts (email, status, legacy_source, legacy_id) "
                "VALUES (:email, 'pending', 'tb_student', :legacy_id)",
                email=email, legacy_id=student["id"],
            )
        else:
            rep.flag("tb_student", student["id"], "email already has an account (an old admin login): "
                                                  "the customer role is added to it")
        target.execute(
            text("INSERT INTO usr_account_roles (account_id, role) VALUES (:a, 'customer')"),
            {"a": account_id},
        )
        rep.counts["accounts_customer"] += 1
    rep.flag("tb_student", None, "legacy passwords are not migrated. Customers sign in with a code sent to their email")
    return old_admin_id


# Staff who sign in to the admin by emailed PIN, added in addition to the legacy admin.
# Everyone signs in by emailed PIN; no one has a password.
SEED_ADMINS = {
    "sudheesh@invis.in": "admin",
    "anitha@invis.in": "superadmin",
    "saju@invis.in": "admin",
}


def ensure_admin_accounts(target: Connection, accounts: dict[str, str], rep: Report) -> None:
    """Create or update staff accounts with the given role. Safe to run more than once."""
    for email, role in accounts.items():
        email = email.strip().lower()
        account_id = target.execute(
            text("SELECT id FROM usr_accounts WHERE email = :e"), {"e": email}).scalar()
        if account_id is None:
            account_id = insert(
                target,
                "INSERT INTO usr_accounts (email, status, legacy_source) VALUES (:e, 'active', 'seed')",
                e=email,
            )
            rep.counts["accounts_seeded"] += 1
        else:
            target.execute(text("UPDATE usr_accounts SET status = 'active' WHERE id = :i"),
                           {"i": account_id})
        has_role = target.execute(text(
            "SELECT 1 FROM usr_account_roles WHERE account_id = :a AND role = :r"),
            {"a": account_id, "r": role}).first()
        if has_role is None:
            target.execute(text("INSERT INTO usr_account_roles (account_id, role) VALUES (:a, :r)"),
                           {"a": account_id, "r": role})
        else:
            target.execute(text(
                "UPDATE usr_account_roles SET revoked_at = NULL WHERE account_id = :a AND role = :r"),
                {"a": account_id, "r": role})


# --------------------------------------------------------------------------
# Contributors (gurus, artists, producers)
# --------------------------------------------------------------------------

def migrate_contributors(legacy: Connection, target: Connection, rep: Report) -> dict:
    """Return a map from (legacy_table, legacy_id) to usr_contributors.id."""
    mapping: dict[tuple[str, int], int] = {}
    sources = [
        ("tb_guru_basics", "guru", "SELECT id, name, status FROM tb_guru_basics"),
        ("tb_producer", "producer", "SELECT id, name, status FROM tb_producer"),
        ("tb_music_artist", "artist", "SELECT id, name, status FROM tb_music_artist"),
        ("tb_other_artist", "artist", "SELECT id, name, status FROM tb_other_artist"),
    ]
    for table, ctype, sql in sources:
        for row in rows(legacy, sql):
            name = (row["name"] or "").strip()
            if not name:
                rep.exclude(table, row["id"], "blank name")
                continue
            status = "active" if str(row["status"]) == "1" else "inactive"
            new_id = insert(
                target,
                "INSERT INTO usr_contributors (contributor_type, display_name, status, "
                "legacy_table, legacy_id) VALUES (:t, :n, :s, :lt, :li)",
                t=ctype, n=name, s=status, lt=table, li=row["id"],
            )
            mapping[(table, row["id"])] = new_id
            rep.counts[f"contributor_{ctype}"] += 1
    return mapping


# --------------------------------------------------------------------------
# Dimensions
# --------------------------------------------------------------------------

def migrate_dimensions(legacy: Connection, target: Connection, rep: Report) -> dict:
    maps: dict[str, dict] = {"lang": {}, "level": {}, "category": {}}

    for row in rows(legacy, "SELECT id, name FROM tb_language"):
        code = r.language_code(row["name"])
        new_id = insert(
            target,
            "INSERT INTO dim_language (code, label, legacy_table, legacy_id) "
            "VALUES (:c, :l, 'tb_language', :li) "
            "ON DUPLICATE KEY UPDATE label = VALUES(label)",
            c=code, l=row["name"].strip(), li=row["id"],
        )
        maps["lang"][row["id"]] = new_id or _lookup_id(target, "dim_language", "code", code)
        rep.counts["dim_language"] += 1

    for row in rows(legacy, "SELECT id, name, status FROM tb_level"):
        new_id = insert(
            target,
            "INSERT INTO dim_level (code, label, legacy_table, legacy_id, is_active) "
            "VALUES (:c, :l, 'tb_level', :li, :a)",
            c=f"level-{row['id']}", l=row["name"].strip(), li=row["id"],
            a=1 if str(row["status"]) == "1" else 0,
        )
        maps["level"][row["id"]] = new_id
        rep.counts["dim_level"] += 1
    for row in rows(legacy, "SELECT id, name, status FROM tb_level_sub"):
        new_id = insert(
            target,
            "INSERT INTO dim_level (code, label, legacy_table, legacy_id, is_active) "
            "VALUES (:c, :l, 'tb_level_sub', :li, :a)",
            c=f"level-sub-{row['id']}", l=row["name"].strip(), li=row["id"],
            a=1 if str(row["status"]) == "1" else 0,
        )
        maps["level"][("sub", row["id"])] = new_id
        rep.counts["dim_level_sub"] += 1

    # dim_category.code is unique. Legacy names repeat under different parents (two music
    # categories are both "Vocal"), so a repeated code gets the legacy id appended.
    taken_codes: set[str] = set()

    def category_code(base: str, table: str, legacy_id) -> str:
        code = r.unique_slug(base, legacy_id, taken_codes)
        if code != base:
            rep.flag(table, legacy_id, f"category code {base!r} was already used, so it is {code!r}")
        return code

    for table, domain, sql in [
        ("tb_category", "dance", "SELECT id, name, parent_id, status FROM tb_category"),
        ("tb_music_category", "music", "SELECT id, name, parent_id, status FROM tb_music_category"),
        ("tb_product_category", "product", "SELECT id, name, parent_id, status FROM tb_product_category"),
    ]:
        for row in rows(legacy, sql):
            code = category_code(f"{domain}-{r.slugify(row['name'], str(row['id']))}", table, row["id"])
            new_id = insert(
                target,
                "INSERT INTO dim_category (code, domain, label, legacy_table, legacy_id, is_active) "
                "VALUES (:c, :d, :l, :t, :li, :a)",
                c=code, d=domain, l=(row["name"] or "").strip() or code, t=table,
                li=row["id"], a=1 if str(row["status"]) == "1" else 0,
            )
            maps["category"][(table, row["id"])] = new_id
            rep.counts[f"dim_category_{domain}"] += 1
    # Parent links are set once every category has an id.
    for table, sql in [
        ("tb_category", "SELECT id, parent_id FROM tb_category"),
        ("tb_music_category", "SELECT id, parent_id FROM tb_music_category"),
        ("tb_product_category", "SELECT id, parent_id FROM tb_product_category"),
    ]:
        for row in rows(legacy, sql):
            parent = maps["category"].get((table, row["parent_id"])) if row["parent_id"] else None
            if parent:
                target.execute(
                    text("UPDATE dim_category SET parent_id = :p WHERE id = :i"),
                    {"p": parent, "i": maps["category"][(table, row["id"])]},
                )

    # Themes come from tb_programme.sub_head (decision 14, option B).
    theme_names = {row["sub_head"] for row in rows(
        legacy, "SELECT DISTINCT sub_head FROM tb_programme "
                "WHERE sub_head IS NOT NULL AND sub_head NOT IN ('', 'NULL')")}
    for number, name in enumerate(sorted(theme_names), start=1):
        new_id = insert(
            target,
            "INSERT INTO dim_category (code, domain, label, legacy_table) "
            "VALUES (:c, 'theme', :l, 'tb_programme.sub_head')",
            c=category_code(f"theme-{r.slugify(name, 'theme')}", "tb_programme.sub_head", number),
            l=name.strip(),
        )
        maps["category"][("theme", name)] = new_id
        rep.counts["dim_category_theme"] += 1
    return maps


def _lookup_id(conn: Connection, table: str, column: str, value) -> int:
    return conn.execute(
        text(f"SELECT id FROM {table} WHERE {column} = :v"), {"v": value}
    ).scalar_one()


# --------------------------------------------------------------------------
# Items: programmes and their collections
# --------------------------------------------------------------------------

def new_item(conn: Connection, kind: str, title: str, slug: str, short: str | None,
             legacy_status, language_id, legacy_table: str, legacy_id: int,
             created_by: int, meta_title=None, meta_description=None) -> int:
    status, visibility, deleted = r.item_status(legacy_status)
    return insert(
        conn,
        "INSERT INTO cnt_item (kind, slug, title, short_description, status, visibility, "
        "language_id, meta_title, meta_description, legacy_table, legacy_id, created_by, deleted_at) "
        "VALUES (:k, :s, :t, :sd, :st, :v, :lang, :mt, :md, :lt, :li, :cb, "
        "CASE WHEN :del THEN CURRENT_TIMESTAMP ELSE NULL END)",
        k=kind, s=slug, t=title[:255], sd=short, st=status, v=visibility, lang=language_id,
        mt=(meta_title or None) and meta_title[:255], md=(meta_description or None) and meta_description[:500],
        lt=legacy_table, li=legacy_id, cb=created_by, **{"del": deleted},
    )


def add_section(conn: Connection, item_id: int, section_code: str, html: str, order: int = 0) -> None:
    if not html:
        return
    conn.execute(
        text("INSERT INTO cnt_content_section (item_id, section_type_id, html_text, display_order) "
             "VALUES (:i, (SELECT id FROM dim_section_type WHERE code = :c), :h, :o)"),
        {"i": item_id, "c": section_code, "h": html, "o": order},
    )


def migrate_programmes(legacy: Connection, target: Connection, maps: dict,
                       guru_map: dict, superadmin: int, rep: Report) -> dict:
    programme_map: dict[int, int] = {}
    slugs: set[str] = set()
    data = rows(legacy, "SELECT * FROM tb_programme ORDER BY id")
    for p in data:
        pid = int(p["id"])
        if pid in r.TEST_PROGRAMME_IDS:
            rep.exclude("tb_programme", pid, "test programme (business answer)")
            continue
        slug = r.unique_slug(r.slugify(p.get("filename") or p["title"], f"programme-{pid}"), pid, slugs)
        lang = maps["lang"].get(p["language_id"])
        item_id = new_item(
            target, "collection", (p["title"] or "").strip() or f"Programme {pid}", slug,
            r.plain_text(p["short_description"]), p["status"], lang,
            "tb_programme", pid, superadmin,
            meta_title=p.get("meta_title"), meta_description=p.get("meta_description"),
        )
        programme_map[pid] = item_id
        target.execute(
            text("INSERT INTO cnt_collection (item_id, kind, level_id, starts_at, ends_at, "
                 "max_participants) VALUES (:i, 'programme', :lv, :s, :e, :m)"),
            {"i": item_id,
             "lv": maps["level"].get(p["level_id"]) if p["level_id"] else None,
             "s": r.legacy_datetime(p["webinar_on"]), "e": r.legacy_datetime(p["webinar_to"]),
             "m": int(p["noof_participants"]) if str(p["noof_participants"]).isdigit()
                   and int(p["noof_participants"]) > 0 else None},
        )
        # Category: the primary dance form. Related category is a non-primary link.
        cat = maps["category"].get(("tb_category", p["category_id"]))
        if cat:
            target.execute(text("INSERT INTO cnt_item_category (item_id, category_id, is_primary) "
                                "VALUES (:i, :c, 1)"), {"i": item_id, "c": cat})
        related = maps["category"].get(("tb_category", p["topic_related_category_id"]))
        if related and related != cat:
            target.execute(text("INSERT INTO cnt_item_category (item_id, category_id, is_primary) "
                                "VALUES (:i, :c, 0)"), {"i": item_id, "c": related})
        # Theme (sub_head) is a category too.
        if p["sub_head"] and p["sub_head"] not in ("NULL", ""):
            theme = maps["category"].get(("theme", p["sub_head"]))
            if theme:
                target.execute(text("INSERT INTO cnt_item_category (item_id, category_id, is_primary) "
                                    "VALUES (:i, :c, 0)"), {"i": item_id, "c": theme})
        # Primary guru.
        guru = guru_map.get(("tb_guru_basics", p["guru_id"])) if p["guru_id"] else None
        if guru:
            target.execute(text("INSERT INTO cnt_item_contributor (item_id, contributor_id, role_id, display_order) "
                                "VALUES (:i, :c, (SELECT id FROM dim_contributor_role WHERE code='primary'), 0)"),
                           {"i": item_id, "c": guru})
        elif p["guru_id"] not in (None, 0, "NULL"):
            rep.flag("tb_programme", pid, f"guru_id {p['guru_id']} has no contributor record")
        # Subtitles from sub_head_1 and sub_head_2 (decision 14).
        for position, column in [(1, "sub_head_1"), (2, "sub_head_2")]:
            value = (p.get(column) or "").strip()
            if value and value not in ("NULL", "''"):
                target.execute(text("INSERT INTO cnt_item_subtitle (item_id, position, text) "
                                    "VALUES (:i, :p, :t)"), {"i": item_id, "p": position, "t": value[:255]})
        # Long text becomes sections, as HTML.
        for order, (code, column) in enumerate([
            ("what_you_learn", "what_you_learn"), ("requirements", "requirements"),
            ("includes", "course_includes"), ("description", "description"),
        ]):
            add_section(target, item_id, code, r.clean_html(p.get(column)), order)
        rep.counts["programme"] += 1

    # Parent programme (hierarchy), after every programme has an id.
    for p in data:
        if int(p["id"]) in programme_map and p["parent_id"] and int(p["parent_id"]) in programme_map:
            target.execute(text("UPDATE cnt_collection SET parent_id = :p WHERE item_id = :i"),
                           {"p": programme_map[int(p["parent_id"])], "i": programme_map[int(p["id"])]})

    # Prices: packages price programmes (business answer, decision 9).
    for pkg in rows(legacy, "SELECT * FROM tb_cost_package ORDER BY id"):
        item = int(pkg["item_id"])
        if item in r.TEST_PACKAGE_ITEM_IDS or item not in programme_map:
            if item not in r.TEST_PACKAGE_ITEM_IDS:
                rep.exclude("tb_cost_package", pkg["id"], f"item {item} is not a loaded programme")
            else:
                rep.exclude("tb_cost_package", pkg["id"], "test package")
            continue
        is_active, should_load = r.package_is_active(pkg["status"])
        if not should_load:
            rep.exclude("tb_cost_package", pkg["id"], "deleted package (status 3)")
            continue
        prog_cost = legacy.execute(text("SELECT cost_type FROM tb_programme WHERE id = :i"),
                                   {"i": item}).scalar()
        model = r.programme_access_model(prog_cost)
        if model is None:
            rep.hold("tb_cost_package", pkg["id"], f"programme cost_type {prog_cost} has no access model")
            continue
        validity = r.package_validity(pkg["valid_type"], pkg["valid_days"])
        if validity is None:
            rep.hold("tb_cost_package", pkg["id"],
                     "validity missing or zero (valid_type "
                     f"{pkg['valid_type']}, valid_days {pkg['valid_days']}). Held, not priced")
            is_active = False
        inr = r.money(pkg["price_in_inr"])
        usd = r.money(pkg["price_in_usd"])
        if inr is None:
            rep.hold("tb_cost_package", pkg["id"], "no rupee price")
            is_active = False
        if usd is None and inr is not None:
            rep.flag("tb_cost_package", pkg["id"], "no dollar price")
        target.execute(
            text("INSERT INTO cnt_price (item_id, access_model, price_kind, price_inr, price_usd, "
                 "validity_value, validity_unit, renew_before_days, is_active, legacy_table, legacy_id, created_by) "
                 "VALUES (:i, :m, :k, :inr, :usd, :vv, :vu, :rb, :a, 'tb_cost_package', :li, :cb)"),
            {"i": programme_map[item], "m": model, "k": r.package_price_kind(pkg["cost_type"]),
             "inr": inr or 0, "usd": usd,
             "vv": validity[0] if validity else None, "vu": validity[1] if validity else None,
             "rb": int(pkg["renew_before"]) if str(pkg["renew_before"]).isdigit() else None,
             "a": 1 if is_active else 0, "li": pkg["id"], "cb": superadmin},
        )
        rep.counts["price"] += 1
    return programme_map


# --------------------------------------------------------------------------
# Videos and their memberships in programmes
# --------------------------------------------------------------------------

def migrate_videos(legacy: Connection, target: Connection, maps: dict, programme_map: dict,
                   superadmin: int, rep: Report) -> dict:
    video_map: dict[int, int] = {}
    slugs: set[str] = set()
    for v in rows(legacy, "SELECT * FROM tb_video ORDER BY id"):
        vid = int(v["id"])
        if vid in r.TEST_VIDEO_IDS:
            rep.exclude("tb_video", vid, "test video (business answer)")
            continue
        source, ref = r.video_source(v["main_video_embed_code"])
        if ref is None:
            rep.flag("tb_video", vid, "embed without a player URL. Check the source")
        slug = r.unique_slug(r.slugify(v["title"], f"video-{vid}"), vid, slugs)
        item_id = new_item(
            target, "media", (v["title"] or "").strip() or f"Video {vid}", slug,
            r.plain_text(v["description"]), v["status"], None, "tb_video", vid, superadmin,
            meta_title=v.get("meta_title"), meta_description=v.get("meta_description"),
        )
        video_map[vid] = item_id
        duration = int(v["duration"]) if str(v["duration"]).isdigit() else None
        target.execute(
            text("INSERT INTO cnt_media (item_id, media_type, source, external_ref, duration_s, track_type_id) "
                 "VALUES (:i, 'video', :s, :e, :d, :t)"),
            {"i": item_id, "s": source, "e": ref, "d": duration,
             "t": maps["track_type"].get(v["track_type_id"]) if v["track_type_id"] not in (None, "NULL") else None},
        )
        for order, (code, column) in enumerate([
            ("description", "description"), ("what_you_learn", "what_you_learn"),
            ("requirements", "requirements"), ("includes", "includes"),
        ]):
            add_section(target, item_id, code, r.clean_html(v.get(column)), order)
        cat = maps["category"].get(("tb_category", v["category_id"]))
        if cat:
            target.execute(text("INSERT INTO cnt_item_category (item_id, category_id, is_primary) "
                                "VALUES (:i, :c, 1)"), {"i": item_id, "c": cat})
        rep.counts["video"] += 1

    # Memberships: programme_video links. The legacy trailer flag becomes is_preview.
    for link in rows(legacy, "SELECT programme_id, video_id, is_trailor, display_order, status "
                             "FROM tb_programme_video WHERE status NOT IN (2)"):
        prog = programme_map.get(int(link["programme_id"])) if str(link["programme_id"]).isdigit() else None
        vid = video_map.get(int(link["video_id"])) if str(link["video_id"]).isdigit() else None
        if not prog or not vid:
            rep.exclude("tb_programme_video", f"{link['programme_id']}-{link['video_id']}",
                        "programme or video not loaded")
            continue
        target.execute(
            text("INSERT IGNORE INTO cnt_membership (collection_item_id, item_id, is_preview, display_order) "
                 "VALUES (:c, :i, :p, :o)"),
            {"c": prog, "i": vid, "p": 1 if str(link["is_trailor"]).lower() in ("y", "1") else 0,
             "o": int(link["display_order"]) if str(link["display_order"]).isdigit() else 0},
        )
        rep.counts["membership_video"] += 1
    return video_map


# --------------------------------------------------------------------------
# Collections, articles and pages
# --------------------------------------------------------------------------

def migrate_collections(legacy: Connection, target: Connection, programme_map: dict,
                        superadmin: int, rep: Report) -> dict:
    collection_map: dict[int, int] = {}
    slugs: set[str] = set()
    for c in rows(legacy, "SELECT * FROM tb_collection ORDER BY id"):
        cid = int(c["id"])
        slug = r.unique_slug(r.slugify(c["title"], f"collection-{cid}"), cid, slugs)
        item_id = new_item(target, "collection", (c["title"] or "").strip(), slug,
                           r.plain_text(c["short_description"]), c["status"], None,
                           "tb_collection", cid, superadmin)
        target.execute(text("INSERT INTO cnt_collection (item_id, kind) VALUES (:i, 'collection')"),
                       {"i": item_id})
        collection_map[cid] = item_id
        rep.counts["collection"] += 1
    for p in rows(legacy, "SELECT id, collection_id FROM tb_programme "
                          "WHERE collection_id IS NOT NULL AND collection_id <> 0"):
        pid = int(p["id"])
        if pid not in programme_map:
            continue
        coll = collection_map.get(int(p["collection_id"]))
        if coll:
            target.execute(text("INSERT IGNORE INTO cnt_membership (collection_item_id, item_id, is_preview, "
                                "display_order) VALUES (:c, :i, 0, 0)"),
                           {"c": coll, "i": programme_map[pid]})
            rep.counts["membership_collection"] += 1
    return collection_map


def migrate_articles(legacy: Connection, target: Connection, maps: dict, programme_map: dict,
                     superadmin: int, rep: Report, collection_map: dict | None = None) -> None:
    collection_map = collection_map or {}
    slugs: set[str] = set()
    for a in rows(legacy, "SELECT * FROM tb_latest_updates ORDER BY id"):
        aid = int(a["id"])
        slug = r.unique_slug(r.slugify(a["title"], f"update-{aid}"), aid, slugs)
        item_id = new_item(target, "article", (a["title"] or "").strip(), slug,
                           r.plain_text(a["short_description"]), a["status"], None,
                           "tb_latest_updates", aid, superadmin)
        type_code = {"1": "latest_update", "2": "media"}.get(str(a["type_id"]))
        related = None
        if a["pgm_type"] == "d":
            pid = a["programme_id"]
            related = programme_map.get(int(pid)) if str(pid).isdigit() else None
        target.execute(
            text("INSERT INTO cnt_article (item_id, article_type_id, source_name, source_url, published_on, "
                 "related_item_id) VALUES (:i, (SELECT id FROM dim_article_type WHERE code = :t), :n, :u, :d, :rel)"),
            {"i": item_id, "t": type_code, "n": (a["newspaper"] or None) if a["newspaper"] not in ("NULL", "''") else None,
             "u": (a["website_url"] or None) if a["website_url"] not in ("NULL", "''") else None,
             "d": r.legacy_date(a["media_date"]), "rel": related},
        )
        add_section(target, item_id, "description", r.clean_html(a["description"]), 0)
        rep.counts["article"] += 1

    # Pages: the old site's tree of long reading (Gita Govinda: Epic and the pages under it, four levels deep).
    # A page in the tree becomes a page (kind 'page', cnt_page) with its parent and the old order (by old id),
    # and its old address (file_name) as its slug; a top page belongs to its collection. A page on its own,
    # with no parent and nothing under it ("Women in Ramayana"), stays an article (Media coverage), as the
    # business chose (2026-12-10).
    pages = rows(legacy, "SELECT * FROM tb_pages ORDER BY id")
    parent_of = {int(pg["id"]): int(pg["parent_id"] or 0) for pg in pages}
    has_children = {parent for parent in parent_of.values() if parent}
    page_slugs: set[str] = set()
    page_map: dict[int, int] = {}
    position: dict[int, int] = {}
    for pg in pages:
        pid = int(pg["id"])
        in_tree = parent_of[pid] != 0 or pid in has_children
        kind = "page" if in_tree else "article"
        slug = r.unique_slug(r.slugify(pg["file_name"] or pg["title"], f"page-{pid}"), pid,
                             page_slugs if in_tree else slugs)
        item_id = new_item(target, kind, (pg["title"] or "").strip(), slug,
                           r.plain_text(pg["meta_description"]), pg["status"], None,
                           "tb_pages", pid, superadmin, meta_title=pg.get("meta_title"),
                           meta_description=pg.get("meta_description"))
        add_section(target, item_id, "description", r.clean_html(pg["description"]), 0)
        if pg.get("youtube_link") not in (None, "", "NULL", "''"):
            rep.flag("tb_pages", pid, "has a YouTube link. Add it as a media row after review")
        if not in_tree:
            target.execute(text("INSERT INTO cnt_article (item_id, article_type_id) "
                                "VALUES (:i, (SELECT id FROM dim_article_type WHERE code = 'media'))"),
                           {"i": item_id})
            rep.counts["page_kept_as_article"] += 1
            continue
        parent = page_map.get(parent_of[pid])  # ordered by id, so a parent is loaded before its pages
        position[parent_of[pid]] = position.get(parent_of[pid], 0) + 1
        collection = None if parent else collection_map.get(int(pg["collection_id"] or 0))
        target.execute(text("INSERT INTO cnt_page (item_id, parent_item_id, collection_item_id, display_order) "
                            "VALUES (:i, :p, :c, :o)"),
                       {"i": item_id, "p": parent, "c": collection, "o": position[parent_of[pid]]})
        page_map[pid] = item_id
        rep.counts["page"] += 1


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def run(legacy_url: str, target_url: str) -> Report:
    legacy_engine = create_engine(legacy_url)
    target_engine = create_engine(target_url)
    rep = Report()
    with legacy_engine.connect() as legacy, target_engine.begin() as target:
        already = target.execute(text(
            "SELECT COUNT(*) FROM usr_accounts WHERE legacy_source IS NOT NULL")).scalar()
        if already:
            raise RuntimeError("Target already holds migrated accounts. Restore an empty database and rerun.")
        superadmin = migrate_accounts(legacy, target, rep)
        ensure_admin_accounts(target, SEED_ADMINS, rep)
        guru_map = migrate_contributors(legacy, target, rep)
        maps = migrate_dimensions(legacy, target, rep)
        maps["track_type"] = {}
        for row in rows(legacy, "SELECT id, title FROM tb_video_track_type"):
            maps["track_type"][row["id"]] = target.execute(
                text("SELECT id FROM dim_track_type WHERE legacy_id = :i AND legacy_table = 'tb_video_track_type'"),
                {"i": row["id"]}).scalar()
        programme_map = migrate_programmes(legacy, target, maps, guru_map, superadmin, rep)
        collection_map = migrate_collections(legacy, target, programme_map, superadmin, rep)
        migrate_videos(legacy, target, maps, programme_map, superadmin, rep)
        migrate_articles(legacy, target, maps, programme_map, superadmin, rep, collection_map)
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", default="migration-report.json", help="where to write the report")
    args = parser.parse_args()
    legacy_url = os.environ.get("LEGACY_DATABASE_URL")
    target_url = os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    rep = run(legacy_url, target_url)
    Path(args.report).write_text(json.dumps({
        "counts": dict(rep.counts),
        "excluded": rep.excluded,
        "held": rep.held,
        "review": rep.review,
    }, indent=2, default=str), encoding="utf-8")
    print(f"Done. {sum(rep.counts.values())} rows loaded. Report: {args.report}")
    print(f"Excluded: {len(rep.excluded)}  Held: {len(rep.held)}  To review: {len(rep.review)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
