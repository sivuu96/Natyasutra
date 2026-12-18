"""GET /api/compose: the real seeded compositions, filled with content made in each test."""

from datetime import datetime, timedelta

import pytest
from conftest import NOW, a_class, block, blocks, category, compose, guru, mudras_from_seed, picture, review

from app import models as m

FIXED_PAGES = ["/", "/dance-classes", "/beyond-dance", "/workshops", "/free", "/music", "/gurus", "/shop",
               "/latest", "/photo-gallery", "/video-gallery", "/search", "/mudras", "/about", "/contact"]


# ---------------------------------------------------------------------------------------------------------------
# Every page, and the page's shape
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", FIXED_PAGES)
def test_every_fixed_page_composes_on_an_empty_site_with_its_first_and_last_step(client, path):
    """Even with no content at all, every fixed page has its orientation (hero) and decision (call to action):
    the two zones a page can't skip."""
    body = compose(client, path)
    zones = [b["zone"] for b in body["blocks"]]
    assert zones[0] == "orientation"
    assert "decision" in zones
    assert body["page"]["path"] == path
    assert body["page"]["subject"] is None


def test_blocks_come_in_zone_order_with_their_layout_and_texts(client):
    body = compose(client, "/")
    order = ["orientation", "context", "exploration", "guidance", "proof", "decision", "continuation"]
    zones = [b["zone"] for b in body["blocks"]]
    assert zones == sorted(zones, key=order.index)
    hero = block(body, "hero")
    assert hero["layout"] == "hero"
    assert hero["slots"]["headline"] == "Discover the beauty of Indian classical dance"
    assert hero["slots"]["cta_primary"] == {"kind": "cta", "label": "Explore classes", "url": "/dance-classes",
                                            "style": "primary"}


def test_the_hero_picture_falls_back_to_the_default_when_the_page_has_none(client):
    hero = block(compose(client, "/"), "hero")
    assert hero["slots"]["media"] == {"kind": "media", "type": "image", "key": "site/defaults/hero.webp",
                                      "url": "https://media.test/site/defaults/hero.webp", "alt": None}


def test_a_block_whose_required_list_is_empty_is_left_out(client, db):
    """No classes and no gurus: the home page's grids and testimonials go, the story and the call stay."""
    slugs = [b["block_slug"] for b in compose(client, "/")["blocks"]]
    assert "class_grid" not in slugs and "testimonial" not in slugs and "dance_form_explorer" not in slugs
    assert "story" in slugs and "cta_banner" in slugs

    form = category(db, "bharatanatyam", "Bharatanatyam")
    a_class(db, "adavus", form=form, teacher=guru(db, "Leela Samson", form))
    slugs = [b["block_slug"] for b in compose(client, "/")["blocks"]]
    assert "class_grid" in slugs and "dance_form_explorer" in slugs


def test_a_switched_off_block_or_placement_is_left_out(client, db):
    """A block switched off in the vocabulary goes from every page; a placement switched off goes from its page."""
    slugs = lambda: [b["block_slug"] for b in compose(client, "/")["blocks"]]  # noqa: E731
    assert "story" in slugs() and "cta_banner" in slugs()
    db.query(m.CmsBlock).filter_by(slug="story").update({"is_active": False})
    db.commit()
    assert "story" not in slugs() and "cta_banner" in slugs()
    home = db.query(m.CmsPageTemplate).filter_by(code="home").one()
    banner = db.query(m.CmsBlock).filter_by(slug="cta_banner").one()
    db.query(m.CmsPlacement).filter_by(template_id=home.id, block_id=banner.id).update({"is_active": False})
    db.commit()
    assert "cta_banner" not in slugs()


def test_a_listing_stays_even_when_it_has_no_results(client):
    listing = block(compose(client, "/dance-classes"), "listing")
    assert listing["slots"]["results"] == []
    assert listing["listing"]["total"] == 0 and listing["listing"]["slot"] == "results"


# ---------------------------------------------------------------------------------------------------------------
# Not found
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/nowhere", "/classes/no-such-class", "/gurus/999", "/gurus/abc",
                                  "/mudras/no-such-group", "/classes/", "/classes/a/b"])
def test_an_unknown_address_is_not_found(client, path):
    r = client.get("/api/compose", params={"path": path})
    assert r.status_code == 404
    assert r.json() == {"detail": "Page not found"}


def test_a_draft_class_and_an_unpublished_guru_are_not_found(client, db):
    a_class(db, "draft-class", status="draft")
    hidden = guru(db, "Hidden Guru", live=False)
    assert client.get("/api/compose", params={"path": "/classes/draft-class"}).status_code == 404
    assert client.get("/api/compose", params={"path": f"/gurus/{hidden.id}"}).status_code == 404


def test_a_class_not_yet_published_or_already_withdrawn_is_not_found(client, db):
    soon = a_class(db, "soon")
    soon.published_from = NOW + timedelta(days=1)
    gone = a_class(db, "gone")
    gone.published_to = NOW - timedelta(days=1)
    db.merge(soon)
    db.merge(gone)
    db.commit()
    for slug in ("soon", "gone"):
        assert client.get("/api/compose", params={"path": f"/classes/{slug}"}).status_code == 404


def test_an_inactive_template_is_not_found(client, db):
    db.query(m.CmsPageTemplate).filter_by(code="about").update({"is_active": False})
    db.commit()
    assert client.get("/api/compose", params={"path": "/about"}).status_code == 404
    assert client.get("/api/compose", params={"path": "/contact"}).status_code == 200


def test_the_path_is_required(client):
    assert client.get("/api/compose").status_code == 422


# ---------------------------------------------------------------------------------------------------------------
# Subject pages
# ---------------------------------------------------------------------------------------------------------------

def test_a_class_page(client, db):
    form = category(db, "bharatanatyam", "Bharatanatyam")
    teacher = guru(db, "Leela Samson", form)
    cls = a_class(db, "adavus", form=form, teacher=teacher)
    picture(db, cls, "banner")
    other = a_class(db, "margam", form=form, teacher=teacher, views=50)
    review(db, cls, 5, "She explains every step.")

    body = compose(client, "/classes/adavus")
    page = body["page"]
    assert page["template"] == "class"
    assert page["subject"] == {"type": "class", "id": cls.id, "title": "Adavus"}
    assert page["canonical_path"] == "/classes/adavus"
    assert page["title"] == "Adavus"

    hero = block(body, "hero")
    assert hero["slots"]["headline"] == "Adavus"
    assert hero["slots"]["subheadline"] == "Learn adavus"
    assert hero["slots"]["media"]["url"] == "https://media.test/uploads/2026/12/adavus-banner.webp"

    profile = block(body, "guru_profile")
    assert profile["slots"]["name"] == "Leela Samson"
    assert profile["slots"]["classes_link"]["url"] == f"/gurus/{teacher.id}-leela-samson"

    enrol = block(body, "enrol_panel")
    assert enrol["slots"]["cta"]["url"] == f"/cart?add={cls.id}"
    assert enrol["slots"]["cta"]["style"] == "primary" and enrol["slots"]["cta"]["label"] != "Join free"
    assert enrol["slots"]["offer"]["price"]["inr"] == 2499

    more = blocks(body, "class_grid")[-1]["slots"]["items"]
    assert [c["id"] for c in more] == [other.id]                     # the page's own class is left out
    assert more[0]["url"] == "/classes/margam"
    assert more[0]["guru"] == "Leela Samson"

    words = block(body, "testimonial")["slots"]["items"]
    assert words[0]["text"] == "She explains every step." and words[0]["author"] == "Asha R."


def test_a_free_class_is_joined_not_bought(client, db):
    cls = a_class(db, "open-class", price=0)
    cta = block(compose(client, "/classes/open-class"), "enrol_panel")["slots"]["cta"]
    assert cta["label"] == "Join free" and cta["url"] == f"/cart?add={cls.id}"


def test_a_slug_typed_in_capitals_finds_its_page_with_the_lower_case_canonical_address(client, db):
    """Slugs are stored in lower case. Matching must not depend on the database's collation (SQLite here is
    case-sensitive, MySQL usually isn't): the page is found, and canonical_path tells the website to redirect."""
    cls = a_class(db, "adavus")
    body = compose(client, "/classes/ADAVUS")
    assert body["page"]["subject"]["id"] == cls.id
    assert body["page"]["canonical_path"] == "/classes/adavus"
    g = guru(db, "Birju Maharaj")
    assert compose(client, f"/gurus/{g.id}-Birju-Maharaj")["page"]["canonical_path"] == f"/gurus/{g.id}-birju-maharaj"
    assert client.get("/api/compose", params={"path": "/classes/NOPE"}).status_code == 404


def test_a_guru_page_by_id_and_name_with_its_canonical_address(client, db):
    form = category(db, "kathak", "Kathak")
    g = guru(db, "Birju Maharaj", form)
    a_class(db, "kathak-basics", form=form, teacher=g)
    body = compose(client, f"/gurus/{g.id}")
    assert body["page"]["canonical_path"] == f"/gurus/{g.id}-birju-maharaj"
    assert body["page"]["subject"] == {"type": "guru", "id": g.id, "title": "Birju Maharaj"}
    assert block(body, "hero")["slots"]["headline"] == "Birju Maharaj"
    assert compose(client, f"/gurus/{g.id}-anything")["page"]["subject"]["id"] == g.id
    classes = blocks(body, "class_grid")[0]["slots"]["items"]
    assert [c["title"] for c in classes] == ["Kathak Basics"]


def test_a_dance_form_page_lists_its_classes_gurus_and_the_other_forms(client, db):
    kathak = category(db, "kathak", "Kathak")
    odissi = category(db, "odissi", "Odissi")
    g = guru(db, "Kelucharan", odissi)
    a_class(db, "odissi-one", form=odissi, teacher=g)
    a_class(db, "kathak-one", form=kathak)
    body = compose(client, "/art-forms/odissi")
    assert body["page"]["template"] == "dance_form"
    grids = blocks(body, "class_grid")
    assert [c["title"] for c in grids[0]["slots"]["items"]] == ["Odissi One"]
    assert [c["title"] for c in grids[1]["slots"]["items"]] == ["Kelucharan"]
    others = block(body, "dance_form_explorer")["slots"]["items"]
    assert [c["title"] for c in others] == ["Kathak"]


def test_mudra_pages_once_published(client, db):
    mudras_from_seed(db, publish=False)
    assert client.get("/api/compose", params={"path": "/mudra/pataka"}).status_code == 404
    db.query(m.Item).filter_by(kind="mudra").update({"status": "published"})
    db.commit()
    body = compose(client, "/mudra/pataka")
    hero = block(body, "hero")
    assert hero["slots"]["subheadline"] == "Flag"
    assert hero["slots"]["cta_primary"]["url"] == "/mudras/asamyuta-hasta"
    siblings = block(body, "class_grid")["slots"]["items"]
    assert "pataka" not in [c["id"] for c in siblings] and len(siblings) == 12

    groups = block(compose(client, "/mudras"), "class_grid")["slots"]["items"]
    assert [g["url"] for g in groups] == ["/mudras/asamyuta-hasta", "/mudras/samyuta-hasta"]
    assert all(g["count"] > 0 for g in groups)
    assert compose(client, "/mudras/samyuta-hasta")["page"]["template"] == "mudra_group"


# ---------------------------------------------------------------------------------------------------------------
# Listings: facets, pages, search
# ---------------------------------------------------------------------------------------------------------------

def test_a_listing_filters_by_its_facets_and_offers_only_choices_with_results(client, db):
    kathak = category(db, "kathak", "Kathak")
    odissi = category(db, "odissi", "Odissi")
    category(db, "mohiniattam", "Mohiniattam")                          # no classes: not offered
    a_class(db, "kathak-one", form=kathak)
    a_class(db, "kathak-free", form=kathak, price=0)
    a_class(db, "odissi-one", form=odissi)

    listing = block(compose(client, "/dance-classes"), "listing")
    assert listing["listing"]["total"] == 3
    facets = {f["name"]: f for f in listing["listing"]["facets"]}
    assert [o["value"] for o in facets["category"]["options"]] == ["kathak", "odissi"]
    assert facets["category"]["selected"] is None

    listing = block(compose(client, "/dance-classes", category="kathak"), "listing")
    assert {c["title"] for c in listing["slots"]["results"]} == {"Kathak One", "Kathak Free"}
    assert listing["listing"]["total"] == 2
    assert {f["name"]: f for f in listing["listing"]["facets"]}["category"]["selected"] == "kathak"

    listing = block(compose(client, "/dance-classes", category="kathak", cost="free"), "listing")
    assert [c["title"] for c in listing["slots"]["results"]] == ["Kathak Free"]
    assert listing["slots"]["results"][0]["price"]["is_free"] is True


def test_an_unknown_facet_value_gives_no_results_and_an_unknown_parameter_is_ignored(client, db):
    a_class(db, "kathak-one", form=category(db, "kathak", "Kathak"))
    assert block(compose(client, "/dance-classes", category="nope"), "listing")["listing"]["total"] == 0
    assert block(compose(client, "/dance-classes", utm_source="mail"), "listing")["listing"]["total"] == 1


def test_a_listing_pages_its_results(client, db):
    for n in range(30):
        a_class(db, f"class-{n:02}", views=n)
    first = block(compose(client, "/dance-classes"), "listing")
    second = block(compose(client, "/dance-classes", page=2), "listing")
    assert first["listing"]["page_size"] == 24 and first["listing"]["total"] == 30
    assert len(first["slots"]["results"]) == 24 and len(second["slots"]["results"]) == 6
    assert second["listing"]["page"] == 2
    assert first["slots"]["results"][0]["title"] == "Class 29"          # most popular first
    assert not {c["id"] for c in first["slots"]["results"]} & {c["id"] for c in second["slots"]["results"]}
    assert client.get("/api/compose", params={"path": "/dance-classes", "page": 0}).status_code == 422


def test_search_finds_classes_and_gurus_and_puts_title_starts_first(client, db):
    a_class(db, "the-art-of-abhinaya")
    a_class(db, "abhinaya-for-beginners")
    guru(db, "Abhinaya Devi")
    a_class(db, "draft-abhinaya", status="draft")
    a_class(db, "nritta")
    listing = block(compose(client, "/search", q="abhinaya"), "listing")
    titles = [c["title"] for c in listing["slots"]["results"]]
    assert set(titles) == {"The Art Of Abhinaya", "Abhinaya For Beginners", "Abhinaya Devi"}
    assert titles.index("The Art Of Abhinaya") == 2
    assert listing["listing"]["search"] == "abhinaya" and listing["listing"]["total"] == 3
    assert block(compose(client, "/search", q="100%"), "listing")["listing"]["total"] == 0
    assert block(compose(client, "/search"), "listing")["slots"]["results"] == []


# ---------------------------------------------------------------------------------------------------------------
# What may be shown
# ---------------------------------------------------------------------------------------------------------------

def test_picked_content_that_is_not_live_is_dropped(client, db):
    live = a_class(db, "live-one")
    draft = a_class(db, "draft-one", status="draft")
    placement = db.query(m.CmsPlacement).filter_by(id=5).one()      # home: popular dance classes
    slot = db.query(m.CmsBlockSlot).filter_by(block_id=placement.block_id, slug="items").one()
    fill = db.query(m.CmsSlotFill).filter_by(placement_id=placement.id, slot_id=slot.id).one()
    fill.source, fill.config = "picked", None
    db.flush()
    db.add_all([m.CmsSlotPick(fill_id=fill.id, position=1, item_id=draft.id),
                m.CmsSlotPick(fill_id=fill.id, position=2, item_id=live.id)])
    db.commit()
    grid = [b for b in compose(client, "/")["blocks"] if b["placement_id"] == 5][0]
    assert [c["id"] for c in grid["slots"]["items"]] == [live.id]


def test_reviews_show_only_when_approved_with_words(client, db):
    cls = a_class(db, "adavus")
    review(db, cls, 5, "Approved words.")
    review(db, cls, 4, "Waiting.", status="pending")
    review(db, cls, 5, "   ")
    words = block(compose(client, "/classes/adavus"), "testimonial")["slots"]["items"]
    assert [w["text"] for w in words] == ["Approved words."]


def test_a_placement_shows_only_inside_its_time_window(client, db):
    db.query(m.CmsPlacement).filter_by(id=2).update({"starts_at": NOW + timedelta(hours=1)})
    db.commit()
    assert "story" not in [b["block_slug"] for b in compose(client, "/")["blocks"]]
    db.query(m.CmsPlacement).filter_by(id=2).update({"starts_at": NOW - timedelta(hours=1),
                                                     "ends_at": NOW + timedelta(hours=1)})
    db.commit()
    assert "story" in [b["block_slug"] for b in compose(client, "/")["blocks"]]
    db.query(m.CmsPlacement).filter_by(id=2).update({"ends_at": NOW})
    db.commit()
    assert "story" not in [b["block_slug"] for b in compose(client, "/")["blocks"]]


def test_an_upcoming_workshop_is_featured_and_a_past_one_is_not(client, db):
    a_class(db, "past-workshop", fmt="workshop", starts_at=NOW - timedelta(days=2))
    assert "event_feature" not in [b["block_slug"] for b in compose(client, "/")["blocks"]] or \
        block(compose(client, "/"), "event_feature")["slots"].get("event") in (None, [])
    soon = a_class(db, "soon-workshop", fmt="workshop", starts_at=datetime(2027, 1, 5, 18, 30))
    event = block(compose(client, "/"), "event_feature")["slots"]["event"]
    event = event[0] if isinstance(event, list) else event
    assert event["id"] == soon.id and event["starts_at"].startswith("2027-01-05T18:30")


# ---------------------------------------------------------------------------------------------------------------
# Visitors and caching
# ---------------------------------------------------------------------------------------------------------------

def test_a_page_without_a_visit_is_cached_publicly(client):
    r = client.get("/api/compose", params={"path": "/"})
    assert r.headers["cache-control"] == "public, max-age=60"


def test_a_visit_gets_the_neutral_page_and_is_not_cached(client):
    r = client.get("/api/compose", params={"path": "/", "visit_id": "v-123"})
    assert r.headers["cache-control"] == "private, no-store"
    assert r.json()["intent"] == {"personalization_depth": "none", "overall_confidence": 0.0,
                                  "is_coherent": True, "top_dimensions": []}
    assert r.json()["blocks"] == client.get("/api/compose", params={"path": "/"}).json()["blocks"]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
