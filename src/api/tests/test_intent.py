"""Personalisation with the mock intent provider (site_api.intent.MockIntent): the six visitor states on the
seeded home page (template 1), with personalised placements and variants made in each test.

Home page placements: 1 hero (orientation), 2 story (context), 3-5 exploration, 6 recommendation (guidance),
7 testimonial (proof), 8 cta_banner (decision), 9-11 continuation. On an empty site only 1, 2, 8 and the
blocks that need no content are shown.
"""

from __future__ import annotations

import pytest
from conftest import block, compose
from demo_site import personalised_placement

from app import models as m
from site_api import main
from site_api.config import get_settings
from site_api.intent import STATES, MockIntent, NoIntent, depth_for

ZONE_ORDER = ["orientation", "context", "exploration", "guidance", "proof", "decision", "continuation"]


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("SITE_API_INTENT", "mock")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def as_state(client, state: str, path: str = "/") -> dict:
    return compose(client, path, visit_id=state)


def personalise(db, replaces: int, texts: dict[str, str], **conditions) -> m.CmsPlacement:
    return personalised_placement(db, replaces, {k: {"text": v} for k, v in texts.items()}, **conditions)


def headline(body: dict, slug: str) -> str:
    return block(body, slug)["slots"]["headline"]


# ---------------------------------------------------------------------------------------------------------------
# The provider
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("confidence,depth", [(0.0, "none"), (0.19, "none"), (0.20, "hints"), (0.39, "hints"),
                                              (0.40, "partial"), (0.64, "partial"), (0.65, "full"), (1.0, "full")])
def test_depth_follows_the_pdf_bands(confidence, depth):
    assert depth_for(confidence) == depth


def test_the_six_states_cover_every_depth_and_mixed_signals():
    depths = {s.visit.intent.personalization_depth for s in STATES.values()}
    assert len(STATES) == 6 and depths == {"none", "hints", "partial", "full"}
    mixed = STATES["mixed_signals"].visit
    assert mixed.intent.personalization_depth == "full" and mixed.depth == "none" and mixed.confidence == 0.0


def test_mock_gives_a_new_visitor_for_an_unknown_visit_and_no_intent_knows_nobody():
    assert MockIntent().visit_for("someone-else") == STATES["new_visitor"].visit
    assert MockIntent().visit_for(None) == STATES["new_visitor"].visit
    assert NoIntent().visit_for("ready_to_enrol").depth == "none"


def test_without_the_mock_a_state_name_changes_nothing(client, db):
    personalise(db, 8, {"headline": "Enrol today"})
    body = as_state(client, "ready_to_enrol")
    assert body["intent"]["personalization_depth"] == "none"
    assert body == compose(client, "/")
    assert client.get("/api/visitor-states").status_code == 404


def test_the_visitor_states_endpoint_lists_the_six(client, mock):
    r = client.get("/api/visitor-states")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    states = r.json()["states"]
    assert [s["code"] for s in states] == list(STATES)
    assert states[3] | {"description": ""} == {"code": "ready_to_enrol", "label": "Ready to enrol",
                                               "description": "", "depth": "full", "confidence": 0.75,
                                               "coherent": True}


def test_the_response_reports_the_states_intent(client, mock):
    intent = as_state(client, "ready_to_enrol")["intent"]
    assert intent["personalization_depth"] == "full" and intent["overall_confidence"] == 0.75
    assert {"dimension": "experience", "value": "find-classes", "probability": 0.8} in intent["top_dimensions"]


# ---------------------------------------------------------------------------------------------------------------
# Baseline for no intent and mixed signals
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["new_visitor", "mixed_signals"])
def test_no_intent_and_mixed_signals_get_the_baseline_page(client, db, mock, state):
    baseline = compose(client, "/")
    personalise(db, 8, {"headline": "Enrol today"})          # matches anyone with intent
    body = as_state(client, state)
    assert body["blocks"] == baseline["blocks"]
    assert block(body, "hero")["slots"]["cta_primary"]["style"] == "primary"   # the team's own style


# ---------------------------------------------------------------------------------------------------------------
# Replacements
# ---------------------------------------------------------------------------------------------------------------

def test_a_replacement_takes_its_baselines_place_and_keeps_the_zone(client, db, mock):
    p = personalise(db, 8, {"headline": "Book your free trial"})
    body = as_state(client, "beginner")
    banner = block(body, "cta_banner")
    assert banner["placement_id"] == p.id and banner["slots"]["headline"] == "Book your free trial"
    assert banner["zone"] == "decision"
    assert [b["block_slug"] for b in body["blocks"]] == [b["block_slug"] for b in compose(client, "/")["blocks"]]


def test_a_replacement_must_match_experience_learning_state_and_confidence(client, db, mock):
    personalise(db, 8, {"headline": "For explorers"}, experience="explore-dance")
    personalise(db, 2, {"headline": "For state 3"}, states=[3])
    personalise(db, 1, {"headline": "Very sure only"}, low=0.80)
    curious = as_state(client, "curious_explorer")       # hints: guidance and continuation only
    assert headline(curious, "cta_banner") != "For explorers"
    beginner = as_state(client, "beginner")              # start-learning, state 3, 0.50
    assert headline(beginner, "cta_banner") != "For explorers"
    assert block(beginner, "story")["slots"]["headline"] == "For state 3"
    assert headline(beginner, "hero") != "Very sure only"
    assert headline(as_state(client, "returning_student"), "hero") == "Very sure only"


def test_the_highest_priority_replacement_wins(client, db, mock):
    personalise(db, 8, {"headline": "Low"}, priority=50)
    personalise(db, 8, {"headline": "High"}, priority=200)
    assert headline(as_state(client, "beginner"), "cta_banner") == "High"


def test_hints_change_one_block_and_only_in_guidance_or_continuation(client, db, mock):
    personalise(db, 1, {"headline": "Hero for you"})
    personalise(db, 8, {"headline": "Banner for you"})
    personalise(db, 9, {"headline": "Event for you"})       # event_feature, continuation
    body = as_state(client, "curious_explorer")
    assert headline(body, "hero") != "Hero for you" and headline(body, "cta_banner") != "Banner for you"
    assert headline(body, "event_feature") == "Event for you"


def test_partial_changes_at_most_two_blocks(client, db, mock):
    for pid, text in [(1, "One"), (2, "Two"), (8, "Three")]:
        personalise(db, pid, {"headline": text})
    texts = {b["slots"].get("headline") for b in as_state(client, "beginner")["blocks"]}
    assert len(texts & {"One", "Two", "Three"}) == 2
    assert {"One", "Two"} <= texts                          # page order breaks the tie


def test_full_keeps_at_least_a_third_of_the_page(client, db, mock):
    for pid in range(1, 12):
        personalise(db, pid, {"headline": f"P{pid}"} if pid in (1, 2, 8) else {})
    body = as_state(client, "returning_student")
    replaced = sum(b["placement_id"] > 11 for b in body["blocks"])
    assert replaced <= int(11 * 0.65)                       # 7 of the 11 placements at most
    assert headline(body, "hero") == "P1"


def test_a_replacement_for_a_placement_that_is_off_is_not_shown(client, db, mock):
    personalise(db, 8, {"headline": "Orphan"})
    db.get(m.CmsPlacement, 8).is_active = False
    db.commit()
    assert all(b["block_slug"] != "cta_banner" for b in as_state(client, "beginner")["blocks"])


def test_a_block_that_does_not_suit_the_visitor_is_left_out_of_a_skippable_zone(client, db, mock):
    story = db.query(m.CmsBlock).filter_by(slug="story").one()
    story.suited_learning_states = [1, 2]
    db.commit()
    assert any(b["block_slug"] == "story" for b in as_state(client, "curious_explorer")["blocks"])
    assert all(b["block_slug"] != "story" for b in as_state(client, "beginner")["blocks"])
    assert any(b["block_slug"] == "story" for b in compose(client, "/")["blocks"])   # no intent: all


# ---------------------------------------------------------------------------------------------------------------
# Promotion of the decision zone
# ---------------------------------------------------------------------------------------------------------------

def test_full_intent_moves_the_decision_zone_up_after_orientation(client, mock):
    zones = [b["zone"] for b in as_state(client, "ready_to_enrol")["blocks"]]
    assert zones[0] == "orientation" and zones[1] == "decision"
    assert zones.count("decision") == 1


@pytest.mark.parametrize("state", ["new_visitor", "curious_explorer", "beginner", "mixed_signals"])
def test_below_full_the_zones_keep_their_order(client, mock, state):
    zones = [b["zone"] for b in as_state(client, state)["blocks"]]
    assert zones == sorted(zones, key=ZONE_ORDER.index)


# ---------------------------------------------------------------------------------------------------------------
# Variants
# ---------------------------------------------------------------------------------------------------------------

def test_a_personalised_variant_wins_for_a_visitor_it_suits(client, db, mock):
    hero = db.query(m.CmsBlock).filter_by(slug="hero").one()
    db.add(m.CmsBlockVariant(block_id=hero.id, slug="hero_returning", label="Welcome back", priority=150,
                             suited_learning_states=[4, 5], config={"welcome_back": True}))
    db.add(m.CmsBlockVariant(block_id=hero.id, slug="hero_plain", label="No conditions", priority=900))
    db.commit()
    assert block(as_state(client, "returning_student"), "hero")["variant"] == "hero_returning"
    assert block(as_state(client, "returning_student"), "hero")["variant_config"] == {"welcome_back": True}
    assert block(as_state(client, "beginner"), "hero")["variant"] is None
    assert block(compose(client, "/"), "hero")["variant"] is None


# ---------------------------------------------------------------------------------------------------------------
# Button styles
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state,hero,banner", [
    ("new_visitor", "primary", "primary"),           # the team's own styles
    ("curious_explorer", "inline", "inline"),        # 0.35: ghost or inline, the bolder
    ("beginner", "primary", "primary"),              # 0.50
    ("ready_to_enrol", "primary", "sticky"),         # 0.75: sticky only in the decision zone
    ("returning_student", "primary", "floating"),    # 0.90
    ("mixed_signals", "primary", "primary"),
])
def test_main_buttons_follow_confidence(client, mock, state, hero, banner):
    body = as_state(client, state)
    assert block(body, "hero")["slots"]["cta_primary"]["style"] == hero
    assert block(body, "cta_banner")["slots"]["cta"]["style"] == banner
    assert block(body, "hero")["slots"]["cta_secondary"]["style"] == "ghost"    # other buttons keep theirs


def test_only_one_sticky_button_on_a_page(client, db, mock):
    second = m.CmsPlacement(template_id=1, zone_id=6, block_id=db.get(m.CmsPlacement, 8).block_id, sort_order=99)
    db.add(second)
    db.flush()
    for f in db.query(m.CmsSlotFill).filter_by(placement_id=8):
        db.add(m.CmsSlotFill(placement_id=second.id, slot_id=f.slot_id, source=f.source, config=f.config))
    db.commit()
    styles = [b["slots"]["cta"]["style"] for b in as_state(client, "ready_to_enrol")["blocks"]
              if b["block_slug"] == "cta_banner"]
    assert styles == ["sticky", "primary"]


def test_a_class_page_promotes_the_enrol_panel(client, db, mock):
    from conftest import a_class
    a_class(db, "adavus")
    body = as_state(client, "ready_to_enrol", "/classes/adavus")
    assert [b["zone"] for b in body["blocks"]][:2] == ["orientation", "decision"]
    assert block(body, "enrol_panel")["slots"]["cta"]["style"] == "sticky"


def test_compose_with_a_visit_is_never_cached(client, mock):
    r = client.get("/api/compose", params={"path": "/", "visit_id": "beginner"})
    assert r.headers["cache-control"] == "private, no-store"


def test_main_reads_the_setting(mock):
    assert isinstance(main.get_intent_provider(), MockIntent)


# ---------------------------------------------------------------------------------------------------------------
# The demo site: each state shows a difference
# ---------------------------------------------------------------------------------------------------------------

def test_the_demo_home_page_for_each_state(client, db, mock):
    from demo_site import build
    build(db)
    seen = {code: as_state(client, code) for code in STATES}
    base = compose(client, "/")
    assert seen["new_visitor"]["blocks"] == base["blocks"] == seen["mixed_signals"]["blocks"]
    assert headline(seen["curious_explorer"], "event_feature") == "A Kathak weekend for the curious"
    assert headline(seen["curious_explorer"], "hero") == headline(base, "hero")
    beginner = seen["beginner"]
    assert block(beginner, "story")["slots"]["headline"] == "New to classical dance? Start here"
    assert headline(beginner, "cta_banner") == "Try a class free before you decide"
    assert block(beginner, "cta_banner")["slots"]["cta"] == {"kind": "cta", "label": "Start free", "url": "/free",
                                                             "style": "primary"}
    ready = seen["ready_to_enrol"]
    assert [b["block_slug"] for b in ready["blocks"]][:2] == ["hero", "cta_banner"]
    assert headline(ready, "hero") == "Your Bharatanatyam classes are ready"
    assert block(ready, "cta_banner")["slots"]["cta"]["style"] == "sticky"
    back = seen["returning_student"]
    assert headline(back, "hero") == "Welcome back"
    assert block(back, "cta_banner")["slots"]["cta"]["style"] == "floating"
