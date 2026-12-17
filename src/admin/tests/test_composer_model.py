"""The page composer's data (058_page_composer.sql) and the fill rules (app.fill_rules).

- The fill rules accept and refuse what they should, slot by slot.
- Every baseline composition seeded in 058 passes the fill rules, so a migrated site has a valid page for every
  fixed page and every kind of subject.
- The mudra seed holds the 52 mudras of the Abhinaya Darpana, each once.
- The new tables work through the ORM, and the rules read ORM rows as well as seed rows.
"""

import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))

from migrate import DDL_DIR  # noqa: E402
from seed_sql import seed_state  # noqa: E402

from app import fill_rules as rules  # noqa: E402
from app.models import (CmsBlock, CmsBlockSlot, CmsLayout, CmsPageTemplate, CmsPlacement, CmsSlotFill,  # noqa: E402
                        CmsSlotPick, CmsZone, DimMudraGroup, Item, Mudra, SitePage)

MIGRATION = "058_page_composer.sql"


def slot(slot_type, content_type=None, max_length=None, is_required=True, fallback_value=None, slug="s", id=1):
    return SimpleNamespace(id=id, slug=slug, slot_type=slot_type, content_type=content_type, max_length=max_length,
                           is_required=is_required, fallback_value=fallback_value)


# ---------------------------------------------------------------------------------------------------------------
# One fill
# ---------------------------------------------------------------------------------------------------------------

def test_text_must_fit_the_slot():
    headline = slot("text", max_length=20)
    assert rules.check_fill(headline, "text", {"text": "Discover Mohiniyattam"}, None) == [
        "the text is 21 characters; the most is 20"]
    assert rules.check_fill(headline, "text", {"text": "Discover dance"}, None) == []
    assert rules.check_fill(headline, "text", {"text": ""}, None)          # empty
    assert rules.check_fill(headline, "text", {"words": "x"}, None)        # unknown key


def test_buttons_and_pictures_are_checked():
    button = slot("cta")
    assert rules.check_fill(button, "text", {"label": "Enrol", "url": "/classes/x", "style": "primary"}, None) == []
    assert rules.check_fill(button, "text", {"label": "Enrol", "url": "javascript:alert(1)"}, None)
    assert rules.check_fill(button, "text", {"label": "Enrol", "url": "#enrol"}, None) == []   # on the same page
    assert rules.check_fill(button, "text", {"label": "Enrol", "url": "#"}, None)
    assert rules.check_fill(button, "text", {"label": "Enrol", "url": "/x", "style": "loud"}, None)
    picture = slot("media")
    assert rules.check_fill(picture, "text", {"image_key": "site/home/hero.webp"}, None) == []
    assert rules.check_fill(picture, "text", {"video_url": "https://youtu.be/x"}, None) == []
    assert rules.check_fill(picture, "text", {"video_url": "http://youtu.be/x"}, None)
    assert rules.check_fill(picture, "text", {"image_key": "a.webp", "video_url": "https://youtu.be/x"}, None)
    assert rules.check_fill(picture, "text", {"image_key": "../secret"}, None)


def test_a_source_must_suit_the_slot_type():
    assert rules.check_fill(slot("text"), "query", {"subject": "class"}, None) == [
        "a text slot cannot be filled from query"]
    assert rules.check_fill(slot("content_array", "card", 6), "text", {"text": "x"}, None)
    assert rules.check_fill(slot("text"), "magic", {}, None) == ["unknown source 'magic'"]


def test_entity_fields_need_an_entity_page_and_the_right_type():
    headline = slot("text", max_length=80)
    assert rules.check_fill(headline, "entity", {"field": "title"}, "class") == []
    assert rules.check_fill(headline, "entity", {"field": "title"}, None) == [
        "a fixed page has no subject to read from"]
    assert rules.check_fill(headline, "entity", {"field": "colour"}, "class") == ["a class has no field 'colour'"]
    assert rules.check_fill(headline, "entity", {"field": "cover"}, "class") == [
        "class.cover is media, the slot is text"]
    # A guru from a class page fits a slot for cards, but the class's lessons do not.
    cards = slot("content_ref", "card")
    assert rules.check_fill(cards, "entity", {"field": "self"}, "class") == []
    assert rules.check_fill(slot("content_array", "card", 12), "entity", {"field": "parts"}, "class") == [
        "class.parts gives part, the slot takes card"]


def test_queries_match_their_slot_and_page():
    cards = slot("content_array", "card", 12)
    ok = {"subject": "class", "category": "{subject}", "sort": "popular", "limit": 6}
    assert rules.check_fill(cards, "query", ok, "dance_form") == []
    assert rules.check_fill(cards, "query", ok, None) == ["category {subject} needs an entity page"]
    assert rules.check_fill(cards, "query", ok, "mudra") == ["a mudra page cannot supply category {subject}"]
    assert rules.check_fill(cards, "query", {**ok, "limit": 20}, "dance_form") == [
        "limit 20 is more than the slot's 12"]
    assert rules.check_fill(cards, "query", {"subject": "class", "mudra_group": "x"}, None) == [
        "class cannot be filtered by mudra_group"]
    assert rules.check_fill(cards, "query", {"subject": "class", "cost": "cheap"}, None) == [
        "cost must be one of ['free', 'paid']"]
    assert rules.check_fill(cards, "query", {"subject": "class", "sort": "colour"}, None) == [
        "class cannot be sorted by colour"]
    assert rules.check_fill(cards, "query", {"subject": "guru", "exclude_subject": True}, "class") == [
        "leaving out the page's subject needs a guru page"]
    assert rules.check_fill(cards, "query", {"subject": "review"}, None) == ["a card slot cannot show review"]
    testimonials = slot("content_array", "testimonial", 6)
    assert rules.check_fill(testimonials, "query", {"subject": "review", "item": "{subject}", "sort": "rating"},
                            "class") == []


def test_event_slots_take_workshops_and_one_item_slots_take_one():
    event = slot("content_ref", "event")
    assert rules.check_fill(event, "query", {"subject": "class", "format": "workshop", "sort": "starts_soon",
                                             "limit": 1}, None) == []
    assert rules.check_fill(event, "query", {"subject": "class", "format": "class", "limit": 1}, None) == [
        "an event slot needs format workshop or webinar"]
    assert rules.check_fill(event, "query", {"subject": "class", "format": "webinar", "limit": 3}, None) == [
        "a slot for one item takes limit 1"]


def test_search_is_the_only_query_across_every_subject():
    results = slot("content_array", "card", 48)
    assert rules.check_fill(results, "query", {"subject": "any", "search": True, "sort": "relevance",
                                               "limit": 48}, None) == []
    assert rules.check_fill(results, "query", {"subject": "any", "sort": "relevance"}, None) == [
        "subject any is only for search"]


def test_hand_picked_lists_point_at_the_right_things():
    cards = slot("content_array", "card", 3)
    assert rules.check_fill(cards, "picked", None, None, ["item", "contributor"]) == []   # a class and a guru
    assert rules.check_fill(cards, "picked", None, None, ["review"]) == [
        "pick 1 is a review; the slot takes contributor, item"]
    assert rules.check_fill(cards, "picked", None, None, ["item"] * 4) == ["4 picked; the most is 3"]
    assert rules.check_fill(cards, "picked", None, None, []) == ["pick at least one"]
    assert rules.check_fill(cards, "picked", {"subject": "class"}, None, ["item"])
    assert rules.check_fill(slot("content_ref", "testimonial"), "picked", None, None, ["review", "review"]) == [
        "2 picked; the most is 1"]
    assert rules.check_fill(cards, "query", {"subject": "class"}, None, ["item"]) == [
        "only a hand-picked fill has picked rows"]


def test_subject_of_item():
    assert rules.subject_of_item("collection", "programme") == "class"
    assert rules.subject_of_item("collection", "category") == "dance_form"
    assert rules.subject_of_item("media", media_type="video") == "video"
    assert rules.subject_of_item("media", media_type="photo") is None
    assert rules.subject_of_item("mudra") == "mudra"


def test_every_subject_and_content_type_is_known_everywhere():
    for content_type, subjects in rules.CONTENT_TYPES.items():
        assert subjects <= set(rules.SUBJECTS), content_type
    for subject in rules.PAGE_SUBJECTS:
        assert subject in rules.SUBJECTS and subject in rules.ENTITY_FIELDS
    for subject, fields in rules.ENTITY_FIELDS.items():
        for name, f in fields.items():
            assert f.slot_type in rules.SLOT_SOURCES, (subject, name)
            assert (f.content_type is None) == (f.slot_type not in ("content_ref", "content_array")), (subject, name)
            assert f.content_type is None or f.content_type in rules.CONTENT_TYPES, (subject, name)
    for name, subjects in rules.SUBJECT_FILTERS.items():
        assert subjects <= set(rules.PAGE_SUBJECTS), name


# ---------------------------------------------------------------------------------------------------------------
# The seeded baseline compositions
# ---------------------------------------------------------------------------------------------------------------

FIXED_TEMPLATE = re.compile(r"INSERT INTO cms_page_template \(id, code, name, site_page_id\)\s*SELECT (\d+), "
                            r"'(\w+)', '([^']*)', id FROM cnt_site_page WHERE path = '([^']*)'")
ADDED_PAGE = re.compile(r"INSERT INTO cnt_site_page \(path, name, sort_order\)\s*SELECT '([^']*)'")


def _ns(row: dict) -> SimpleNamespace:
    def value(key, v):
        if v is None or key in ("slug", "code", "name", "label", "subject", "route_prefix", "path", "source"):
            return v
        if key in ("is_active", "is_required", "can_skip", "can_promote"):
            return v == "1"
        if key.endswith("_id") or key in ("id", "sort_order", "max_length", "priority"):
            return int(v) if re.fullmatch(r"-?\d+", v) else v
        return v
    return SimpleNamespace(**{k: value(k, v) for k, v in row.items()})


@pytest.fixture(scope="module")
def seed():
    state = seed_state("000_11_seed.sql", MIGRATION)
    sql = (DDL_DIR / MIGRATION).read_text(encoding="utf-8")
    pages = {r["path"]: int(r["id"]) for r in state["cnt_site_page"]}
    for n, path in enumerate(ADDED_PAGE.findall(sql), start=1000):
        pages.setdefault(path, n)
    templates = [SimpleNamespace(**{"site_page_id": None, **vars(_ns(r))}) for r in state["cms_page_template"]]
    for tid, code, name, path in FIXED_TEMPLATE.findall(sql):
        assert path in pages, f"template {code} is for {path}, which is not a page of the site"
        templates.append(SimpleNamespace(id=int(tid), code=code, name=name, site_page_id=pages[path], subject=None,
                                         route_prefix=None, path=path))
    return {"state": state, "templates": templates, "sql": sql}


def _composition(seed, template) -> rules.Composition:
    state = seed["state"]
    placements = [_ns(r) for r in state["cms_placement"] if int(r["template_id"]) == template.id]
    for p in placements:
        for name in ("replaces_placement_id", "experience_id", "learning_states", "confidence_min",
                     "confidence_max", "variant_id"):
            p.__dict__.setdefault(name, None)
        p.__dict__.setdefault("is_active", True)
    ids = {p.id for p in placements}
    slots: dict[int, list] = {}
    for r in state["cms_block_slot"]:
        slots.setdefault(int(r["block_id"]), []).append(_ns(r))
    return rules.Composition(
        template=template, placements=placements,
        fills=[_ns(r) for r in state["cms_slot_fill"] if int(r["placement_id"]) in ids],
        blocks={int(r["id"]): _ns(r) for r in state["cms_block"]}, slots=slots,
        zones={int(r["id"]): _ns(r) for r in state["cms_zone"]},
        variants={int(r["id"]): _ns(r) for r in state["cms_block_variant"]})


def test_every_page_and_every_subject_has_a_template(seed):
    templates = seed["templates"]
    assert len({t.id for t in templates}) == len(templates) == 28
    assert len({t.code for t in templates}) == len(templates)
    assert {t.subject for t in templates if t.subject} == set(rules.PAGE_SUBJECTS)
    fixed = {t.path for t in templates if t.subject is None}
    first_list = {r["path"] for r in seed["state"]["cnt_site_page"]}
    assert first_list <= fixed, f"site pages with no template: {sorted(first_list - fixed)}"
    assert {"/search", "/mudras"} <= fixed
    prefixes = [t.route_prefix for t in templates if t.subject]
    assert len(set(prefixes)) == len(prefixes)


def test_every_seeded_composition_passes_the_fill_rules(seed):
    problems = []
    for template in seed["templates"]:
        problems += rules.check_template(_composition(seed, template))
    assert not problems, "\n".join(problems)


def test_placements_are_numbered_and_ordered_within_each_zone(seed):
    rows = seed["state"]["cms_placement"]
    assert [int(r["id"]) for r in rows] == list(range(1, len(rows) + 1))
    places = Counter((r["template_id"], r["zone_id"], r["sort_order"]) for r in rows)
    assert max(places.values()) == 1
    fills = seed["state"]["cms_slot_fill"]
    assert [int(r["id"]) for r in fills] == list(range(1, len(fills) + 1))


def test_the_check_catches_a_broken_composition(seed):
    home = next(t for t in seed["templates"] if t.code == "home")
    c = _composition(seed, home)
    hero = next(p for p in c.placements if p.block_id == 6)
    c.fills = [f for f in c.fills if not (f.placement_id == hero.id and f.slot_id == 14)]   # drop the headline
    c.placements.append(SimpleNamespace(id=999, template_id=home.id, zone_id=1, block_id=4, variant_id=None,
                                        sort_order=9, replaces_placement_id=None, experience_id=1,
                                        learning_states=None, confidence_min=None, confidence_max=None,
                                        is_active=True))
    problems = rules.check_template(c)
    assert f"home placement {hero.id}: hero.headline must be filled" in problems
    assert "home placement 999: cta_banner does not suit the orientation zone" in problems
    assert "home placement 999: only a placement that replaces another may have visitor conditions" in problems


def test_the_decision_and_orientation_zones_are_never_empty(seed):
    for template in seed["templates"]:
        zones = {int(r["zone_id"]) for r in seed["state"]["cms_placement"] if int(r["template_id"]) == template.id}
        assert {1, 6} <= zones, template.code


def test_block_slots_and_variants_hang_together(seed):
    state = seed["state"]
    blocks = {r["id"]: r for r in state["cms_block"]}
    assert len(blocks) == 19
    assert len({r["slug"] for r in blocks.values()}) == 19
    for r in state["cms_block_slot"]:
        assert r["block_id"] in blocks
        if r["slot_type"] in ("content_ref", "content_array"):
            assert r["content_type"] in rules.CONTENT_TYPES, r["slug"]
    for r in state["cms_block_variant"]:
        assert r["block_id"] in blocks
    for block in blocks.values():
        if block["is_active"] == "1":
            assert block["suited_zones"], f"{block['slug']} is in use but placed in no zone"
    assert blocks["5"]["is_active"] == "0"      # the conversation prompt waits for the agent
    assert blocks["12"]["is_active"] == "1"     # the video feature now has its zones


# ---------------------------------------------------------------------------------------------------------------
# Mudras
# ---------------------------------------------------------------------------------------------------------------

def test_the_52_mudras_are_seeded_once_each_as_drafts(seed):
    items = seed["state"]["cnt_item"]
    assert len(items) == 52 and {r["kind"] for r in items} == {"mudra"} and {r["status"] for r in items} == {"draft"}
    slugs = [r["slug"] for r in items]
    assert len(set(slugs)) == 52
    rows = re.findall(r"SELECT '([a-z]+)' AS slug, '([a-z\-]+)' AS grp", seed["sql"])
    assert sorted(slug for slug, _ in rows) == sorted(slugs)
    groups = Counter(group for _, group in rows)
    assert groups == {"asamyuta-hasta": 28, "samyuta-hasta": 24}
    assert {r["code"] for r in seed["state"]["dim_mudra_group"]} == set(groups)


# ---------------------------------------------------------------------------------------------------------------
# Through the ORM
# ---------------------------------------------------------------------------------------------------------------

def test_a_composition_saved_through_the_orm_passes_the_rules(db):
    db.add_all([CmsZone(id=1, code="orientation", name="Orientation", sort_order=1, can_skip=False),
                CmsZone(id=6, code="decision", name="Decision", sort_order=6, can_skip=False),
                CmsLayout(id=1, code="hero", name="Hero"), CmsLayout(id=3, code="card_grid", name="Card grid"),
                SitePage(id=1, path="/", name="Home")])
    db.flush()
    db.add_all([CmsBlock(id=6, slug="hero", name="Hero", layout_id=1, suited_zones=["orientation"]),
                CmsBlock(id=2, slug="class_grid", name="Class grid", layout_id=3,
                         suited_zones=["orientation", "decision"])])
    db.flush()
    db.add_all([CmsBlockSlot(id=14, block_id=6, slug="headline", slot_type="text", max_length=80),
                CmsBlockSlot(id=2, block_id=2, slug="items", slot_type="content_array", content_type="card",
                             max_length=12)])
    page = CmsPageTemplate(id=1, code="home", name="Home", site_page_id=1)
    db.add(page)
    db.flush()
    hero = CmsPlacement(template_id=1, zone_id=1, block_id=6, sort_order=1)
    grid = CmsPlacement(template_id=1, zone_id=6, block_id=2, sort_order=1)
    db.add_all([hero, grid])
    db.flush()
    item = Item(kind="mudra", slug="pataka", title="Pataka")
    group = DimMudraGroup(code="asamyuta-hasta", label="Asamyuta hasta mudras")
    db.add_all([item, group])
    db.flush()
    db.add(Mudra(item_id=item.id, group_id=group.id, meaning="Flag", display_order=1))
    fill_headline = CmsSlotFill(placement_id=hero.id, slot_id=14, source="text", config={"text": "Mudras"})
    fill_items = CmsSlotFill(placement_id=grid.id, slot_id=2, source="picked")
    db.add_all([fill_headline, fill_items])
    db.flush()
    db.add(CmsSlotPick(fill_id=fill_items.id, position=1, item_id=item.id))
    db.commit()

    c = rules.Composition(
        template=page, placements=[hero, grid], fills=[fill_headline, fill_items],
        picks={fill_items.id: [p for p in db.query(CmsSlotPick).all()]},
        blocks={b.id: b for b in db.query(CmsBlock)}, slots={6: [db.get(CmsBlockSlot, 14)],
                                                            2: [db.get(CmsBlockSlot, 2)]},
        zones={z.id: z for z in db.query(CmsZone)})
    assert rules.check_template(c) == []
    assert db.get(Mudra, item.id).meaning == "Flag"

    fill_items.source = "text"   # a grid of cards can't hold words
    assert rules.check_template(c) == [
        f"home placement {grid.id} class_grid.items: a content_array slot cannot be filled from text"]
