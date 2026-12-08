"""Put the old site's classes into sections, mark its workshops, and make its free albums free.

The old site kept these facts in places the first loads did not read:
- tb_category is one tree. Under "Dance" are the dance forms. Under "Indian Culture" (Ayurveda,
  Heritage, Music Video) and "Nature" (Afforestation) are culture topics. Under "NatyaSutraLive" are
  Online Workshop, Online Webinar, Hybrid Workshop and Offline Workshop.
- tb_programme.participating_in says how a workshop is attended: 0 online, 1 in person, 2 both (hybrid).
- tb_music_album.album_type is f (free) or p (paid). Free albums still have packages, mostly at Rs 0,
  three with a real price. The business decided the free mark wins (2026-12-06).

So:
- Culture topics move to the 'culture' category kind, so they are offered for Culture classes.
- Workshop categories stay on their classes, but not as the main category, and can no longer be
  chosen: format and mode say it now.
- Each class gets its section (dance, music or culture) and its format (class, workshop or webinar),
  and each workshop its mode and venue. A class an admin has already put in a section is left alone.
- Each workshop gets its start and end: the old day plus the time typed beside it (webinar_on with
  webinar_start_time, webinar_to with webinar_end_time). The first load read the days as empty.
- Each free album gets an active free price, and its other prices are made inactive (kept in history).
- The free workshops the business named (FREE_WORKSHOPS) are workshops, with an active free price.
- A workshop package of "0 days" (held by the first load as a data error) is a ticket to the live
  event, with its recordings kept for life (business answer, 2026-12-09).

Safe to run again: it changes only what is not yet done. Used by migrate_legacy_rest.py at the end
of the load, and by repair_class_sections.py on a database loaded before this existed.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection

import legacy_rules as r

DANCE_ROOT, CULTURE_ROOTS, LIVE_ROOT = 1, (6, 17), 13
WEBINAR_CATEGORIES = {13, 15}
MODES = {0: "online", 1: "in_person", 2: "hybrid"}
# Workshops that are not dance, by tb_programme id: the Ghazal workshop is music, Miyawaki is nature.
WORKSHOP_AREAS = {86: "music", 79: "culture"}
# Free classes whose typed category is music, not dance.
FREE_CLASS_MUSIC = {"instrumental"}
# Free workshops, by tb_programme id: filed under Online Webinar on the old site, but a free workshop
# (business answer, 2026-12-08): 42 "Dance As An Education". A workshop can be free; a class never is.
FREE_WORKSHOPS = {42}


def _rows(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def apply(legacy: Connection, target: Connection) -> Counter:
    counts: Counter = Counter()
    areas = {code: i for code, i in target.execute(text("SELECT code, id FROM dim_class_area"))}
    missing = {"dance", "music", "culture"} - set(areas)
    if missing:
        raise RuntimeError(f"Class sections {sorted(missing)} are missing. Run db/migrate.py first (018).")

    tree = {int(r["id"]): int(r["parent_id"] or 0) for r in _rows(legacy, "SELECT id, parent_id FROM tb_category")}
    culture = [c for c, parent in tree.items() if c in CULTURE_ROOTS or parent in CULTURE_ROOTS]
    live = [c for c, parent in tree.items() if c == LIVE_ROOT or parent == LIVE_ROOT]
    if culture:
        counts["category_to_culture"] += target.execute(text(
            "UPDATE dim_category SET domain = 'culture' WHERE legacy_table = 'tb_category' "
            "AND legacy_id IN :ids AND domain <> 'culture'").bindparams(ids=tuple(culture))).rowcount
    if live:
        counts["workshop_category_retired"] += target.execute(text(
            "UPDATE dim_category SET is_active = 0 WHERE legacy_table = 'tb_category' "
            "AND legacy_id IN :ids AND is_active = 1").bindparams(ids=tuple(live))).rowcount
        # Kept on the workshop, but no longer its main category: that would show "Offline Workshop" as
        # its dance form. The workshop's format and mode say the same thing now.
        counts["workshop_category_not_main"] += target.execute(text(
            "UPDATE cnt_item_category ic JOIN dim_category c ON c.id = ic.category_id SET ic.is_primary = 0 "
            "WHERE c.legacy_table = 'tb_category' AND c.legacy_id IN :ids AND ic.is_primary = 1"
            ).bindparams(ids=tuple(live))).rowcount

    def place(item_table: str, legacy_id: int, area: str, fmt: str = "class", mode=None, venue=None) -> None:
        changed = target.execute(text(
            "UPDATE cnt_collection c JOIN cnt_item i ON i.id = c.item_id "
            "SET c.area_id = :a, c.format = :f, c.delivery_mode = :m, c.venue = :v "
            "WHERE i.legacy_table = :t AND i.legacy_id = :li AND c.kind = 'programme' AND c.area_id IS NULL"),
            {"a": areas[area], "f": fmt, "m": mode, "v": venue, "t": item_table, "li": legacy_id}).rowcount
        if changed:
            counts[f"class_{area}_{fmt}"] += 1

    def when(day, clock) -> datetime | None:
        start = r.legacy_datetime(day)
        moment = r.legacy_clock(clock)
        return datetime.combine(start.date(), moment) if start and moment else start

    for p in _rows(legacy, "SELECT id, category_id, participating_in, venue, webinar_on, webinar_to, "
                           "webinar_start_time, webinar_end_time FROM tb_programme"):
        pid, category = int(p["id"]), int(p["category_id"] or 0)
        parent = tree.get(category, 0)
        if category in live:
            fmt = "webinar" if category in WEBINAR_CATEGORIES and pid not in FREE_WORKSHOPS else "workshop"
            venue = (p["venue"] or "").strip()[:255] or None
            place("tb_programme", pid, WORKSHOP_AREAS.get(pid, "dance"), fmt,
                  MODES.get(int(p["participating_in"] or 0)), venue if venue not in ("NULL",) else None)
            starts = when(p["webinar_on"], p["webinar_start_time"])
            ends = when(p["webinar_to"] or p["webinar_on"], p["webinar_end_time"])
            if starts:
                counts["workshop_dates"] += target.execute(text(
                    "UPDATE cnt_collection c JOIN cnt_item i ON i.id = c.item_id SET c.starts_at = :s, c.ends_at = :e "
                    "WHERE i.legacy_table = 'tb_programme' AND i.legacy_id = :li "
                    "AND (c.starts_at IS NULL OR (c.starts_at = DATE(c.starts_at) AND c.starts_at <> :s))"),
                    {"s": starts, "e": ends if ends and ends >= starts else None, "li": pid}).rowcount
        elif category in culture:
            place("tb_programme", pid, "culture")
        else:
            if parent != DANCE_ROOT and category:
                counts["class_dance_by_default"] += 1
            place("tb_programme", pid, "dance")

    for f in _rows(legacy, "SELECT id, category_text FROM tb_freeclass"):
        typed = (f["category_text"] or "").strip().lower()
        place("tb_freeclass", int(f["id"]), "music" if typed in FREE_CLASS_MUSIC else "dance")

    for pid in sorted(FREE_WORKSHOPS):
        item = target.execute(text(
            "SELECT id FROM cnt_item WHERE legacy_table = 'tb_programme' AND legacy_id = :li"), {"li": pid}).scalar()
        if item is None or target.execute(text(
                "SELECT 1 FROM cnt_price WHERE item_id = :i AND ((is_active = 1 AND price_kind = 'fresh' "
                "AND access_model = 'free') OR legacy_table = 'tb_programme')"), {"i": item}).first():
            continue
        target.execute(text("UPDATE cnt_price SET is_active = 0 WHERE item_id = :i AND is_active = 1"), {"i": item})
        target.execute(text(
            "INSERT INTO cnt_price (item_id, access_model, price_kind, price_inr, is_active, legacy_table, legacy_id) "
            "VALUES (:i, 'free', 'fresh', 0, 1, 'tb_programme', :li)"), {"i": item, "li": pid})
        counts["workshop_made_free"] += 1

    # A workshop package of "0 days" was a ticket to the live event (028_workshop_tickets.sql): it becomes
    # a ticket, recordings kept for life, and is on if it was public and nothing else is on.
    for pkg in _rows(legacy, "SELECT id, status FROM tb_cost_package WHERE item_type = '1' AND status <> 3 "
                             "AND IFNULL(valid_days, 0) = 0"):
        price = target.execute(text(
            "SELECT p.id, p.item_id FROM cnt_price p JOIN cnt_collection c ON c.item_id = p.item_id "
            "WHERE p.legacy_table = 'tb_cost_package' AND p.legacy_id = :li AND p.access_model = 'subscription' "
            "AND p.validity_value IS NULL AND p.validity_unit IS NULL AND p.price_inr > 0 "
            "AND c.kind = 'programme' AND c.format IN ('workshop', 'webinar')"), {"li": int(pkg["id"])}).first()
        if price is None:
            continue
        on = str(pkg["status"]) == "1" and not target.execute(text(
            "SELECT 1 FROM cnt_price WHERE item_id = :i AND is_active = 1 AND price_kind = 'fresh'"),
            {"i": price.item_id}).first()
        target.execute(text("UPDATE cnt_price SET access_model = 'ticket', validity_unit = 'lifetime', "
                            "is_active = :a WHERE id = :p"), {"a": 1 if on else 0, "p": price.id})
        counts["workshop_ticket"] += 1

    for a in _rows(legacy, "SELECT id FROM tb_music_album WHERE album_type = 'f'"):
        item = target.execute(text(
            "SELECT id FROM cnt_item WHERE legacy_table = 'tb_music_album' AND legacy_id = :li"),
            {"li": int(a["id"])}).scalar()
        if item is None:
            continue
        if target.execute(text(  # already free, or made free here before and since changed by an admin
                "SELECT 1 FROM cnt_price WHERE item_id = :i AND ((is_active = 1 AND price_kind = 'fresh' "
                "AND access_model = 'free') OR legacy_table = 'tb_music_album')"), {"i": item}).first():
            continue
        counts["album_paid_price_retired"] += target.execute(text(
            "UPDATE cnt_price SET is_active = 0 WHERE item_id = :i AND is_active = 1"), {"i": item}).rowcount
        target.execute(text(
            "INSERT INTO cnt_price (item_id, access_model, price_kind, price_inr, is_active, legacy_table, legacy_id) "
            "VALUES (:i, 'free', 'fresh', 0, 1, 'tb_music_album', :li)"), {"i": item, "li": int(a["id"])})
        counts["album_made_free"] += 1
    return +counts  # only what changed
