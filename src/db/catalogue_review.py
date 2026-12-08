"""The first catalogue review (2026-12-06): what the business decided, applied to the loaded data.

1. Class audio. tb_music.item_type 1 means a programme. The first loads read it as a video, so each
   class's practice audio was attached to whichever video had the same id ("Sivoham MP3 Download"
   on the video "Thillana"). Each audio is moved to its class, in the old order, and the audio the
   first load skipped (its "video" did not exist) is added.
2. No class is free, in any section. Free content is free videos on YouTube. The old site's free
   classes (tb_freeclass), and the free Culture class "India: Our Heritage, Our Pride"
   (tb_programme 25), become free video playlists (cnt_collection.kind 'video_playlist'), out of
   the class lists, and their free price is switched off: a YouTube video is free by its source.
   Workshops and webinars can still be free.
3. Neela Varnam (tb_programme 6), a draft dance class marked free whose free version is on YouTube,
   is deleted (soft: deleted_at), if nothing was ever sold. The full export shows it was (65 paid
   orders), so it is kept, and db/migrate_legacy_sales.py marks it removed with the other classes
   customers bought that the old site's cleanup took away.
6. Class trailers. Paid is a property of the class: its lessons are on Vimeo. Its only free part is
   its trailers, on YouTube, and a class can have several. The old site marked a class's trailer
   videos (tb_programme_video.is_trailor) and kept their YouTube link in tb_video's trailer field,
   not in the main video field, so the first loads made each trailer a video with no link, plus a
   separate "(trailer)" video holding the link. The link is moved onto the trailer video itself
   (the trailer field wins where both have a link; the old main link stays in the old database),
   the separate one is deleted, and every class video's trailer mark (cnt_membership.is_preview)
   is set from its source: YouTube is a trailer, anything else a paid lesson.
7. Trailers the business gave for classes that had none (NEW_TRAILERS), added as live YouTube videos
   at the end of the class, if the class has no video with that link yet.
8. Long pages (second review). The old site's pages (tb_pages) were a tree: a collection's top page
   ("Epic" for Gita Govinda), its articles, and their sub-pages and sub-sub-pages. The first load made
   every page an article. Now each article keeps its sub-pages as its own titled sections, in the old
   reading order: a sub-page is a heading (heading_level 1), a sub-sub-page a smaller heading (2).
   The sub-pages' videos and images move onto the article, in the same order. The top page's text
   becomes the collection's introduction (if it has none), the articles are listed in the
   collection, and the top page and the sub-pages stop being articles (deleted: deleted_at).
9. Latest (second review). The old site's What's new list (tb_whatsnew_home), as shown when the
   site moved (status 1), becomes the Latest list (cnt_latest), newest first, with its show-until
   dates. Only when Latest is still empty, so the team's own changes are never undone.
10. Art forms and programmes (2026-12-07). Each programme gets the web address of its old listing
   page (tb_level.filename, such as beginners-course), in the old site's order. Old leftovers are hidden (is_active 0: kept,
   and kept on the classes that have them, but not offered for new ones): the misspelt copy
   Mohiniyatam, the workshop kinds filed as dance forms (NatyaSutraLive and Online, Offline and
   Hybrid Workshop, Online Webinar: a workshop records these in its format and how people attend),
   the programmes 'Workshop / Webinar' and 'Javelis' (copy of Padam/Javeli), and the Gita Govinda
   sub-levels (tb_level_sub). Done once, when no programme has an address yet, so the team's own
   choices are never undone.
11. SEO (third review, 2026-12-07). The old site's search-engine title and description for each guru
   and music artist (tb_guru_basics, tb_music_artist) and each programme (tb_level), which the first
   loads did not carry, are copied to their pages: only where none is set yet.
12. Galleries and music (fourth review, 2026-12-07). The Photo and Video gallery sections (the old
   tb_pgallery and tb_vgallery) get the old site's order (display_order, lower first), where they have
   none yet. The video gallery's Instagram reels, which the first load could not read (embed markup,
   not a link), get their reel's link (source 'instagram'). Each music category gets its old web
   address (tb_music_category.filename), description and search-engine text, where none is set yet.
13. Artists (fifth review, 2026-12-07). Everyone is an artist, of one or more kinds, one per section:
   Dance, Music, Beyond Dance. The two people the old site kept twice (as a guru and as a music artist:
   SAME_PERSON) become one: credits, categories, links, bank and revenue rows move to the guru record,
   empty profile fields are filled from the other, its "About" text moves switched off, and the other
   record points to the kept one (merged_into_id). Then, once, while no artist has a kind: a guru is a
   Dance artist (unless their only categories are Beyond Dance topics and hidden leftovers), a person
   with Beyond Dance topics a Beyond Dance artist, a music artist a Music artist. Their main dance form,
   music category or topic is set where they have exactly one (shown, in use); otherwise it is left
   for the team. Dance artists marked senior on the old site (tb_guru_basics.sernior_artist) are
   Veteran Gurus, the others Contemporary Gurus. Producers and the old site's "other artists"
   (tb_other_artist: people paid for class music) are given no kind: the team chooses.
4. Published dates. Everything live gets the date it went live on the old site (published_on, or
   added_on where that is all there is). Where the old site has no date, it stays empty and the
   admin shows "date not known": no date is invented.
5. Teacher and artist pages. Gurus and music artists that were public on the old site are
   published, with the date they were added.

Safe to run again: each step changes only what is not yet done. Used by migrate_legacy_rest.py at
the end of the load, and by repair_catalogue_review.py on a database loaded before this existed.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import unescape

from sqlalchemy import text
from sqlalchemy.engine import Connection

import legacy_rules as r

NEELA_VARNAM = 6  # tb_programme id
HERITAGE = 25  # tb_programme id: "India: Our Heritage, Our Pride", free, in Culture
# tb_programme id -> its YouTube trailer, given by the business (2026-12-06).
NEW_TRAILERS = {
    190: "https://www.youtube.com/embed/PyfnktI7jWY",  # Ragamalika Jatiswaram
}
# Where each old table kept the day an item went live. The first column found with a value wins.
LIVE_DATES = {
    "tb_programme": ("published_on", "added_on"),
    "tb_product": ("published_on", "added_on"),
    "tb_collection": ("published_on", "added_on"),
    "tb_video": ("added_on",),
    "tb_freeclass": ("added_on",),
    "tb_freevideo": ("added_on",),
    "tb_music_album": ("added_on",),
    "tb_music_track": ("added_on",),
    "tb_music": ("added_on",),
    "tb_latest_updates": ("added_on",),
    "tb_pages": ("added_on",),
    "tb_pgallery": ("added_on",),
    "tb_vgallery": ("added_on",),
    "tb_picture": ("added_on",),
    "tb_category": ("added_on",),
}
PEOPLE_TABLES = ("tb_guru_basics", "tb_music_artist")  # the ones with a public page and a status


def _rows(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def _item(target: Connection, table: str, legacy_id) -> int | None:
    return target.execute(text("SELECT id FROM cnt_item WHERE legacy_table = :t AND legacy_id = :i"),
                          {"t": table, "i": int(legacy_id)}).scalar()


def _columns(legacy: Connection, table: str) -> set[str]:
    return {row[0] for row in legacy.execute(text(f"SHOW COLUMNS FROM {table}"))}


def _new_audio(target: Connection, m: dict) -> int:
    """An audio media row for a tb_music row the first load skipped. Same rules as the load."""
    from migrate_legacy_rest import _file_key  # the load's own file naming
    status, visibility, deleted = r.item_status(m["status"])
    source, ref = r.url_source(m["url"])
    key = None
    if ref is None and (name := r.bare_file_name(m["url"])):
        source, key = "upload", _file_key("audio", name)
    title = (r.plain_text(m["title"], 255) or f"Audio {m['id']}")
    base = r.slugify(title, f"audio-{m['id']}")[:180]
    slug, n = base, 1
    while target.execute(text("SELECT 1 FROM cnt_item WHERE kind = 'media' AND slug = :s"), {"s": slug}).first():
        n += 1
        slug = f"{base}-{n}"
    target.execute(text(
        "INSERT INTO cnt_item (kind, slug, title, status, visibility, legacy_table, legacy_id, deleted_at) "
        "VALUES ('media', :s, :t, :st, :v, 'tb_music', :li, " + ("CURRENT_TIMESTAMP" if deleted else "NULL") + ")"),
        {"s": slug, "t": title, "st": status, "v": visibility, "li": int(m["id"])})
    item_id = _item(target, "tb_music", m["id"])
    target.execute(text("INSERT INTO cnt_media (item_id, media_type, source, external_ref, storage_key) "
                        "VALUES (:i, 'audio', :s, :e, :k)"),
                   {"i": item_id, "s": source, "e": ref and ref[:500], "k": key})
    return item_id


def move_class_audio(legacy: Connection, target: Connection, counts: Counter) -> None:
    order: dict[int, int] = defaultdict(int)
    for m in _rows(legacy, "SELECT * FROM tb_music WHERE item_type = 1 ORDER BY item_id, id"):
        programme = _item(target, "tb_programme", m["item_id"])
        if programme is None:
            continue
        audio = _item(target, "tb_music", m["id"])
        if audio is None:
            if str(m["status"]) == "2":
                continue  # deleted on the old site and never loaded: nothing to keep
            audio = _new_audio(target, m)
            counts["class_audio_added"] += 1
        counts["class_audio_unlinked_from_video"] += target.execute(text(
            "DELETE FROM cnt_item_media WHERE media_id = :m AND role = 'audio' AND item_id <> :p"),
            {"m": audio, "p": programme}).rowcount
        if str(m["status"]) == "2":
            continue  # deleted on the old site: kept as a deleted row, attached to nothing
        order[programme] += 1
        if not target.execute(text("SELECT 1 FROM cnt_item_media WHERE item_id = :p AND media_id = :m "
                                   "AND role = 'audio'"), {"p": programme, "m": audio}).first():
            target.execute(text("INSERT INTO cnt_item_media (item_id, media_id, role, display_order) "
                                "VALUES (:p, :m, 'audio', :o)"), {"p": programme, "m": audio, "o": order[programme]})
            counts["class_audio_linked"] += 1


def unlink_deleted_audio(target: Connection, counts: Counter) -> None:
    """Audio deleted on the old site stays attached to nothing (an earlier run of this linked it)."""
    counts["deleted_audio_unlinked"] += target.execute(text(
        "DELETE im FROM cnt_item_media im JOIN cnt_item i ON i.id = im.media_id "
        "WHERE im.role = 'audio' AND i.legacy_table = 'tb_music' AND i.deleted_at IS NOT NULL")).rowcount


def free_classes_to_playlists(target: Connection, counts: Counter) -> None:
    ids = [row[0] for row in target.execute(text(
        "SELECT c.item_id FROM cnt_collection c JOIN cnt_item i ON i.id = c.item_id "
        "WHERE c.kind = 'programme' AND (i.legacy_table = 'tb_freeclass' "
        "OR (i.legacy_table = 'tb_programme' AND i.legacy_id = :h))"), {"h": HERITAGE})]
    for item_id in ids:
        target.execute(text("UPDATE cnt_collection SET kind = 'video_playlist', format = 'class', "
                            "delivery_mode = NULL, venue = NULL WHERE item_id = :i"), {"i": item_id})
        counts["free_class_to_playlist"] += 1
    counts["playlist_free_price_off"] += target.execute(text(
        "UPDATE cnt_price p JOIN cnt_collection c ON c.item_id = p.item_id SET p.is_active = 0 "
        "WHERE c.kind = 'video_playlist' AND p.is_active = 1")).rowcount


def _sold_on_old_site(legacy: Connection, legacy_id: int) -> bool:
    """Whether the old site's orders hold this class. The full export (2026-12-08) has them; the
    first did not, and its tb_purchase_items is empty."""
    return bool(legacy.execute(text("SELECT COUNT(*) FROM tb_purchase_items WHERE item_type = '1' AND item_id = :i"),
                               {"i": legacy_id}).scalar())


def delete_neela_varnam(legacy: Connection, target: Connection, counts: Counter) -> None:
    item = target.execute(text("SELECT id FROM cnt_item WHERE legacy_table = 'tb_programme' AND legacy_id = :i "
                               "AND deleted_at IS NULL"), {"i": NEELA_VARNAM}).scalar()
    if item is None:
        return
    used = sum(target.execute(text(sql), {"i": item}).scalar() for sql in (
        "SELECT COUNT(*) FROM txn_order_item WHERE item_id = :i",
        "SELECT COUNT(*) FROM txn_entitlement WHERE item_id = :i"))
    if used or _sold_on_old_site(legacy, NEELA_VARNAM):
        counts["neela_varnam_kept_it_was_sold"] += 1
        return
    target.execute(text("UPDATE cnt_item SET status = 'archived', deleted_at = CURRENT_TIMESTAMP WHERE id = :i"),
                   {"i": item})
    target.execute(text("UPDATE cnt_price SET is_active = 0 WHERE item_id = :i AND is_active = 1"), {"i": item})
    counts["neela_varnam_deleted"] += 1


def live_dates(legacy: Connection, target: Connection, counts: Counter) -> None:
    for table, wanted in LIVE_DATES.items():
        have = _columns(legacy, table)
        columns = [c for c in wanted if c in have]
        if not columns:
            continue
        waiting = {row[0] for row in target.execute(text(
            "SELECT legacy_id FROM cnt_item WHERE legacy_table = :t AND status = 'published' "
            "AND published_from IS NULL AND deleted_at IS NULL"), {"t": table})}
        if not waiting:
            continue
        for row in _rows(legacy, f"SELECT id, {', '.join(columns)} FROM {table}"):
            if int(row["id"]) not in waiting:
                continue
            when = next((r.legacy_datetime(row[c]) for c in columns if r.legacy_datetime(row[c])), None)
            if when is None:
                continue  # the old site has no date: it stays empty, shown as "date not known"
            counts["live_date_set"] += target.execute(text(
                "UPDATE cnt_item SET published_from = :d WHERE legacy_table = :t AND legacy_id = :i "
                "AND published_from IS NULL"), {"d": when, "t": table, "i": int(row["id"])}).rowcount


def publish_people(legacy: Connection, target: Connection, counts: Counter) -> None:
    for table in PEOPLE_TABLES:
        for row in _rows(legacy, f"SELECT id, status, added_on FROM {table} WHERE status = 1"):
            counts["person_page_published"] += target.execute(text(
                "UPDATE usr_contributors SET profile_status = 'published', published_from = :d "
                "WHERE legacy_table = :t AND legacy_id = :i AND profile_status = 'draft' "
                "AND merged_into_id IS NULL"),
                {"d": r.legacy_datetime(row["added_on"]), "t": table, "i": int(row["id"])}).rowcount


def trailer_links(target: Connection, counts: Counter) -> None:
    """Move each trailer's YouTube link from its separate "(trailer)" video onto the video itself."""
    for video, own_source, own_ref, holder, source, ref in target.execute(text(
            "SELECT v.item_id, v.source, v.external_ref, t.item_id, t.source, t.external_ref "
            "FROM cnt_item_media im JOIN cnt_media v ON v.item_id = im.item_id "
            "JOIN cnt_media t ON t.item_id = im.media_id "
            "WHERE im.role = 'trailer' AND v.media_type = 'video' AND v.source <> 'vimeo' "
            "AND v.storage_key IS NULL AND t.external_ref IS NOT NULL")).all():
        if own_ref is None:
            counts["trailer_link_moved"] += 1
        elif own_ref != ref:
            counts["trailer_link_replaced_main_link"] += 1
        target.execute(text("UPDATE cnt_media SET source = :s, external_ref = :r WHERE item_id = :i"),
                       {"s": source, "r": ref, "i": video})
        target.execute(text("DELETE FROM cnt_item_media WHERE item_id = :v AND media_id = :t AND role = 'trailer'"),
                       {"v": video, "t": holder})
        if not target.execute(text("SELECT 1 FROM cnt_item_media WHERE media_id = :t UNION ALL "
                                   "SELECT 1 FROM cnt_membership WHERE item_id = :t"), {"t": holder}).first():
            target.execute(text("UPDATE cnt_item SET status = 'archived', deleted_at = CURRENT_TIMESTAMP "
                                "WHERE id = :t AND deleted_at IS NULL"), {"t": holder})
            counts["trailer_copy_deleted"] += 1


def trailer_marks(target: Connection, counts: Counter) -> None:
    """In a class, a YouTube video is a trailer and every other video a paid lesson."""
    counts["class_trailer_mark_set"] += target.execute(text(
        "UPDATE cnt_membership m JOIN cnt_collection c ON c.item_id = m.collection_item_id "
        "JOIN cnt_media md ON md.item_id = m.item_id "
        "SET m.is_preview = (md.source = 'youtube') "
        "WHERE c.kind = 'programme' AND m.is_preview <> (md.source = 'youtube')")).rowcount


def new_trailers(target: Connection, counts: Counter) -> None:
    for programme_id, ref in NEW_TRAILERS.items():
        row = target.execute(text("SELECT id, title FROM cnt_item WHERE legacy_table = 'tb_programme' "
                                  "AND legacy_id = :i AND deleted_at IS NULL"), {"i": programme_id}).first()
        if row is None or target.execute(text(
                "SELECT 1 FROM cnt_membership m JOIN cnt_media md ON md.item_id = m.item_id "
                "WHERE m.collection_item_id = :c AND md.external_ref = :r"), {"c": row.id, "r": ref}).first():
            continue
        title = f"{row.title} (trailer)"[:255]
        base = r.slugify(title, f"trailer-{programme_id}")[:180]
        slug, n = base, 1
        while target.execute(text("SELECT 1 FROM cnt_item WHERE kind = 'media' AND slug = :s"), {"s": slug}).first():
            n += 1
            slug = f"{base}-{n}"
        video = target.execute(text(
            "INSERT INTO cnt_item (kind, slug, title, status, visibility, published_from) "
            "VALUES ('media', :s, :t, 'published', 'public', :d)"), {"s": slug, "t": title, "d": india_now()}).lastrowid
        target.execute(text("INSERT INTO cnt_media (item_id, media_type, source, external_ref) "
                            "VALUES (:i, 'video', 'youtube', :r)"), {"i": video, "r": ref})
        order = target.execute(text("SELECT COALESCE(MAX(display_order), 0) + 1 FROM cnt_membership "
                                    "WHERE collection_item_id = :c"), {"c": row.id}).scalar()
        target.execute(text("INSERT INTO cnt_membership (collection_item_id, item_id, is_preview, display_order) "
                            "VALUES (:c, :i, 1, :o)"), {"c": row.id, "i": video, "o": order})
        counts["class_trailer_added"] += 1


def india_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None, second=0, microsecond=0)


def _page_item(target: Connection, page_id: int) -> int | None:
    return target.execute(text("SELECT id FROM cnt_item WHERE legacy_table = 'tb_pages' AND legacy_id = :i "
                               "AND deleted_at IS NULL"), {"i": page_id}).scalar()


def _description(target: Connection, item_id: int) -> str:
    return target.execute(text(
        "SELECT s.html_text FROM cnt_content_section s JOIN dim_section_type t ON t.id = s.section_type_id "
        "WHERE s.item_id = :i AND t.code = 'description' ORDER BY s.display_order LIMIT 1"), {"i": item_id}).scalar() or ""


def _retire_page(target: Connection, item_id: int) -> None:
    target.execute(text("UPDATE cnt_item SET status = 'archived', deleted_at = CURRENT_TIMESTAMP WHERE id = :i"),
                   {"i": item_id})
    target.execute(text("UPDATE cnt_article SET parent_item_id = NULL WHERE parent_item_id = :i"), {"i": item_id})


def long_pages(legacy: Connection, target: Connection, counts: Counter) -> None:
    pages = _rows(legacy, "SELECT id, parent_id, collection_id, title FROM tb_pages WHERE status <> 2 ORDER BY id")
    children: dict[int, list[dict]] = defaultdict(list)
    for p in pages:
        children[int(p["parent_id"] or 0)].append(p)
    extra = target.execute(text("SELECT id FROM dim_section_type WHERE code = 'extra'")).scalar()
    description = target.execute(text("SELECT id FROM dim_section_type WHERE code = 'description'")).scalar()
    for top in children[0]:
        if not children[int(top["id"])]:
            continue  # a page on its own (Women in Ramayana) stays as it is
        top_item = _page_item(target, int(top["id"]))
        collection = target.execute(text(
            "SELECT id FROM cnt_item WHERE legacy_table = 'tb_collection' AND legacy_id = :i AND deleted_at IS NULL"),
            {"i": int(top["collection_id"] or 0)}).scalar()
        for article_page in children[int(top["id"])]:
            article = _page_item(target, int(article_page["id"]))
            if article is None:
                continue
            target.execute(text("UPDATE cnt_article SET parent_item_id = NULL WHERE item_id = :i"), {"i": article})
            order = target.execute(text("SELECT COALESCE(MAX(display_order), -1) FROM cnt_content_section "
                                        "WHERE item_id = :i AND section_type_id = :t"), {"i": article, "t": extra}).scalar()
            media_order = target.execute(text("SELECT COALESCE(MAX(display_order), 0) FROM cnt_item_media "
                                              "WHERE item_id = :i"), {"i": article}).scalar()

            def walk(parent_id: int, level: int):
                for p in children[parent_id]:
                    yield p, level
                    yield from walk(int(p["id"]), 2)
            for page, level in walk(int(article_page["id"]), 1):
                sub_item = _page_item(target, int(page["id"]))
                if sub_item is None:
                    continue  # moved already
                order += 1
                target.execute(text(
                    "INSERT INTO cnt_content_section (item_id, section_type_id, title, heading_level, html_text, "
                    "display_order) VALUES (:i, :t, :title, :lvl, :h, :o)"),
                    {"i": article, "t": extra, "title": r.plain_text(page["title"], 255) or "Section", "lvl": level,
                     "h": _description(target, sub_item), "o": order})
                counts["page_made_a_section"] += 1
                for media_id, role in target.execute(text(
                        "SELECT media_id, role FROM cnt_item_media WHERE item_id = :i AND role IN ('video', 'cover') "
                        "ORDER BY display_order, media_id"), {"i": sub_item}).all():
                    new_role = "video" if role == "video" else "gallery"
                    if not target.execute(text("SELECT 1 FROM cnt_item_media WHERE item_id = :i AND media_id = :m "
                                               "AND role = :r"), {"i": article, "m": media_id, "r": new_role}).first():
                        media_order += 1
                        target.execute(text("INSERT INTO cnt_item_media (item_id, media_id, role, display_order) "
                                            "VALUES (:i, :m, :r, :o)"),
                                       {"i": article, "m": media_id, "r": new_role, "o": media_order})
                        counts["page_media_moved_to_article"] += 1
                _retire_page(target, sub_item)
            if collection is not None and not target.execute(text(
                    "SELECT 1 FROM cnt_membership WHERE collection_item_id = :c AND item_id = :i"),
                    {"c": collection, "i": article}).first():
                last = target.execute(text("SELECT COALESCE(MAX(display_order), 0) FROM cnt_membership "
                                           "WHERE collection_item_id = :c"), {"c": collection}).scalar()
                target.execute(text("INSERT INTO cnt_membership (collection_item_id, item_id, is_preview, display_order) "
                                    "VALUES (:c, :i, 0, :o)"), {"c": collection, "i": article, "o": last + 1})
                counts["article_listed_in_collection"] += 1
        if top_item is not None:
            intro = _description(target, top_item)
            if collection is not None and intro and not _description(target, collection):
                target.execute(text("INSERT INTO cnt_content_section (item_id, section_type_id, title, html_text, "
                                    "display_order) VALUES (:i, :t, NULL, :h, 0)"),
                               {"i": collection, "t": description, "h": intro})
                counts["top_page_made_collection_intro"] += 1
            for media_id, role in target.execute(text("SELECT media_id, role FROM cnt_item_media WHERE item_id = :i"),
                                                 {"i": top_item}).all():
                if collection is not None and not target.execute(text(
                        "SELECT 1 FROM cnt_item_media WHERE item_id = :c AND role = :r"), {"c": collection, "r": role}).first():
                    target.execute(text("INSERT INTO cnt_item_media (item_id, media_id, role, display_order) "
                                        "VALUES (:c, :m, :r, 0)"), {"c": collection, "m": media_id, "r": role})
            _retire_page(target, top_item)
            counts["top_page_retired"] += 1


LATEST_FROM = datetime(2026, 12, 6)  # when the old What's new list was copied in


def latest_from_old_site(legacy: Connection, target: Connection, counts: Counter) -> None:
    if target.execute(text("SELECT 1 FROM cnt_latest")).first():
        return
    position = 0
    for row in _rows(legacy, "SELECT table_id, table_name, webinar_dispaly_upto FROM tb_whatsnew_home "
                             "WHERE status = 1 ORDER BY id DESC"):
        item = target.execute(text(
            "SELECT i.id FROM cnt_item i JOIN cnt_collection c ON c.item_id = i.id AND c.kind = 'programme' "
            "WHERE i.legacy_table = :t AND i.legacy_id = :i AND i.deleted_at IS NULL"),
            {"t": row["table_name"], "i": int(row["table_id"])}).scalar()
        if item is None or target.execute(text("SELECT 1 FROM cnt_latest WHERE item_id = :i"), {"i": item}).first():
            counts["latest_old_entry_skipped"] += 1
            continue
        position += 1  # the old list's order, newest first: each a minute older than the one before
        target.execute(text("INSERT INTO cnt_latest (item_id, added_at, show_until) VALUES (:i, :a, :u)"),
                       {"i": item, "a": LATEST_FROM - timedelta(minutes=position),
                        "u": r.legacy_datetime(row["webinar_dispaly_upto"])})
        counts["latest_from_old_site"] += 1


HIDDEN_CATEGORIES = (4, 13, 14, 15, 19, 20)  # tb_category ids: Mohiniyatam, NatyaSutraLive and its workshop kinds
HIDDEN_LEVELS = (8, 12)  # tb_level ids: Workshop / Webinar, Javelis


def art_forms_and_programmes(legacy: Connection, target: Connection, counts: Counter) -> None:
    if target.execute(text("SELECT 1 FROM dim_level WHERE slug IS NOT NULL")).first():
        return
    for position, row in enumerate(_rows(legacy, "SELECT id FROM tb_level ORDER BY id"), start=1):
        target.execute(text("UPDATE dim_level SET sort_order = :o WHERE legacy_table = 'tb_level' AND legacy_id = :i "
                            "AND sort_order = 0"), {"o": position, "i": row["id"]})
    for row in _rows(legacy, "SELECT id, filename FROM tb_level WHERE filename IS NOT NULL AND filename <> ''"):
        done = target.execute(text(
            "UPDATE dim_level SET slug = :s WHERE legacy_table = 'tb_level' AND legacy_id = :i AND slug IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM (SELECT id FROM dim_level WHERE slug = :s) taken)"),
            {"s": row["filename"].strip().lower(), "i": row["id"]}).rowcount
        counts["programme_address_set"] += done
    hidden = target.execute(text(
        "UPDATE dim_category SET is_active = 0 WHERE legacy_table = 'tb_category' AND is_active = 1 "
        f"AND legacy_id IN ({', '.join(str(i) for i in HIDDEN_CATEGORIES)})")).rowcount
    hidden += target.execute(text(
        "UPDATE dim_level SET is_active = 0 WHERE is_active = 1 AND (legacy_table = 'tb_level_sub' OR "
        f"(legacy_table = 'tb_level' AND legacy_id IN ({', '.join(str(i) for i in HIDDEN_LEVELS)})))")).rowcount
    counts["leftover_hidden"] += hidden


def _seo(row: dict) -> tuple[str | None, str | None]:
    return ((row.get("meta_title") or "").strip()[:255] or None,
            (row.get("meta_description") or "").strip()[:500] or None)


def seo_from_old_site(legacy: Connection, target: Connection, counts: Counter) -> None:
    for table in ("tb_guru_basics", "tb_music_artist"):
        if not {"meta_title", "meta_description"} <= _columns(legacy, table):
            continue
        for row in _rows(legacy, f"SELECT id, meta_title, meta_description FROM {table}"):
            title, description = _seo(row)
            person = target.execute(text("SELECT id FROM usr_contributors WHERE legacy_table = :t AND legacy_id = :i"),
                                    {"t": table, "i": row["id"]}).scalar()
            if person is None or not (title or description):
                continue
            profile = target.execute(text("SELECT meta_title, meta_description FROM usr_contributor_profiles "
                                          "WHERE contributor_id = :c"), {"c": person}).first()
            if profile is None:
                target.execute(text("INSERT INTO usr_contributor_profiles (contributor_id, meta_title, meta_description) "
                                    "VALUES (:c, :t, :d)"), {"c": person, "t": title, "d": description})
            elif profile[0] is None and profile[1] is None:
                target.execute(text("UPDATE usr_contributor_profiles SET meta_title = :t, meta_description = :d "
                                    "WHERE contributor_id = :c"), {"c": person, "t": title, "d": description})
            else:
                continue
            counts["person_seo_from_old_site"] += 1
    for row in _rows(legacy, "SELECT id, meta_title, meta_description FROM tb_level"):
        title, description = _seo(row)
        if title or description:
            counts["programme_seo_from_old_site"] += target.execute(text(
                "UPDATE dim_level SET meta_title = :t, meta_description = :d WHERE legacy_table = 'tb_level' "
                "AND legacy_id = :i AND meta_title IS NULL AND meta_description IS NULL"),
                {"t": title, "d": description, "i": row["id"]}).rowcount


INSTAGRAM_REEL = re.compile(r"https://(?:www\.)?instagram\.com/(?:reel|reels|p|tv)/[A-Za-z0-9_-]+/?")


def galleries_and_music(legacy: Connection, target: Connection, counts: Counter) -> None:
    for table in ("tb_pgallery", "tb_vgallery"):
        for row in _rows(legacy, f"SELECT id, display_order FROM {table}"):
            counts["gallery_order_from_old_site"] += target.execute(text(
                "UPDATE cnt_collection c JOIN cnt_item i ON i.id = c.item_id SET c.sort_order = :o "
                "WHERE i.legacy_table = :t AND i.legacy_id = :i AND c.sort_order IS NULL "
                "AND c.kind IN ('photo_gallery', 'video_gallery')"),
                {"o": max(0, min(int(row["display_order"] or 0), 65535)), "t": table, "i": row["id"]}).rowcount
    for row in _rows(legacy, "SELECT id, v_code FROM tb_vgallery_videos WHERE v_code LIKE '%instagram.com%'"):
        found = INSTAGRAM_REEL.search(unescape(row["v_code"] or ""))
        if not found:
            continue
        link = found.group(0) if found.group(0).endswith("/") else found.group(0) + "/"
        counts["gallery_reel_link_from_old_site"] += target.execute(text(
            "UPDATE cnt_media m JOIN cnt_item i ON i.id = m.item_id SET m.source = 'instagram', m.external_ref = :u "
            "WHERE i.legacy_table = 'tb_vgallery_videos' AND i.legacy_id = :i AND m.external_ref IS NULL"),
            {"u": link, "i": row["id"]}).rowcount
    for row in _rows(legacy, "SELECT * FROM tb_music_category"):
        where = "WHERE legacy_table = 'tb_music_category' AND legacy_id = :i AND domain = 'music'"
        slug = re.sub(r"[^a-z0-9]+", "-", (row.get("filename") or "").strip().lower()).strip("-")[:120]
        if slug and not target.execute(text("SELECT 1 FROM dim_category WHERE domain = 'music' AND slug = :s"),
                                       {"s": slug}).first():
            counts["music_category_address_from_old_site"] += target.execute(text(
                f"UPDATE dim_category SET slug = :s {where} AND slug IS NULL"), {"s": slug, "i": row["id"]}).rowcount
        title, description = _seo(row)
        if title or description:
            counts["music_category_seo_from_old_site"] += target.execute(text(
                f"UPDATE dim_category SET meta_title = :t, meta_description = :d {where} "
                "AND meta_title IS NULL AND meta_description IS NULL"),
                {"t": title, "d": description, "i": row["id"]}).rowcount
        about = r.plain_text(row.get("description"), 500) or ""
        if about:
            target.execute(text(f"UPDATE dim_category SET description = :d {where} AND description IS NULL"),
                           {"d": about, "i": row["id"]})


# The old site kept these people twice, as a guru and as a music artist: (merged away, kept), by old table and id.
SAME_PERSON = (
    (("tb_music_artist", 6), ("tb_guru_basics", 31)),   # Dr Deepti Omchery Bhalla
    (("tb_music_artist", 18), ("tb_guru_basics", 18)),  # Dr Rajashree Warrier
)
# Tables that point at a person, and how a merge moves them. Rows that would clash with one the kept
# person already has (same album and role, same category, same login) stay with the record merged away.
PERSON_TABLES = ("cnt_item_contributor", "usr_contributor_categories", "usr_contributor_links", "usr_contributor_social_links",
                 "usr_bank_accounts", "rev_split_rule_line", "rev_revenue_line", "rev_payout")
PROFILE_FIELDS = ("short_bio", "website", "email", "mobile", "whatsapp", "address", "profile_image_key", "banner_image_key",
                  "share_image_key", "portfolio_key", "meta_title", "meta_description")


def _person(target: Connection, table: str, legacy_id: int) -> int | None:
    return target.execute(text("SELECT id FROM usr_contributors WHERE legacy_table = :t AND legacy_id = :i"),
                          {"t": table, "i": legacy_id}).scalar()


def merge_people(target: Connection, gone: int, kept: int, counts: Counter) -> None:
    for table in PERSON_TABLES:
        target.execute(text(f"UPDATE IGNORE {table} SET contributor_id = :k WHERE contributor_id = :g"), {"k": kept, "g": gone})
    # its own "About" text moves too, switched off: the kept page already has a biography
    target.execute(text("UPDATE usr_contributor_descriptions SET contributor_id = :k, is_active = 0 WHERE contributor_id = :g"),
                   {"k": kept, "g": gone})
    columns = {row[0] for row in target.execute(text("SHOW COLUMNS FROM usr_contributor_profiles"))}
    fields = [f for f in PROFILE_FIELDS if f in columns]
    other = target.execute(text(f"SELECT {', '.join(fields)} FROM usr_contributor_profiles WHERE contributor_id = :g"),
                           {"g": gone}).mappings().first()
    if other:
        if not target.execute(text("SELECT 1 FROM usr_contributor_profiles WHERE contributor_id = :k"), {"k": kept}).first():
            target.execute(text("INSERT INTO usr_contributor_profiles (contributor_id) VALUES (:k)"), {"k": kept})
        for field in fields:
            if other[field]:
                target.execute(text(f"UPDATE usr_contributor_profiles SET {field} = :v WHERE contributor_id = :k "
                                    f"AND ({field} IS NULL OR {field} = '')"), {"v": other[field], "k": kept})
    target.execute(text("UPDATE usr_contributors SET merged_into_id = :k, status = 'inactive', profile_status = 'draft' "
                        "WHERE id = :g"), {"k": kept, "g": gone})
    counts["people_merged"] += 1


def artist_kinds(legacy: Connection, target: Connection, counts: Counter) -> None:
    for (gone_table, gone_id), (kept_table, kept_id) in SAME_PERSON:
        gone, kept = _person(target, gone_table, gone_id), _person(target, kept_table, kept_id)
        if gone and kept and not target.execute(text("SELECT merged_into_id FROM usr_contributors WHERE id = :g"),
                                                {"g": gone}).scalar():
            merge_people(target, gone, kept, counts)
    if target.execute(text("SELECT 1 FROM usr_contributor_area")).first():
        return  # kinds are set once, so the team's own choices are never undone
    areas = {row["category_domain"]: row["id"] for row in _rows(target, "SELECT id, category_domain FROM dim_class_area")}
    senior = {int(row["id"]) for row in _rows(legacy, "SELECT id FROM tb_guru_basics WHERE sernior_artist = 'y'")}
    people = _rows(target, "SELECT id, contributor_type, legacy_table, legacy_id FROM usr_contributors "
                           "WHERE merged_into_id IS NULL AND contributor_type <> 'producer' "
                           "AND (legacy_table IS NULL OR legacy_table <> 'tb_other_artist')")
    for person in people:
        found: dict[str, list[int]] = defaultdict(list)
        for row in _rows(target, "SELECT d.id, d.domain, d.is_active AS shown, cc.is_active AS used FROM usr_contributor_categories cc "
                                 "JOIN dim_category d ON d.id = cc.category_id WHERE cc.contributor_id = :c", c=person["id"]):
            if row["shown"] and row["used"]:
                found[row["domain"]].append(row["id"])
        kinds = set(found)
        if person["contributor_type"] == "guru" and not kinds:
            kinds.add("dance")  # a guru with no dance form yet is still a dance artist
        if person["legacy_table"] == "tb_music_artist" and "music" not in kinds:
            kinds.add("music")
        for domain in sorted(kinds):
            if domain not in areas:
                continue
            choices = sorted(set(found.get(domain, [])))
            level = None
            if domain == "dance":
                level = "veteran" if (person["legacy_table"] == "tb_guru_basics" and person["legacy_id"] in senior) else "contemporary"
            target.execute(text("INSERT INTO usr_contributor_area (contributor_id, area_id, main_category_id, guru_level) "
                                "VALUES (:c, :a, :m, :l)"),
                           {"c": person["id"], "a": areas[domain], "m": choices[0] if len(choices) == 1 else None, "l": level})
            counts[f"{domain}_artists_from_old_site"] += 1
            if level == "veteran":
                counts["veteran_gurus_from_old_site"] += 1


def free_classes_left(target: Connection) -> int:
    """Classes still priced free (a class is never free). Reported, never changed here."""
    return target.execute(text(
        "SELECT COUNT(*) FROM cnt_collection c JOIN cnt_item i ON i.id = c.item_id "
        "JOIN cnt_price p ON p.item_id = c.item_id "
        "WHERE c.kind = 'programme' AND c.format = 'class' AND i.deleted_at IS NULL "
        "AND p.is_active = 1 AND p.price_kind = 'fresh' AND p.access_model = 'free'")).scalar()


def count(target: Connection, sql: str) -> int:
    return target.execute(text(sql)).scalar()


def notes(target: Connection) -> dict[str, int]:
    """What is left for a person to look at. Not changes, so a second run still reports nothing to do."""
    return {
        "live_without_a_date": target.execute(text(
            "SELECT COUNT(*) FROM cnt_item WHERE status = 'published' AND published_from IS NULL "
            "AND deleted_at IS NULL AND kind <> 'media'")).scalar(),
        "free_classes": free_classes_left(target),
        "class_videos_with_no_link": count(target,
            "SELECT COUNT(*) FROM cnt_membership m JOIN cnt_collection c ON c.item_id = m.collection_item_id "
            "JOIN cnt_item ci ON ci.id = c.item_id JOIN cnt_media md ON md.item_id = m.item_id "
            "WHERE c.kind = 'programme' AND ci.deleted_at IS NULL AND md.external_ref IS NULL "
            "AND md.storage_key IS NULL"),
        "free_playlist_videos_not_on_youtube": count(target,
            "SELECT COUNT(*) FROM cnt_membership m JOIN cnt_collection c ON c.item_id = m.collection_item_id "
            "JOIN cnt_item ci ON ci.id = c.item_id JOIN cnt_media md ON md.item_id = m.item_id "
            "WHERE c.kind = 'video_playlist' AND ci.deleted_at IS NULL AND md.source <> 'youtube'"),
    }


def apply(legacy: Connection, target: Connection) -> Counter:
    if not target.execute(text("SELECT 1 FROM dim_class_area WHERE code = 'dance'")).first():
        raise RuntimeError("Class sections are missing. Run db/migrate.py first (018, 020 and 021).")
    if not target.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() "
                               "AND table_name = 'cnt_latest'")).first():
        raise RuntimeError("The Latest list is missing. Run db/migrate.py first (021).")
    if not target.execute(text("SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() "
                               "AND table_name = 'dim_level' AND column_name = 'slug'")).first():
        raise RuntimeError("Programme addresses are missing. Run db/migrate.py first (022).")
    if not target.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() "
                               "AND table_name = 'cnt_site_page'")).first():
        raise RuntimeError("The SEO columns are missing. Run db/migrate.py first (023).")
    if not target.execute(text("SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() "
                               "AND table_name = 'dim_category' AND column_name = 'slug'")).first():
        raise RuntimeError("The gallery and music category columns are missing. Run db/migrate.py first (024).")
    if not target.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() "
                               "AND table_name = 'usr_contributor_area'")).first():
        raise RuntimeError("The artist kinds table is missing. Run db/migrate.py first (025).")
    counts: Counter = Counter()
    move_class_audio(legacy, target, counts)
    unlink_deleted_audio(target, counts)
    free_classes_to_playlists(target, counts)
    delete_neela_varnam(legacy, target, counts)
    live_dates(legacy, target, counts)
    publish_people(legacy, target, counts)
    trailer_links(target, counts)
    trailer_marks(target, counts)
    new_trailers(target, counts)
    long_pages(legacy, target, counts)
    latest_from_old_site(legacy, target, counts)
    art_forms_and_programmes(legacy, target, counts)
    seo_from_old_site(legacy, target, counts)
    galleries_and_music(legacy, target, counts)
    artist_kinds(legacy, target, counts)
    return +counts  # only what changed
