"""The second legacy load: everything migrate_legacy.py did not load.

migrate_legacy.py loaded accounts, contributors, the fixed lists, programmes, videos, the
collection and articles. This loads the rest of the legacy data that the dump holds:

- People: guru and artist profiles, biographies, social links and dance forms.
- Classes: the extra description sections, co-teachers, and the free classes with their videos.
- Music: albums, tracks, album artists and categories, album prices, the audio attached to videos,
  and anonymous listening history (as events).
- Galleries (photo and video), products, and projects.
- Coupons and the classes they apply to.
- Revenue: deduction heads, the split rules per class and price, and the project payments.
- Reviews and feedback.
- Countries, states and marital statuses; the profiles and interests of the students in the dump.
- Dance-form pages (decision 16); the images on classes, videos, albums, products, articles and pages;
  video trailers, and the videos on pages and products.
- The old site's own tables (admin users, menu, banner, "what's new", settings, payments) into the
  cms_archive_* tables, for reference.

Usage (from the src/ folder, after migrate_legacy.py has run on the same databases):
    LEGACY_DATABASE_URL=mysql+pymysql://user:pass@host/legacy_db \\
    DATABASE_URL=mysql+pymysql://user:pass@host/natyasutra \\
    python db/migrate_legacy_rest.py --report migration-report-rest.json

Safety, as in migrate_legacy.py:
- Refuses to run before migrate_legacy.py, and refuses to run twice.
- Everything runs in one transaction. A failure rolls the whole load back.
- The report lists every exclusion and every row that needs a person to look at it.

What the dump does not hold, so this cannot load: orders, payments, access, carts, certificates and
most customers. The dump has 3 of the old site's students, and tb_purchase_new and
tb_purchase_items are empty (open question 1). Rows that point at a missing student are listed in
the report, not loaded.

Business rules come from db/legacy_rules.py and studio/docs/content-model.md, section 6.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

sys.path.insert(0, str(Path(__file__).parent))
import catalogue_review  # noqa: E402
import class_sections  # noqa: E402
import legacy_rules as r  # noqa: E402
from migrate_legacy import Report, add_section, insert, new_item, rows  # noqa: E402

LEGACY_FILES = "legacy"   # storage keys for files that are still on the old server: legacy/<area>/<file>


@dataclass
class Context:
    """What the first load created, found through the legacy_table and legacy_id columns."""
    superadmin: int
    items: dict[tuple[str, int], int]
    contributors: dict[tuple[str, int], int]
    categories: dict[tuple[str, int], int]
    prices: dict[tuple[str, int], int]
    students: dict[int, int]
    slugs: dict[str, set[str]]
    roles: dict[str, int]
    sections: dict[str, int]
    attributes: dict[str, int]
    countries: dict[int, int] = field(default_factory=dict)
    states: dict[int, int] = field(default_factory=dict)
    marital: dict[int, int] = field(default_factory=dict)
    media_by_key: dict[str, int] = field(default_factory=dict)
    internal_students: set[int] = field(default_factory=set)   # staff test accounts, left out
    student_aliases: dict[int, int] = field(default_factory=dict)  # tb_student id -> the record kept

    def student(self, legacy_id) -> int | None:
        """The account of a tb_student id, also for a record merged into another (same email)."""
        legacy_id = _int(legacy_id)
        return self.students.get(self.student_aliases.get(legacy_id, legacy_id)) if legacy_id else None

    def why_no_student(self, legacy_id) -> str:
        legacy_id = _int(legacy_id) or 0
        if self.student_aliases.get(legacy_id, legacy_id) in self.internal_students or legacy_id in self.internal_students:
            return "a staff test account, left out (business answer, 2026-12-08)"
        return "the student is not in the export"

    def item(self, table: str, legacy_id) -> int | None:
        return self.items.get((table, _int(legacy_id)))

    def person(self, table: str, legacy_id) -> int | None:
        return self.contributors.get((table, _int(legacy_id)))

    def category(self, table: str, legacy_id) -> int | None:
        return self.categories.get((table, _int(legacy_id)))

    def slug(self, kind: str, title: str, fallback: str) -> str:
        taken = self.slugs[kind]
        base = r.slugify(title, fallback)[:180]
        slug, n = base, 1
        while slug in taken:
            n += 1
            slug = f"{base}-{n}"
        taken.add(slug)
        return slug


def _int(value) -> int | None:
    return int(value) if str(value or "").lstrip("-").isdigit() else None


def _text(value, limit: int | None = None) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    if value in ("", "NULL", "''"):
        return None
    return value[:limit] if limit else value


AUDIO_OWNER = {"1": "tb_programme", "2": "tb_video"}  # tb_music.item_type


def _file_key(area: str, filename) -> str | None:
    name = _text(filename)
    return f"{LEGACY_FILES}/{area}/{name}"[:500] if name else None


def load_context(target: Connection) -> Context:
    def pairs(sql: str) -> dict:
        return {(t, int(i)): new for t, i, new in target.execute(text(sql)) if i is not None}

    # Loaded content is attributed to the old site's superadmin login (kept as a record, with no role:
    # migrate_legacy.migrate_accounts); a database loaded before that rule has it as a superadmin.
    superadmin = target.execute(text(
        "SELECT id FROM usr_accounts WHERE legacy_source = 'tb_admin' ORDER BY legacy_id LIMIT 1")).scalar()
    if superadmin is None:
        superadmin = target.execute(text(
            "SELECT a.id FROM usr_accounts a JOIN usr_account_roles ar ON ar.account_id = a.id "
            "WHERE ar.role = 'superadmin' AND ar.revoked_at IS NULL ORDER BY a.id LIMIT 1")).scalar()
    if superadmin is None:
        raise RuntimeError("No superadmin. Run migrate_legacy.py first.")
    slugs: dict[str, set[str]] = defaultdict(set)
    for kind, slug in target.execute(text("SELECT kind, slug FROM cnt_item")):
        slugs[kind].add(slug)
    return Context(
        superadmin=superadmin,
        items=pairs("SELECT legacy_table, legacy_id, id FROM cnt_item WHERE legacy_table IS NOT NULL"),
        contributors=pairs("SELECT legacy_table, legacy_id, id FROM usr_contributors WHERE legacy_table IS NOT NULL"),
        categories=pairs("SELECT legacy_table, legacy_id, id FROM dim_category WHERE legacy_table IS NOT NULL"),
        prices=pairs("SELECT legacy_table, legacy_id, id FROM cnt_price WHERE legacy_table IS NOT NULL"),
        students={int(i): a for i, a in target.execute(text(
            "SELECT legacy_id, id FROM usr_accounts WHERE legacy_source = 'tb_student'"))},
        slugs=slugs,
        roles=dict(target.execute(text("SELECT code, id FROM dim_contributor_role")).all()),
        sections=dict(target.execute(text("SELECT code, id FROM dim_section_type")).all()),
        attributes=dict(target.execute(text("SELECT code, id FROM dim_attribute_key")).all()),
        countries={int(i): c for i, c in target.execute(text(
            "SELECT legacy_id, id FROM dim_countries WHERE legacy_id IS NOT NULL"))},
        states={int(i): s for i, s in target.execute(text(
            "SELECT legacy_id, id FROM dim_states WHERE legacy_id IS NOT NULL"))},
    )


def attach_students(legacy: Connection, ctx: Context) -> None:
    """Which tb_student ids share an account, and which are staff test accounts (legacy_rules)."""
    students = rows(legacy, "SELECT id, email, added_on FROM tb_student")
    ctx.student_aliases = r.student_aliases(students)
    ctx.internal_students = {int(s["id"]) for s in students if r.is_internal_email(s["email"])}


def already_loaded(target: Connection) -> list[str]:
    checks = {
        "music albums": "SELECT COUNT(*) FROM cnt_item WHERE legacy_table = 'tb_music_album'",
        "galleries": "SELECT COUNT(*) FROM cnt_item WHERE legacy_table IN ('tb_pgallery', 'tb_vgallery')",
        "split rules": "SELECT COUNT(*) FROM rev_split_rule WHERE legacy_id IS NOT NULL",
        "discounts": "SELECT COUNT(*) FROM txn_discount WHERE legacy_coupon_id IS NOT NULL",
        "contributor biographies": "SELECT COUNT(*) FROM usr_contributor_descriptions WHERE legacy_id IS NOT NULL",
        "countries": "SELECT COUNT(*) FROM dim_countries WHERE legacy_table = 'tb_countries'",
        "the archive": "SELECT COUNT(*) FROM cms_archive_menu",
    }
    return [name for name, sql in checks.items() if target.execute(text(sql)).scalar()]


# --------------------------------------------------------------------------
# Small writers shared by the sections below
# --------------------------------------------------------------------------

def credit(target: Connection, ctx: Context, item_id: int, contributor_id: int | None, role: str,
           order: int = 0) -> bool:
    if not contributor_id:
        return False
    result = target.execute(text(
        "INSERT IGNORE INTO cnt_item_contributor (item_id, contributor_id, role_id, display_order) "
        "VALUES (:i, :c, :r, :o)"), {"i": item_id, "c": contributor_id, "r": ctx.roles[role], "o": order})
    return result.rowcount > 0


def categorise(target: Connection, item_id: int, category_id: int | None, primary: bool) -> bool:
    if not category_id:
        return False
    result = target.execute(text(
        "INSERT IGNORE INTO cnt_item_category (item_id, category_id, is_primary) VALUES (:i, :c, :p)"),
        {"i": item_id, "c": category_id, "p": 1 if primary else 0})
    return result.rowcount > 0


def add_member(target: Connection, collection_id: int, item_id: int, order, preview: bool = False) -> None:
    target.execute(text(
        "INSERT IGNORE INTO cnt_membership (collection_item_id, item_id, is_preview, display_order) "
        "VALUES (:c, :i, :p, :o)"),
        {"c": collection_id, "i": item_id, "p": 1 if preview else 0, "o": _int(order) or 0})


def set_attribute(target: Connection, ctx: Context, item_id: int, code: str, *, string=None, number=None,
                  boolean=None, day=None) -> None:
    if string is None and number is None and boolean is None and day is None:
        return
    target.execute(text(
        "INSERT INTO cnt_attribute (item_id, attr_key_id, value_str, value_num, value_bool, value_date) "
        "VALUES (:i, :k, :s, :n, :b, :d)"),
        {"i": item_id, "k": ctx.attributes[code], "s": string, "n": number,
         "b": None if boolean is None else int(boolean), "d": day})


def new_collection(target: Connection, ctx: Context, kind: str, title: str, short, status, table: str,
                   legacy_id, meta_title=None, meta_description=None, slug_source=None, **detail) -> int:
    item_id = new_item(target, "collection", title, ctx.slug("collection", slug_source or title, f"{kind}-{legacy_id}"),
                       short, status, None, table, int(legacy_id), ctx.superadmin,
                       meta_title=meta_title, meta_description=meta_description)
    target.execute(text(
        "INSERT INTO cnt_collection (item_id, kind, level_id, category_id, starts_at, ends_at) "
        "VALUES (:i, :k, NULL, :c, :s, :e)"),
        {"i": item_id, "k": kind, "c": detail.get("category_id"), "s": detail.get("starts_at"),
         "e": detail.get("ends_at")})
    ctx.items[(table, int(legacy_id))] = item_id
    return item_id


def new_media(target: Connection, ctx: Context, media_type: str, source: str, title: str, status,
              table: str, legacy_id, *, external_ref=None, storage_key=None, alt=None, short=None,
              duration_s=None, slug_source=None) -> int:
    item_id = new_item(target, "media", title, ctx.slug("media", slug_source or title, f"{media_type}-{legacy_id}"),
                       short, status, None, table, int(legacy_id), ctx.superadmin)
    target.execute(text(
        "INSERT INTO cnt_media (item_id, media_type, source, external_ref, storage_key, duration_s, alt_text) "
        "VALUES (:i, :t, :s, :e, :k, :d, :a)"),
        {"i": item_id, "t": media_type, "s": source, "e": (external_ref or None) and external_ref[:500],
         "k": storage_key, "d": duration_s, "a": alt and alt[:255]})
    ctx.items[(table, int(legacy_id))] = item_id
    return item_id


def add_price(target: Connection, ctx: Context, item_id: int, model: str, inr, usd, table: str, legacy_id,
              active: bool, validity_value=None, validity_unit=None, renew_before=None) -> int:
    price_id = insert(
        target,
        "INSERT INTO cnt_price (item_id, access_model, price_kind, price_inr, price_usd, validity_value, "
        "validity_unit, renew_before_days, is_active, legacy_table, legacy_id, created_by) "
        "VALUES (:i, :m, 'fresh', :inr, :usd, :vv, :vu, :rb, :a, :lt, :li, :cb)",
        i=item_id, m=model, inr=inr or 0, usd=usd, vv=validity_value, vu=validity_unit, rb=renew_before,
        a=1 if active else 0, lt=table, li=int(legacy_id), cb=ctx.superadmin)
    ctx.prices[(table, int(legacy_id))] = price_id
    return price_id


# --------------------------------------------------------------------------
# People: profiles, biographies, links and dance forms
# --------------------------------------------------------------------------

def migrate_people(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    profile_sql = (
        "INSERT INTO usr_contributor_profiles (contributor_id, short_bio, website, email, mobile, whatsapp, "
        "address, profile_image_key, banner_image_key, share_image_key) "
        "VALUES (:c, :bio, :web, :email, :mobile, :wa, :addr, :pi, :bi, :si)")

    def description(contributor_id: int, title, html, image=None, legacy_id=None, active=True) -> None:
        if not html:
            return
        target.execute(text(
            "INSERT INTO usr_contributor_descriptions (contributor_id, title, image_key, html_text, is_active, "
            "legacy_id) VALUES (:c, :t, :i, :h, :a, :li)"),
            {"c": contributor_id, "t": _text(title, 255), "i": image, "h": html, "a": 1 if active else 0,
             "li": legacy_id})

    for g in rows(legacy, "SELECT * FROM tb_guru_basics ORDER BY id"):
        person = ctx.person("tb_guru_basics", g["id"])
        if person is None:
            continue
        if int(g["id"]) in r.TEST_GURU_IDS:
            rep.exclude("tb_guru_basics", g["id"], "test guru: the contributor was loaded, the profile is not")
            continue
        target.execute(text(profile_sql), {
            "c": person, "bio": r.plain_text(g["short_description"]), "web": _text(g["website"], 500),
            "email": _text(g["email_id"], 255), "mobile": _text(g["mobile"], 20),
            "wa": _text(g["whatsapp_number"], 20), "addr": _text(g["address"], 500),
            "pi": _file_key("guru", g["profile_image"]), "bi": _file_key("guru", g["banner_image"]),
            "si": _file_key("guru", g["share_image"])})
        # The portfolio is long HTML, so it becomes the first biography section.
        description(person, "Portfolio", r.clean_html(g["portfolio"]))
        rep.counts["contributor_profile"] += 1

    for a in rows(legacy, "SELECT * FROM tb_music_artist ORDER BY id"):
        person = ctx.person("tb_music_artist", a["id"])
        if person is None:
            continue
        target.execute(text(profile_sql), {
            "c": person, "bio": r.plain_text(a["short_description"]), "web": _text(a["website"], 500),
            "email": _text(a["email"], 255), "mobile": _text(a["mobile"], 20),
            "wa": _text(a["whatsapp_number"], 20), "addr": _text(a["address"], 500),
            "pi": _file_key("artist", a["profile_image"]), "bi": None, "si": _file_key("artist", a["share_image"])})
        description(person, "About", r.clean_html(a["description"]))
        rep.counts["contributor_profile"] += 1

    for d in rows(legacy, "SELECT * FROM tb_guru_description ORDER BY guru_id, id"):
        person = ctx.person("tb_guru_basics", d["guru_id"])
        html = r.clean_html(d["description"])
        if person is None or not html:
            rep.exclude("tb_guru_description", d["id"], "guru not loaded" if person is None else "empty text")
            continue
        description(person, d["title"], html, _file_key("guru", d["image"]), int(d["id"]), str(d["status"]) == "1")
        rep.counts["contributor_description"] += 1

    for s in rows(legacy, "SELECT * FROM tb_guru_social_links ORDER BY id"):
        person, url = ctx.person("tb_guru_basics", s["guru_id"]), _text(s["social_url"], 500)
        if person is None or not url:
            rep.exclude("tb_guru_social_links", s["id"], "guru not loaded or no URL")
            continue
        kind = r.social_type(s["social_type"])
        if kind == "other":
            rep.flag("tb_guru_social_links", s["id"], f"social_type {s['social_type']} is not known; saved as other")
        target.execute(text(
            "INSERT INTO usr_contributor_social_links (contributor_id, social_type, url, is_active, legacy_id) "
            "VALUES (:c, :t, :u, :a, :li)"),
            {"c": person, "t": kind, "u": url, "a": 1 if str(s["status"]) == "1" else 0, "li": int(s["id"])})
        rep.counts["contributor_link"] += 1

    for f in rows(legacy, "SELECT * FROM tb_guru_art_forms ORDER BY id"):
        person, category = ctx.person("tb_guru_basics", f["guru_id"]), ctx.category("tb_category", f["category_id"])
        if person is None or category is None:
            rep.exclude("tb_guru_art_forms", f["id"], "guru or dance form not loaded")
            continue
        _, video = r.url_source(f["profile_video_embed_code"])
        result = target.execute(text(
            "INSERT IGNORE INTO usr_contributor_categories (contributor_id, category_id, profile_image_key, "
            "profile_video_url, is_active, legacy_id) VALUES (:c, :cat, :img, :v, :a, :li)"),
            {"c": person, "cat": category, "img": _file_key("guru", f["profile_image_name"]), "v": video,
             "a": 1 if str(f["status"]) == "1" else 0, "li": int(f["id"])})
        if result.rowcount:
            rep.counts["contributor_dance_form"] += 1


    for f in rows(legacy, "SELECT * FROM tb_music_artist_category ORDER BY id"):
        person = ctx.person("tb_music_artist", f["artist_id"])
        category = ctx.category("tb_music_category", f["music_category_id"])
        if str(f["status"]) != "1" or person is None or category is None:
            continue                      # removed links, or an artist or category that was not loaded
        result = target.execute(text(
            "INSERT IGNORE INTO usr_contributor_categories (contributor_id, category_id, is_active) "
            "VALUES (:c, :cat, 1)"), {"c": person, "cat": category})
        if result.rowcount:
            rep.counts["artist_music_category"] += 1


# --------------------------------------------------------------------------
# Classes: extra sections, co-teachers, free classes
# --------------------------------------------------------------------------

def migrate_class_extras(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    order: dict[int, int] = defaultdict(int)
    for d in rows(legacy, "SELECT * FROM tb_programme_description ORDER BY item_id, id"):
        item = ctx.item("tb_programme", d["item_id"]) if str(d["item_type"]) == "1" else None
        html = r.clean_html(d["description"])
        if item is None or not html:
            rep.exclude("tb_programme_description", d["id"],
                        "programme not loaded (test or missing)" if item is None else "empty text")
            continue
        target.execute(text(
            "INSERT INTO cnt_content_section (item_id, section_type_id, title, html_text, display_order) "
            "VALUES (:i, :t, :title, :h, :o)"),
            {"i": item, "t": ctx.sections["extra"], "title": _text(d["title"], 255), "h": html, "o": order[item]})
        order[item] += 1
        rep.counts["class_extra_section"] += 1

    # Teachers. tb_programme.guru_id is empty on most classes; the old site kept the teacher in
    # tb_programme_artist. The first active link becomes the main teacher when the class has none.
    skipped = rows(legacy, "SELECT COUNT(*) AS n FROM tb_programme_artist WHERE status <> 1")[0]["n"]
    for programme_id, links in teacher_links(legacy).items():
        item = ctx.item("tb_programme", programme_id)
        for link_id, guru_id in links:
            person = ctx.person("tb_guru_basics", guru_id)
            if item is None or person is None:
                rep.exclude("tb_programme_artist", link_id, "programme or guru not loaded")
                continue
            if main_teacher(target, ctx, item) is None:
                credit(target, ctx, item, person, "primary", 0)
                rep.counts["class_teacher_from_links"] += 1
                if len(links) > 1:
                    rep.flag("tb_programme", programme_id, f"{len(links)} teachers linked and none named as main; "
                                                           "the first linked was made the main teacher. Check it")
            elif main_teacher(target, ctx, item) != person and credit(target, ctx, item, person, "co_teacher", 1):
                rep.counts["class_co_teacher"] += 1
    rep.counts["skipped_removed_co_teacher_links"] = int(skipped)


def teacher_links(legacy: Connection) -> dict[int, list[tuple[int, int]]]:
    """Each class's active teacher links, oldest first: {programme_id: [(link_id, guru_id), ...]}."""
    links: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for a in rows(legacy, "SELECT id, programme_id, guru_id FROM tb_programme_artist WHERE status = 1 "
                          "ORDER BY programme_id, id"):
        links[int(a["programme_id"])].append((int(a["id"]), int(a["guru_id"])))
    return links


def main_teacher(target: Connection, ctx: Context, item_id: int) -> int | None:
    row = target.execute(text("SELECT contributor_id FROM cnt_item_contributor WHERE item_id = :i AND role_id = :r"),
                         {"i": item_id, "r": ctx.roles["primary"]}).first()
    return row[0] if row else None


def people_by_name(target: Connection) -> dict[str, int]:
    """Gurus and artists by name key. Gurus are read last, so they win a tie."""
    return {r.name_key(name): pid for pid, name in target.execute(text(
        "SELECT id, display_name FROM usr_contributors ORDER BY contributor_type = 'guru', id DESC"))}


def credit_typed_teachers(target: Connection, ctx: Context, rep: Report | None, item: int, legacy_id: int,
                          typed: str | None, people: dict[str, int]) -> int:
    """Link the people named in a typed teacher field: the first found is the main teacher, the rest
    co-teachers. Near-miss spellings and names that match no one are flagged. Returns how many linked."""
    linked = 0
    known = list(people)
    for name in r.typed_names(typed):
        match, near = r.closest_name(r.name_key(name), known)
        if match is None:
            if rep:
                rep.flag("tb_freeclass", legacy_id, f"teacher {name!r} is not a guru or artist on the old site. "
                                                    "Add the person, then set them on the class")
            continue
        role = "co_teacher" if main_teacher(target, ctx, item) else "primary"
        if credit(target, ctx, item, people[match], role, 0 if role == "primary" else 1):
            linked += 1
            if near and rep:
                rep.flag("tb_freeclass", legacy_id, f"teacher typed as {name!r} was matched to "
                                                    f"{match.title()!r} by spelling. Check it")
    return linked


def migrate_free_classes(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    forms = {r.name_key(label): cid for cid, label in target.execute(text(
        "SELECT id, label FROM dim_category WHERE domain = 'dance'"))}
    people = people_by_name(target)
    for c in rows(legacy, "SELECT * FROM tb_freeclass ORDER BY id"):
        cid = int(c["id"])
        if cid in r.TEST_FREECLASS_IDS:
            rep.exclude("tb_freeclass", cid, "test free class (decision 19)")
            continue
        item = new_collection(target, ctx, "programme", _text(c["title"], 255) or f"Free class {cid}",
                              r.plain_text(c["short_description"]), c["status"], "tb_freeclass", cid,
                              c.get("meta_title"), c.get("meta_description"), slug_source=c.get("filename") or c["title"])
        add_section(target, item, "description", r.clean_html(c["description"]), 0)
        add_price(target, ctx, item, "free", 0, None, "tb_freeclass", cid, active=True)
        # The teacher and dance form are often typed in, not chosen. Match them to the records by name.
        category = ctx.category("tb_category", c["category_id"]) or forms.get(r.name_key(c["category_text"]))
        if not categorise(target, item, category, True) and _text(c["category_text"]):
            rep.flag("tb_freeclass", cid, f"dance form typed as {c['category_text']!r} matches no dance form. "
                                          "Set it on the class")
        chosen = ctx.person("tb_guru_basics", c["guru_id"])
        if chosen:
            credit(target, ctx, item, chosen, "primary")
        else:
            credit_typed_teachers(target, ctx, rep, item, cid, c["guru_text"], people)
        rep.counts["free_class"] += 1

    for v in rows(legacy, "SELECT * FROM tb_freevideo ORDER BY free_class_id, display_order, id"):
        cls = ctx.item("tb_freeclass", v["free_class_id"])
        if cls is None:
            rep.exclude("tb_freevideo", v["id"], "free class not loaded (test class)")
            continue
        source, ref = r.url_source(v["video_embed_code"])
        if ref is None:
            rep.flag("tb_freevideo", v["id"], "no player URL in the embed. Check the source")
        video = new_media(target, ctx, "video", source, _text(v["title"], 255) or f"Free video {v['id']}",
                          v["status"], "tb_freevideo", v["id"], external_ref=ref)
        add_member(target, cls, video, v["display_order"])
        rep.counts["free_video"] += 1


# --------------------------------------------------------------------------
# Music
# --------------------------------------------------------------------------

def migrate_music(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for a in rows(legacy, "SELECT * FROM tb_music_album ORDER BY id"):
        aid = int(a["id"])
        category = ctx.category("tb_music_category", a["category_id"])
        released = r.legacy_date(a["released_on"])
        item = new_collection(target, ctx, "album", _text(a["name"], 255) or f"Album {aid}",
                              r.plain_text(a["short_description"]), a["status"], "tb_music_album", aid,
                              a.get("meta_title"), a.get("meta_description"), slug_source=a.get("filename") or a["name"],
                              starts_at=released)
        add_section(target, item, "description", r.clean_html(a["description"]), 0)
        categorise(target, item, category, True)
        if _int(a["produced_by"]):
            credit(target, ctx, item, ctx.person("tb_producer", a["produced_by"]), "producer")
        set_attribute(target, ctx, item, "album_type", string=_text(a["album_type"], 255))
        if _text(a["individual_purchase"]):
            set_attribute(target, ctx, item, "individual_purchase", boolean=a["individual_purchase"] == "y")
        if _text(a["subscription"]):
            set_attribute(target, ctx, item, "subscription_eligible", boolean=a["subscription"] == "y")
        rep.counts["album"] += 1

    for t in rows(legacy, "SELECT * FROM tb_music_track ORDER BY album_id, id"):
        album = ctx.item("tb_music_album", t["album_id"])
        if album is None:
            rep.exclude("tb_music_track", t["id"], f"album {t['album_id']} not loaded")
            continue
        title = _text(t["title"], 255) or f"Track {t['id']}"
        track = new_media(target, ctx, "track", "upload", title, t["status"], "tb_music_track", t["id"],
                          storage_key=_file_key("music", t["track_file"]))
        if r.item_status(t["status"])[2]:  # a deleted upload (often one of many re-uploads) is not in the album
            rep.counts["track_deleted_not_in_album"] += 1
            continue
        add_member(target, album, track, t["id"], preview=t["trailer"] == "y")
        rep.counts["track"] += 1
    rep.flag("tb_music_track", None, "track files are still on the old server (storage keys legacy/music/...). "
                                     "Copy them to the new file store before the albums go live")

    removed = 0
    for link in rows(legacy, "SELECT * FROM tb_music_album_artist ORDER BY album_id, id"):
        if str(link["status"]) != "1":
            removed += 1
            continue
        album, person = ctx.item("tb_music_album", link["album_id"]), ctx.person("tb_music_artist", link["artist_id"])
        if album is None or person is None:
            rep.exclude("tb_music_album_artist", link["id"], "album or artist not loaded")
            continue
        if credit(target, ctx, album, person, "artist"):
            rep.counts["album_artist"] += 1
    for link in rows(legacy, "SELECT * FROM tb_music_album_category ORDER BY album_id, id"):
        if str(link["status"]) != "1":
            removed += 1
            continue
        album, category = ctx.item("tb_music_album", link["album_id"]), ctx.category("tb_music_category", link["category_id"])
        if album and category and categorise(target, album, category, False):
            rep.counts["album_category"] += 1
    rep.counts["skipped_removed_album_links"] = removed

    for p in rows(legacy, "SELECT * FROM tb_music_package ORDER BY id"):
        album = ctx.item("tb_music_album", p["album_id"])
        if str(p["status"]) == "3":
            rep.exclude("tb_music_package", p["id"], "deleted package (status 3)")
            continue
        if album is None:
            rep.exclude("tb_music_package", p["id"], "no album on the package")
            continue
        model, value, unit = r.music_package_validity(p["duration"], p["duration_type"])
        inr, usd = r.money(p["price_in_inr"]), r.money(p["price_in_usd"])
        if inr is None:
            rep.flag("tb_music_package", p["id"], "no rupee price; saved as inactive")
        add_price(target, ctx, album, model, inr, usd, "tb_music_package", p["id"],
                  active=str(p["status"]) == "1" and inr is not None, validity_value=value, validity_unit=unit,
                  renew_before=_int(p["renew_before"]))
        rep.counts["album_price"] += 1

    # The practice audio of a class: its own media row, linked to the class (role 'audio').
    # tb_music.item_type says what item_id points at: 1 a programme (every row in the data), 2 a video.
    # (The first loads read 1 as a video; catalogue_review.py moves audio loaded that way.)
    order: dict[int, int] = defaultdict(int)
    audio_files: set[str] = set()
    for m in rows(legacy, "SELECT * FROM tb_music ORDER BY item_id, id"):
        owner_table = AUDIO_OWNER.get(str(m["item_type"]))
        video = ctx.item(owner_table, m["item_id"]) if owner_table else None
        if video is None:
            rep.exclude("tb_music", m["id"], f"{owner_table or 'item'} {m['item_id']} not loaded (test or missing)")
            continue
        source, ref = r.url_source(m["url"])
        key = None
        if ref is None and (name := r.bare_file_name(m["url"])):
            source, key = "upload", _file_key("audio", name)   # a file on the old server
            audio_files.add(key)
        audio = new_media(target, ctx, "audio", source, _text(m["title"], 255) or f"Audio {m['id']}", m["status"],
                          "tb_music", m["id"], external_ref=ref, storage_key=key)
        if str(m["status"]) == "2":
            continue  # deleted on the old site: kept as a deleted row, attached to nothing
        target.execute(text(
            "INSERT INTO cnt_item_media (item_id, media_id, role, display_order) VALUES (:i, :m, 'audio', :o)"),
            {"i": video, "m": audio, "o": order[video]})
        order[video] += 1
        rep.counts["class_audio"] += 1
    rep.flag("tb_music", None, f"{len(audio_files)} class audio files are still on the old server (storage keys "
                               "legacy/audio/...). Copy them to the new file store; confirm their folder there")

    # Listening history (tb_music_list): what was played, by a visitor's session and, when signed in, by
    # the customer. The old site had no saved playlists (tb_music_playlist_master is empty, every row's
    # playlist_master_id is 0): a signed-in row is the same history, with its customer.
    events, left_out = [], defaultdict(int)
    for row in rows(legacy, "SELECT * FROM tb_music_list ORDER BY id"):
        when = r.legacy_datetime(row["added_on"])
        account = None
        if _int(row["user_id"]):
            account = ctx.student(row["user_id"])
            if account is None:
                left_out[ctx.why_no_student(row["user_id"])] += 1
                continue
        if when is None:
            rep.exclude("tb_music_list", row["id"], "no date")
            continue
        events.append({"a": account, "t": ctx.item("tb_music_track", row["track_id"]), "s": _text(row["session_id"], 64),
                       "w": when, "p": json.dumps({"legacy_type": _int(row["type"]),
                                                   "album_item_id": ctx.item("tb_music_album", row["album_id"])}),
                       "li": int(row["id"])})
    if events:
        target.execute(text(
            "INSERT INTO eng_events (account_id, event_type, subject_type, subject_id, session_ref, occurred_at, "
            "payload, legacy_table, legacy_id) VALUES (:a, 'legacy_music_list', 'cnt_item', :t, :s, :w, :p, "
            "'tb_music_list', :li)"),
            events)
    rep.counts["music_listening_event"] = len(events)
    rep.counts["music_listening_event_of_a_customer"] = sum(1 for e in events if e["a"])
    for why, n in left_out.items():
        rep.exclude("tb_music_list", None, f"{n} rows not loaded: {why}")


# --------------------------------------------------------------------------
# Galleries, products and projects
# --------------------------------------------------------------------------

def migrate_galleries(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for g in rows(legacy, "SELECT * FROM tb_pgallery ORDER BY id"):
        item = new_collection(target, ctx, "photo_gallery", _text(g["name"], 255) or f"Gallery {g['id']}",
                              r.plain_text(g["short_descr"]), g["status"], "tb_pgallery", g["id"],
                              g.get("page_title"), g.get("meta_description"), slug_source=g.get("file_name") or g["name"])
        add_section(target, item, "description", r.clean_html(g["description"]), 0)
        credit(target, ctx, item, ctx.person("tb_guru_basics", g["guru_id"]), "primary")
        set_attribute(target, ctx, item, "gallery_from", day=r.legacy_date(g["from_date"]))
        set_attribute(target, ctx, item, "gallery_to", day=r.legacy_date(g["to_date"]))
        rep.counts["photo_gallery"] += 1
    covered: set[int] = set()
    for p in rows(legacy, "SELECT * FROM tb_picture ORDER BY pgallery_id, display_order, id"):
        gallery = ctx.item("tb_pgallery", p["pgallery_id"])
        if gallery is None:
            rep.exclude("tb_picture", p["id"], "gallery not loaded")
            continue
        caption = _text(p["p_caption"], 255)
        photo = new_media(target, ctx, "photo", "upload", caption or f"Photo {p['id']}", p["status"], "tb_picture",
                          p["id"], storage_key=_file_key("gallery", p["large_image"] or p["image_name"]), alt=caption,
                          short=r.plain_text(p["description"]))
        add_member(target, gallery, photo, p["display_order"])
        if p["cover_display"] == "y" and gallery not in covered:
            target.execute(text("INSERT INTO cnt_item_media (item_id, media_id, role) VALUES (:i, :m, 'cover')"),
                           {"i": gallery, "m": photo})
            covered.add(gallery)
        rep.counts["photo"] += 1
    rep.flag("tb_picture", None, "photo files are still on the old server (storage keys legacy/gallery/...). "
                                 "Copy them to the new file store")

    for g in rows(legacy, "SELECT * FROM tb_vgallery ORDER BY id"):
        item = new_collection(target, ctx, "video_gallery", _text(g["name"], 255) or f"Video gallery {g['id']}",
                              r.plain_text(g["short_descr"]), g["status"], "tb_vgallery", g["id"],
                              g.get("page_title"), g.get("meta_description"), slug_source=g.get("file_name") or g["name"])
        add_section(target, item, "description", r.clean_html(g["description"]), 0)
        credit(target, ctx, item, ctx.person("tb_guru_basics", g["guru_id"]), "primary")
        if _int(g["event_id"]):
            set_attribute(target, ctx, item, "event_id", number=_int(g["event_id"]))
        set_attribute(target, ctx, item, "gallery_from", day=r.legacy_date(g["from_date"]))
        set_attribute(target, ctx, item, "gallery_to", day=r.legacy_date(g["to_date"]))
        rep.counts["video_gallery"] += 1
    for v in rows(legacy, "SELECT * FROM tb_vgallery_videos ORDER BY vgallery_id, display_order, id"):
        gallery = ctx.item("tb_vgallery", v["vgallery_id"])
        if gallery is None:
            rep.exclude("tb_vgallery_videos", v["id"], "gallery not loaded")
            continue
        source, ref = r.url_source(v["v_code"])
        if ref is None:
            rep.flag("tb_vgallery_videos", v["id"], "no video URL. Check the source")
        video = new_media(target, ctx, "video", source, _text(v["v_caption"], 255) or f"Video {v['id']}", v["status"],
                          "tb_vgallery_videos", v["id"], external_ref=ref, short=r.plain_text(v["v_description"]),
                          slug_source=v.get("filename") or v["v_caption"])
        add_member(target, gallery, video, v["display_order"])
        rep.counts["gallery_video"] += 1


def migrate_products(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for p in rows(legacy, "SELECT * FROM tb_product ORDER BY id"):
        pid = int(p["id"])
        if pid in r.TEST_PRODUCT_IDS:
            rep.exclude("tb_product", pid, "test product (decision 7)")
            continue
        title = _text(p["name"], 255) or f"Product {pid}"
        item = new_item(target, "product", title, ctx.slug("product", p.get("filename") or title, f"product-{pid}"),
                        r.plain_text(p["short_description"]), p["status"], None, "tb_product", pid, ctx.superadmin,
                        meta_title=p.get("meta_title"), meta_description=p.get("meta_description"))
        ctx.items[("tb_product", pid)] = item
        sku = _text(p["p_code"], 40) or f"LEGACY-{pid}"
        target.execute(text(
            "INSERT INTO prd_product (item_id, sku, weight_g, length_mm, breadth_mm, page_count, legacy_id) "
            "VALUES (:i, :s, :w, :l, :b, :pg, :li)"),
            {"i": item, "s": sku, "w": r.grams(p["weight"], p["weight_in"]),
             "l": r.millimetres(p["length"], p["dimention_in"]), "b": r.millimetres(p["breadth"], p["dimention_in"]),
             "pg": _int(p["no_of_pages"]) or None, "li": pid})
        add_section(target, item, "description", r.clean_html(p["description"]), 0)
        categorise(target, item, ctx.category("tb_product_category", p["category_id"]), True)
        rep.counts["product"] += 1
    for c in rows(legacy, "SELECT * FROM tb_product_cost ORDER BY id"):
        item = ctx.item("tb_product", c["product_id"])
        if item is None:
            rep.exclude("tb_product_cost", c["id"], "test product")
            continue
        add_price(target, ctx, item, "purchase", r.money(c["price_in_inr"]), r.money(c["price_in_usd"]),
                  "tb_product_cost", c["id"], active=str(c["status"]) == "1", validity_unit="lifetime")
        rep.counts["product_price"] += 1
    for d in rows(legacy, "SELECT * FROM tb_product_description ORDER BY id"):
        if ctx.item("tb_product", d["product_id"]) is None:
            rep.exclude("tb_product_description", d["id"], "test product")
    for i in rows(legacy, "SELECT * FROM tb_product_image ORDER BY id"):
        if ctx.item("tb_product", i["product_id"]) is None:
            rep.exclude("tb_product_image", i["id"], "test product")
    for v in rows(legacy, "SELECT * FROM tb_product_video ORDER BY id"):
        if ctx.item("tb_product", v["product_id"]) is None:
            rep.exclude("tb_product_video", v["id"], "test product")


def migrate_projects(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for p in rows(legacy, "SELECT * FROM tb_project ORDER BY id"):
        if int(p["id"]) in r.TEST_PROJECT_IDS:
            rep.exclude("tb_project", p["id"], "test project (decision 4)")
            continue
        # Projects are internal productions, so they load as drafts whatever their legacy status.
        new_collection(target, ctx, "project", _text(p["name"], 255) or f"Project {p['id']}", None, 0,
                       "tb_project", p["id"])
        rep.counts["project"] += 1


# --------------------------------------------------------------------------
# Coupons
# --------------------------------------------------------------------------

def migrate_coupons(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    """Coupons become discounts (031_discounts.sql): a coupon offer with its code, limits, dates and the classes
    it covers. Students a coupon was given to become discount accounts (only those who are in the dump)."""
    discounts: dict[int, int] = {}
    for c in rows(legacy, "SELECT * FROM tb_coupon ORDER BY id"):
        cid = int(c["id"])
        if cid in r.TEST_COUPON_IDS:
            rep.exclude("tb_coupon", cid, "test coupon")
            continue
        kind = r.coupon_discount_type(c["discount_type"])
        if kind is None:
            rep.hold("tb_coupon", cid, f"discount_type {c['discount_type']} is not known")
            continue
        percent = kind == "percent"
        value_percent = _int(c["dis_per_inr"]) if percent else None
        value_inr = None if percent else r.money(c["dis_amt_inr"])
        value_usd = None if percent else r.money(c["dis_amt_usd"])
        if percent and not value_percent:
            rep.hold("tb_coupon", cid, "percentage is zero or missing")
            continue
        if not percent and value_inr is None:
            rep.hold("tb_coupon", cid, "amount in rupees is zero or missing")
            continue
        code, made_up = r.coupon_code(c["coupon_code"], cid)
        if made_up:
            rep.flag("tb_coupon", cid, f"no code in the old site; given the code {code}. Change it before use")
        discounts[cid] = insert(
            target,
            "INSERT INTO txn_discount (name, public_label, description, kind, status, effect_type, value_percent, "
            "value_inr, value_usd, valid_from, valid_to, max_uses_total, max_uses_per_account, max_discount_inr, "
            "max_discount_usd, legacy_coupon_id) VALUES (:name, :label, :d, 'coupon', :st, :eff, :pct, :inr, :usd, "
            "COALESCE(:vf, CURRENT_TIMESTAMP), :vt, :mt, :ma, :cap_inr, :cap_usd, :li)",
            name=_text(c["title"], 160) or code, label=_text(c["title"], 160), d=r.plain_text(c["description"]),
            st=r.discount_status(c["status"]), eff="percent_off" if percent else "amount_off",
            pct=value_percent, inr=value_inr, usd=value_usd,
            vf=r.legacy_date(c["valid_from"]), vt=r.legacy_date(c["valid_to"]),
            mt=r.limit_or_none(c["uses_per_coupon"]), ma=r.limit_or_none(c["uses_per_customer"]),
            cap_inr=r.money(c["dis_upto_inr"]) if percent else None,
            cap_usd=r.money(c["dis_upto_usd"]) if percent else None, li=cid)
        target.execute(text("INSERT INTO txn_discount_code (discount_id, code, max_uses) VALUES (:d, :c, :m)"),
                       {"d": discounts[cid], "c": code, "m": r.limit_or_none(c["uses_per_coupon"])})
        if percent and str(c["dis_per_usd"]) not in (str(c["dis_per_inr"]), "0", "None"):
            rep.flag("tb_coupon", cid, f"dollar percent {c['dis_per_usd']} differs from rupee percent "
                                       f"{c['dis_per_inr']}; the rupee percent is used")
        # A collection coupon (valid_for 6) applies to the collection, which is an item.
        if str(c["valid_for"]) == "6" and ctx.item("tb_collection", c["collection_id"]):
            target.execute(text("INSERT IGNORE INTO txn_discount_item (discount_id, item_id, mode) "
                                "VALUES (:d, :i, 'include')"),
                           {"d": discounts[cid], "i": ctx.item("tb_collection", c["collection_id"])})
        rep.counts["discount"] += 1
    for link in rows(legacy, "SELECT * FROM tb_coupon_link ORDER BY id"):
        discount = discounts.get(_int(link["coupon_id"]))
        item = ctx.item("tb_programme", link["item_id"]) if str(link["item_type"]) == "1" else None
        if discount is None or item is None:
            rep.exclude("tb_coupon_link", link["id"], "coupon or class not loaded")
            continue
        target.execute(text("INSERT IGNORE INTO txn_discount_item (discount_id, item_id, mode) "
                            "VALUES (:d, :i, 'include')"),
                       {"d": discount, "i": item})
        rep.counts["discount_item"] += 1
    # Coupons given to chosen customers. tb_coupon_student_link.status: 1 given, 2 used. Both make the
    # customer a discount account. A used coupon's order is not recorded here: the redemption is taken from
    # the orders that used it, so it is not copied from this table.
    for link in rows(legacy, "SELECT * FROM tb_coupon_student_link ORDER BY id"):
        discount, account = discounts.get(_int(link["coupon_id"])), ctx.student(link["student_id"])
        if discount is None or account is None:
            rep.exclude("tb_coupon_student_link", link["id"],
                        "coupon not loaded" if discount is None else ctx.why_no_student(link["student_id"]))
            continue
        target.execute(text("INSERT IGNORE INTO txn_discount_account (discount_id, account_id) VALUES (:d, :a)"),
                       {"d": discount, "a": account})
        rep.counts["discount_given"] += 1

# --------------------------------------------------------------------------
# Revenue: deduction heads, split rules, project payments
# --------------------------------------------------------------------------

def migrate_revenue(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    heads: dict[int, tuple[int, str]] = {}
    for h in rows(legacy, "SELECT * FROM tb_revenue_deduction_heads ORDER BY id"):
        stage = r.head_stage(h["after_total_deduction"])
        if stage is None:
            rep.hold("tb_revenue_deduction_heads", h["id"], f"after_total_deduction {h['after_total_deduction']!r}")
            continue
        code = r.head_code(h["title"], h["id"])
        existing = target.execute(text("SELECT id FROM rev_deduction_head WHERE code = :c"), {"c": code}).scalar()
        params = {"c": code, "t": (h["title"] or code)[:120], "s": stage,
                  "p": 1 if r.head_pays_contributor(h["title"], stage) else 0,
                  "o": (_int(h["display_order"]) or 0) + {"off_the_top": 0, "share": 10, "from_share": 20}[stage],
                  "a": 1 if str(h["status"]) == "1" else 0, "li": int(h["id"]), "ls": h["after_total_deduction"]}
        if existing:
            target.execute(text("UPDATE rev_deduction_head SET legacy_id = :li, legacy_stage = :ls WHERE id = :id"),
                           {**params, "id": existing})
            rep.flag("tb_revenue_deduction_heads", h["id"], f"a head with the code {code} already existed; linked to it")
            heads[int(h["id"])] = (existing, stage)
        else:
            heads[int(h["id"])] = (insert(
                target,
                "INSERT INTO rev_deduction_head (code, title, stage, is_payee_line, sort_order, is_active, legacy_id, "
                "legacy_stage) VALUES (:c, :t, :s, :p, :o, :a, :li, :ls)", **params), stage)
        rep.counts["deduction_head"] += 1

    lines_by_setting: dict[int, list[dict]] = defaultdict(list)
    for line in rows(legacy, "SELECT * FROM tb_revenue_settings_new_head_split ORDER BY revenue_settings_new_id, id"):
        lines_by_setting[int(line["revenue_settings_new_id"])].append(line)
    for s in rows(legacy, "SELECT * FROM tb_revenue_settings_new ORDER BY id"):
        sid = int(s["id"])
        item = ctx.item("tb_programme", s["product_id"]) if str(s["item_type"]) == "1" else None
        if item is None:
            rep.exclude("tb_revenue_settings_new", sid, f"programme {s['product_id']} not loaded (test or missing)")
            continue
        price = ctx.prices.get(("tb_cost_package", _int(s["cost_id"]))) if _int(s["cost_id"]) else None
        if _int(s["cost_id"]) and price is None:
            rep.flag("tb_revenue_settings_new", sid, f"package {s['cost_id']} was not loaded, so the rule covers "
                                                     "any price of the class")
        valid_from = r.legacy_date(s["from_date"]) or r.legacy_date(s["added_on"]) or date(2019, 1, 1)
        valid_to = r.legacy_date(s["to_date"])
        if valid_to and valid_to < valid_from:
            # The old admin closed a rule the day before its replacement started. When the rule itself
            # started that same day, it ends before it begins: it never applied to a sale.
            rep.hold("tb_revenue_settings_new", sid, f"ends ({valid_to}) before it starts ({valid_from}), so it "
                                                     "never applied. Not loaded")
            continue
        rule = insert(
            target,
            "INSERT INTO rev_split_rule (item_id, price_id, valid_from, valid_to, is_active, legacy_id, created_by) "
            "VALUES (:i, :p, :vf, :vt, :a, :li, :cb)",
            i=item, p=price, vf=valid_from, vt=valid_to, a=1 if str(s["status"]) == "1" else 0,
            li=sid, cb=ctx.superadmin)
        totals: dict[str, float] = defaultdict(float)
        for line in lines_by_setting.get(sid, []):
            head = heads.get(_int(line["deduction_head_id"]))
            if head is None:
                rep.exclude("tb_revenue_settings_new_head_split", line["id"], "deduction head not loaded")
                continue
            person = ctx.person("tb_guru_basics", line["guru_id"]) if _int(line["guru_id"]) else None
            if _int(line["guru_id"]) and person is None:
                rep.flag("tb_revenue_settings_new_head_split", line["id"], f"guru {line['guru_id']} not loaded")
            active = str(line["status"]) == "1"
            target.execute(text(
                "INSERT INTO rev_split_rule_line (rule_id, head_id, contributor_id, percent, is_active, legacy_id) "
                "VALUES (:r, :h, :c, :p, :a, :li)"),
                {"r": rule, "h": head[0], "c": person, "p": float(line["deduction"] or 0),
                 "a": 1 if active else 0, "li": int(line["id"])})
            if active:
                totals[head[1]] += float(line["deduction"] or 0)
            rep.counts["split_rule_line"] += 1
        # Loaded as they were. The admin shows the same warning on the rule's page.
        if str(s["status"]) == "1":
            problem = r.split_problem(totals["off_the_top"], totals["share"])
            if problem:
                rep.flag("tb_revenue_settings_new", sid, f"programme {s['product_id']}: {problem}")
        rep.counts["split_rule"] += 1

    # The old site had no approval step, and a paid payout needs an approver who is not the requester.
    # The old site itself is recorded as the approver: an account that has no role and cannot sign in.
    old_site = None
    for p in rows(legacy, "SELECT * FROM tb_class_music_payment ORDER BY id"):
        if _int(p["project_id"]) in r.TEST_PROJECT_IDS:
            rep.exclude("tb_class_music_payment", p["id"], "payment on the test project")
            continue
        table = "tb_guru_basics" if p["paid_artist_type"] == "g" else "tb_other_artist"
        person, project = ctx.person(table, p["paid_to_id"]), ctx.item("tb_project", p["project_id"])
        if person is None or project is None:
            rep.exclude("tb_class_music_payment", p["id"], "person or project not loaded")
            continue
        status = r.project_payment_status(p["status"])
        if status == "paid" and old_site is None:
            old_site = old_site_account(target)
        insert(
            target,
            "INSERT INTO rev_payout (contributor_id, kind, project_item_id, amount, currency, status, requested_by, "
            "approved_by, approved_at, paid_on, remarks, legacy_id, created_at) VALUES (:c, 'project_fee', :pr, :a, "
            "'INR', :s, :rb, :ab, :at, :po, :rm, :li, COALESCE(:ca, CURRENT_TIMESTAMP))",
            c=person, pr=project, a=_int(p["amount"]) or 0, s=status, rb=ctx.superadmin,
            ab=old_site if status == "paid" else None,
            at=r.legacy_datetime(p["added_on"]) if status == "paid" else None,
            po=r.legacy_date(p["paid_date"]) if status == "paid" else None,
            rm=" ".join(filter(None, [_text(p["remarks"], 300), "Paid through the old site, which had no approval "
                                      "step." if status == "paid" else "Deleted in the old admin."])),
            li=int(p["id"]), ca=r.legacy_datetime(p["added_on"]))
        rep.counts[f"project_payout_{status}"] += 1


OLD_SITE_EMAIL = "old-site@natyasutra.invalid"


def old_site_account(target: Connection) -> int:
    """A placeholder for 'the old site' where a record needs a person. Suspended, with no role, so
    nobody can sign in as it. The .invalid domain can never receive mail."""
    existing = target.execute(text("SELECT id FROM usr_accounts WHERE email = :e"), {"e": OLD_SITE_EMAIL}).scalar()
    if existing:
        return existing
    return insert(target, "INSERT INTO usr_accounts (email, status, legacy_source) VALUES (:e, 'suspended', 'import')",
                  e=OLD_SITE_EMAIL)


# --------------------------------------------------------------------------
# Reviews and feedback
# --------------------------------------------------------------------------

def migrate_engagement(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for v in rows(legacy, "SELECT * FROM tb_rating_review ORDER BY id"):
        table = {"1": "tb_programme", "5": "tb_product", "2": "tb_video"}.get(str(v["item_type"]))
        if table is None:
            rep.exclude("tb_rating_review", v["id"], "no item type (test row)")
            continue
        item, account = ctx.item(table, v["item_id"]), ctx.student(v["student_id"])
        if account is None:
            rep.exclude("tb_rating_review", v["id"], ctx.why_no_student(v["student_id"]))
            continue
        if item is None:
            rep.exclude("tb_rating_review", v["id"], f"{table} {v['item_id']} not loaded")
            continue
        status = r.review_moderation(v["admin_approval"])
        target.execute(text(
            "INSERT INTO eng_rating_review (item_id, account_id, rating, review_text, moderation_status, moderated_by, "
            "moderated_at, legacy_id, created_at, deleted_at) VALUES (:i, :a, :r, :t, :m, :mb, :ma, :li, "
            "COALESCE(:ca, CURRENT_TIMESTAMP), :da)"),
            {"i": item, "a": account, "r": min(max(_int(v["rating"]) or 0, 1), 5), "t": _text(v["review"]),
             "m": status, "mb": ctx.superadmin if status != "pending" else None,
             "ma": r.legacy_datetime(v["admin_approved_on"]), "li": int(v["id"]),
             "ca": r.legacy_datetime(v["review_date_time"]),
             "da": (r.legacy_datetime(v["deleted_on"]) or r.legacy_datetime(v["review_date_time"]))
             if str(v["status"]) == "2" else None})
        rep.counts["review"] += 1

    feedback: dict[int, int] = {}
    for f in rows(legacy, "SELECT * FROM tb_feedback ORDER BY id"):
        email = _text(f["email"], 255)
        account = target.execute(text("SELECT id FROM usr_accounts WHERE email = :e"),
                                 {"e": email.lower()}).scalar() if email else None
        feedback[int(f["id"])] = insert(
            target,
            "INSERT INTO eng_feedback (account_id, name, email, phone_country_code, phone, country_id, state_id, "
            "address_line, comments, suggestion, video_url, image_key, wants_mailing_list, legacy_age_code, "
            "legacy_gender_code, legacy_user_type_code, status, reply_text, legacy_id, created_at) VALUES (:a, :n, "
            ":e, :cc, :ph, :co, :st, :ad, :c, :s, :u, :img, :ml, :age, :g, :ut, :status, :rt, :li, "
            "COALESCE(:ca, CURRENT_TIMESTAMP))",
            a=account, n=_text(f["name"], 255), e=email, cc=_text(f["countrycode"], 8), ph=_text(f["mobile"], 20),
            co=ctx.countries.get(_int(f["country"]) or -1), st=ctx.states.get(_int(f["state"]) or -1),
            ad=_text(f["address"], 500), c=_text(f["comments"]), s=_text(f["suggestion"]), u=_text(f["url"], 500),
            img=_file_key("feedback", f["image"]), ml=1 if str(f["mail_lst"]) == "1" else 0, age=_int(f["age"]),
            g=_int(f["gender"]), ut=_int(f["user_type"]), status=r.feedback_status(f["deleted_on"], f["reply_text"]),
            rt=_text(f["reply_text"]), li=int(f["id"]), ca=r.legacy_datetime(f["added_on"]))
        rep.counts["feedback"] += 1
    for link in rows(legacy, "SELECT * FROM tb_feedback_class ORDER BY id"):
        entry = feedback.get(_int(link["feedback_id"]))
        item = ctx.item("tb_programme", link["class_id"]) if link["type"] == "d" else None
        if entry is None or item is None:
            rep.exclude("tb_feedback_class", link["id"], "feedback or class not loaded")
            continue
        target.execute(text("INSERT INTO eng_feedback_item (feedback_id, item_id, legacy_id) VALUES (:f, :i, :li)"),
                       {"f": entry, "i": item, "li": int(link["id"])})
        rep.counts["feedback_item"] += 1


def note_what_the_dump_lacks(legacy: Connection, rep: Report) -> None:
    """Tables this load does not take. Orders, payments, revenue, payouts, bank details, certificates and
    deliveries are the third load's (db/migrate_legacy_sales.py)."""
    for table, why in [
        ("tb_cart", "carts: what was bought is in the orders, and an old cart can't be resumed "
                    "(business answer, 2026-12-08)"),
        ("student_login_attempt_failed", "failed password sign-ins on the old site. The new sign-in log has no "
                                         "outcome for a wrong password, and the rows are mostly IP addresses, which "
                                         "the privacy rule does not keep"),
    ]:
        count = rows(legacy, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        if count:
            rep.exclude(table, None, f"{count} rows not loaded: {why}")


# --------------------------------------------------------------------------
# Reference lists: countries, states, marital status
# --------------------------------------------------------------------------

def migrate_reference(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    dial = {(m["short_code"] or "").strip().upper(): _text(m["code"], 8)
            for m in rows(legacy, "SELECT short_code, code FROM tb_mobile_country_codes")}
    for c in rows(legacy, "SELECT * FROM tb_countries ORDER BY id"):
        alpha2 = (c["alpha_2"] or "").strip().upper()
        if len(alpha2) != 2:
            rep.exclude("tb_countries", c["id"], "no two-letter code")
            continue
        result = target.execute(text(
            "INSERT IGNORE INTO dim_countries (alpha_2, alpha_3, name, dial_code, is_active, legacy_table, legacy_id) "
            "VALUES (:a2, :a3, :n, :d, :act, 'tb_countries', :li)"),
            {"a2": alpha2, "a3": (c["alpha_3"] or "").strip().upper() or None, "n": (c["name"] or alpha2).strip()[:120],
             "d": dial.get(alpha2), "act": 1 if str(c["status"]) == "1" else 0, "li": int(c["id"])})
        if result.rowcount:
            rep.counts["country"] += 1
        else:
            rep.flag("tb_countries", c["id"], f"the code {alpha2} is already in the list; kept the existing row")
    # States have no country in the legacy data (open question 4), so country_id stays empty.
    for s in rows(legacy, "SELECT * FROM tb_states ORDER BY id"):
        target.execute(text(
            "INSERT INTO dim_states (name, is_active, legacy_table, legacy_id) VALUES (:n, :a, 'tb_states', :li)"),
            {"n": (s["name"] or "").strip()[:120] or f"State {s['id']}", "a": 1 if str(s["status"]) == "1" else 0,
             "li": int(s["id"])})
        rep.counts["state"] += 1
    for m in rows(legacy, "SELECT * FROM tb_marital_status ORDER BY id"):
        target.execute(text(
            "INSERT IGNORE INTO dim_marital_status (code, label, sort_order, is_active, legacy_table, legacy_id) "
            "VALUES (:c, :l, :o, :a, 'tb_marital_status', :li)"),
            {"c": r.slugify(m["name"], f"status-{m['id']}")[:60], "l": (m["name"] or "").strip()[:120],
             "o": int(m["id"]), "a": 1 if str(m["status"]) == "1" else 0, "li": int(m["id"])})
        rep.counts["marital_status"] += 1
    ctx.countries = {int(i): c for i, c in target.execute(text(
        "SELECT legacy_id, id FROM dim_countries WHERE legacy_table = 'tb_countries'"))}
    ctx.states = {int(i): s for i, s in target.execute(text(
        "SELECT legacy_id, id FROM dim_states WHERE legacy_table = 'tb_states'"))}
    ctx.marital = {int(i): m for i, m in target.execute(text(
        "SELECT legacy_id, id FROM dim_marital_status WHERE legacy_table = 'tb_marital_status'"))}


# --------------------------------------------------------------------------
# The students who are in the dump: profiles and interests
# --------------------------------------------------------------------------

def migrate_students(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for s in rows(legacy, "SELECT * FROM tb_student ORDER BY id"):
        account = ctx.students.get(int(s["id"]))  # only the record kept has its own account
        if account is None:
            continue
        code = _text(s["countrycode"], 8)
        target.execute(text(
            "INSERT INTO usr_profiles (account_id, full_name, gender, date_of_birth, marital_status_id, "
            "phone_country_code, phone, address_line, city, country_id, state_id, state_text, pincode, "
            "profile_image_key, legacy_student_id) VALUES (:a, :n, :g, :dob, :ms, :cc, :ph, :ad, :city, :co, :st, "
            ":stt, :pin, :img, :li)"),
            {"a": account, "n": _text(s["name"], 255), "g": _text(s["gender"], 30), "dob": r.legacy_date(s["dob"]),
             "ms": ctx.marital.get(_int(s["marital_status_id"]) or -1), "cc": None if code == "0" else code,
             "ph": _text(s["mobile_number"], 20), "ad": _text(s["address"], 500), "city": _text(s["city"], 120),
             "co": ctx.countries.get(_int(s["country"]) or -1), "st": ctx.states.get(_int(s["state_id"]) or -1),
             "stt": _text(s["state_text"], 120), "pin": _text(s["pincode"], 12),
             "img": _file_key("student", s["profile_img"]), "li": int(s["id"])})
        rep.counts["customer_profile"] += 1
    for table, kind in (("tb_student_interested_categories", "interest"), ("tb_student_topic_categories", "topic")):
        for link in rows(legacy, f"SELECT * FROM {table} ORDER BY id"):
            account = ctx.student(link["student_id"])
            source = "tb_music_category" if link["type"] == "m" else "tb_category"
            category = ctx.category(source, link["category_id"])
            if account is None or category is None or str(link["status"]) != "1":
                rep.exclude(table, link["id"], "student or category not loaded, or removed")
                continue
            target.execute(text(
                "INSERT IGNORE INTO usr_account_interests (account_id, category_id, link_kind, legacy_type) "
                "VALUES (:a, :c, :k, :t)"), {"a": account, "c": category, "k": kind, "t": link["type"]})
            rep.counts["customer_interest"] += 1


# --------------------------------------------------------------------------
# Dance-form pages (decision 16, option B)
# --------------------------------------------------------------------------

def migrate_category_pages(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    content = ("description", "banner_description", "mudra_image", "mudra_text1", "mudra_text2", "quotes",
               "detailed_page_image", "thumb_image", "share_img")
    covers: dict[int, list[dict]] = defaultdict(list)
    for c in rows(legacy, "SELECT * FROM tb_category_cover_images ORDER BY category_id, id"):
        if str(c["status"]) == "1":
            covers[int(c["category_id"])].append(c)
        else:
            rep.exclude("tb_category_cover_images", c["id"], "inactive cover image (decision 16)")
    for c in rows(legacy, "SELECT * FROM tb_category ORDER BY id"):
        cid = int(c["id"])
        category = ctx.category("tb_category", cid)
        if category is None or not (any(_text(c[k]) for k in content) or covers.get(cid)):
            continue
        title = _text(c["display_name"], 255) or _text(c["name"], 255) or f"Dance form {cid}"
        item = new_collection(target, ctx, "category", title, r.plain_text(c["description"]), c["status"],
                              "tb_category", cid, c.get("meta_title"), c.get("meta_description"),
                              slug_source=c.get("filename") or title, category_id=category)
        add_section(target, item, "description", r.clean_html(c["description"]), 0)
        extras = [("Banner text", r.clean_html(c["banner_description"])),
                  ("Mudra", "".join(f"<p>{_text(c[k])}</p>" for k in ("mudra_text1", "mudra_text2") if _text(c[k]))),
                  ("Quote", r.clean_html(c["quotes"]))]
        for order, (heading, html) in enumerate((h, x) for h, x in extras if x):
            target.execute(text(
                "INSERT INTO cnt_content_section (item_id, section_type_id, title, html_text, display_order) "
                "VALUES (:i, :t, :h, :x, :o)"), {"i": item, "t": ctx.sections["extra"], "h": heading, "x": html, "o": order})
        for column, role in (("thumb_image", "thumbnail"), ("share_img", "share"), ("detailed_page_image", "banner"),
                             ("mudra_image", "gallery")):
            attach_image(target, ctx, item, role, "category", c[column], f"tb_category.{column}", cid, title)
        for order, cover in enumerate(covers.get(cid, [])):
            attach_image(target, ctx, item, "cover", "category", cover["cover_image"], "tb_category_cover_images",
                         int(cover["id"]), title, order)
        rep.counts["dance_form_page"] += 1


# --------------------------------------------------------------------------
# Images and videos attached to items
# --------------------------------------------------------------------------

def attach_image(target: Connection, ctx: Context, item_id: int, role: str, area: str, filename, legacy_table: str,
                 legacy_id: int, alt=None, order: int = 0) -> bool:
    """Attach a legacy image file to an item. One media row per file, shared by every item that uses it."""
    key = _file_key(area, filename)
    if key is None:
        return False
    media = ctx.media_by_key.get(key)
    if media is None:
        name = Path(str(filename)).stem.replace("-", " ").replace("_", " ").strip() or "Image"
        media = new_media(target, ctx, "photo", "upload", (_text(alt, 255) or name)[:255], 1, legacy_table, legacy_id,
                          storage_key=key, alt=_text(alt, 255), slug_source=f"{area}-{name}")
        ctx.media_by_key[key] = media
    result = target.execute(text(
        "INSERT IGNORE INTO cnt_item_media (item_id, media_id, role, display_order) VALUES (:i, :m, :r, :o)"),
        {"i": item_id, "m": media, "r": role, "o": order})
    return result.rowcount > 0


def attach_video(target: Connection, ctx: Context, item_id: int, role: str, embed, title: str, legacy_table: str,
                 legacy_id: int, rep: Report, order: int = 0) -> bool:
    source, ref = r.url_source(embed)
    if ref is None:
        rep.flag(legacy_table, legacy_id, "no video URL in the embed. Check the source")
        return False
    video = new_media(target, ctx, "video", source, title[:255], 1, legacy_table, legacy_id, external_ref=ref)
    target.execute(text("INSERT INTO cnt_item_media (item_id, media_id, role, display_order) VALUES (:i, :m, :r, :o)"),
                   {"i": item_id, "m": video, "r": role, "o": order})
    return True


# For each legacy table, its image columns and where each image is used.
IMAGE_COLUMNS = {
    "tb_programme": ("programme", "alt_value", {"cover_image": "cover", "banner_img": "banner", "home_page_image": "home",
                                                "share_img": "share", "music_section_thumb": "thumbnail"}),
    "tb_freeclass": ("programme", "alt_value", {"cover_image": "cover", "banner_img": "banner", "home_page_image": "home",
                                                "share_img": "share"}),
    "tb_collection": ("collection", "alt_value", {"banner_img": "banner", "home_page_image": "home", "share_img": "share"}),
    "tb_music_album": ("music", "alttag", {"cover_image": "cover", "banner_image": "banner", "share_image": "share"}),
    "tb_product": ("product", "alt_value", {"cover_image": "cover", "share_image": "share", "share_img": "share"}),
    "tb_pages": ("page", None, {"cover_image": "cover", "share_image": "share"}),
    "tb_latest_updates": ("article", "alt_value", {"cover_image": "cover", "share_image": "share"}),
    "tb_video": ("video", None, {"custom_video_thumb": "thumbnail", "share_img": "share"}),
    "tb_vgallery": ("gallery", None, {"home_page_image": "home"}),
}


def migrate_item_media(legacy: Connection, target: Connection, ctx: Context, rep: Report) -> None:
    for table, (area, alt_column, columns) in IMAGE_COLUMNS.items():
        for row in rows(legacy, f"SELECT * FROM {table} ORDER BY id"):
            item = ctx.item(table, row["id"])
            if item is None:
                continue
            for column, role in columns.items():
                if attach_image(target, ctx, item, role, area, row.get(column), f"{table}.{column}"[:40], int(row["id"]),
                                row.get(alt_column) if alt_column else None):
                    rep.counts["item_image"] += 1
    for v in rows(legacy, "SELECT id, title, trailor_video_embed_code FROM tb_video ORDER BY id"):
        item = ctx.item("tb_video", v["id"])
        if item and _text(v["trailor_video_embed_code"]) and attach_video(
                target, ctx, item, "trailer", v["trailor_video_embed_code"], f"{_text(v['title']) or 'Video'} (trailer)",
                "tb_video.trailer", int(v["id"]), rep):
            rep.counts["video_trailer"] += 1
    for p in rows(legacy, "SELECT id, title, youtube_link FROM tb_pages ORDER BY id"):
        item = ctx.item("tb_pages", p["id"])
        if item and _text(p["youtube_link"]) and attach_video(
                target, ctx, item, "video", p["youtube_link"], _text(p["title"]) or "Page video", "tb_pages.youtube_link",
                int(p["id"]), rep):
            rep.counts["page_video"] += 1
    for v in rows(legacy, "SELECT * FROM tb_product_video ORDER BY product_id, display_order, id"):
        item = ctx.item("tb_product", v["product_id"])
        if item and str(v["status"]) == "1" and attach_video(
                target, ctx, item, "video", v["embed_code"], _text(v["title"]) or "Product video", "tb_product_video",
                int(v["id"]), rep, _int(v["display_order"]) or 0):
            rep.counts["product_video"] += 1
    rep.flag("cnt_item_media", None, f"{len(ctx.media_by_key)} image files are still on the old server (storage keys "
                                     "legacy/<area>/...). Copy them to the new file store")


# --------------------------------------------------------------------------
# The old site's own tables, kept as archives (012_archive.sql)
# --------------------------------------------------------------------------

def migrate_archive(legacy: Connection, target: Connection, rep: Report) -> None:
    tables = [t for (t,) in target.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() "
        "AND table_name LIKE 'cms\\_archive\\_%' ORDER BY table_name"))]
    legacy_tables = {t for (t,) in legacy.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()"))}
    for archive in tables:
        rest = archive[len("cms_archive_"):]
        source = f"tb_{rest}" if f"tb_{rest}" in legacy_tables else rest
        if source not in legacy_tables:
            rep.flag(archive, None, "no legacy table to copy from")
            continue
        columns = [(c, t) for c, t in target.execute(text(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = DATABASE() "
            "AND table_name = :t AND column_name <> 'archived_at' ORDER BY ordinal_position"), {"t": archive})]
        names = [c for c, _ in columns]
        data = []
        for row in rows(legacy, f"SELECT {', '.join(names)} FROM {source}"):
            for name, kind in columns:
                if kind == "date":
                    row[name] = r.legacy_date(row[name])
                elif kind in ("datetime", "timestamp"):
                    row[name] = r.legacy_datetime(row[name])
            data.append(row)
        if data:
            target.execute(text(f"INSERT INTO {archive} ({', '.join(names)}) VALUES "
                                f"({', '.join(':' + n for n in names)})"), data)
        rep.counts[archive] = len(data)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def run(legacy_url: str, target_url: str) -> Report:
    rep = Report()
    with create_engine(legacy_url).connect() as legacy, create_engine(target_url).begin() as target:
        if not target.execute(text("SELECT COUNT(*) FROM cnt_item WHERE legacy_table = 'tb_programme'")).scalar():
            raise RuntimeError("Run migrate_legacy.py first: no programmes are loaded.")
        done = already_loaded(target)
        if done:
            raise RuntimeError(f"This load has already run ({', '.join(done)} are present). "
                               "Restore the database from before it to run it again.")
        ctx = load_context(target)
        attach_students(legacy, ctx)
        migrate_reference(legacy, target, ctx, rep)
        migrate_people(legacy, target, ctx, rep)
        migrate_students(legacy, target, ctx, rep)
        migrate_class_extras(legacy, target, ctx, rep)
        migrate_free_classes(legacy, target, ctx, rep)
        migrate_music(legacy, target, ctx, rep)
        migrate_galleries(legacy, target, ctx, rep)
        migrate_products(legacy, target, ctx, rep)
        migrate_projects(legacy, target, ctx, rep)
        migrate_category_pages(legacy, target, ctx, rep)
        migrate_item_media(legacy, target, ctx, rep)       # after every item exists
        migrate_coupons(legacy, target, ctx, rep)
        migrate_revenue(legacy, target, ctx, rep)
        migrate_engagement(legacy, target, ctx, rep)
        migrate_archive(legacy, target, rep)
        rep.counts.update(class_sections.apply(legacy, target))  # sections, workshops, free albums
        rep.counts.update(catalogue_review.apply(legacy, target))  # audio, free playlists, live dates
        note_what_the_dump_lacks(legacy, rep)
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", default="migration-report-rest.json", help="where to write the report")
    args = parser.parse_args()
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    rep = run(legacy_url, target_url)
    Path(args.report).write_text(json.dumps({
        "counts": dict(rep.counts), "excluded": rep.excluded, "held": rep.held, "review": rep.review,
    }, indent=2, default=str), encoding="utf-8")
    print(f"Done. {sum(v for k, v in rep.counts.items() if not k.startswith('skipped'))} rows loaded. "
          f"Report: {args.report}")
    print(f"Excluded: {len(rep.excluded)}  Held: {len(rep.held)}  To review: {len(rep.review)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
