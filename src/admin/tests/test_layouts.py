"""Site > Page layouts and Site > Mudras (step 5 of the page composer), on the real 058 seed.

- Every seeded layout and every block on it opens, and the seed has nothing to fix.
- Slots are filled from each source, and every change is checked by the same fill rules the site API uses: a change
  that would break the page is refused, with the reason, and nothing is saved.
- Blocks are added, ordered, scheduled and switched off; a zone that must have a block keeps one.
- The preview shows what GET /api/compose answers, and says so when the API can't be reached.
- The 52 mudra drafts are checked and published, singly or all that are ready; one without a meaning can't go live.
- Looking needs programme.view; changing needs composer.manage (layouts) or programme.update and .publish (mudras).
"""

import html
import re
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))

from seed_orm import load_seed, mudras_from_seed  # noqa: E402

from app import layouts, mailer, site_preview  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Account, AdminAction, CmsBlock, CmsBlockSlot, CmsPageTemplate, CmsPlacement, CmsSlotFill,  # noqa: E402
                        CmsSlotPick, CmsZone, Collection, Contributor, Item, Mudra)
from tests.conftest import make_account  # noqa: E402


@pytest.fixture
def seeded(db):
    load_seed(db)
    return db


def csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signed_in(email: str) -> TestClient:
    client = TestClient(app)
    client.post("/login", data={"email": email, "csrf_token": csrf(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf(client.get("/login/code").text)})
    return client


@pytest.fixture
def client(seeded):
    make_account(seeded, "editor@natyasutra.com", "admin")
    c = signed_in("editor@natyasutra.com")
    c.token = csrf(c.get("/site/layouts").text)
    return c


def post(client, to, **data):
    """POST with the CSRF token and follow the redirect; .text is the page with its entities decoded."""
    r = client.post(to, data={"csrf_token": client.token, **data}, follow_redirects=True)
    return SimpleNamespace(status_code=r.status_code, url=r.url, text=html.unescape(r.text))


def template(db, code) -> CmsPageTemplate:
    return db.execute(select(CmsPageTemplate).where(CmsPlacement.template_id == CmsPageTemplate.id,
                                                    CmsPageTemplate.code == code)).scalars().first()


def placement_with(db, t, block_slug) -> CmsPlacement:
    block = db.execute(select(CmsBlock).where(CmsBlock.slug == block_slug)).scalar_one()
    return db.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id, CmsPlacement.block_id == block.id)
                      .order_by(CmsPlacement.id)).scalars().first()


def slot_of(db, p, slot_type=None, content_type=None, slug=None) -> CmsBlockSlot:
    q = select(CmsBlockSlot).where(CmsBlockSlot.block_id == p.block_id)
    if slot_type:
        q = q.where(CmsBlockSlot.slot_type == slot_type)
    if content_type:
        q = q.where(CmsBlockSlot.content_type == content_type)
    if slug:
        q = q.where(CmsBlockSlot.slug == slug)
    return db.execute(q.order_by(CmsBlockSlot.id)).scalars().first()


def fill(db, p, s) -> CmsSlotFill | None:
    db.expire_all()
    return db.execute(select(CmsSlotFill).where(CmsSlotFill.placement_id == p.id, CmsSlotFill.slot_id == s.id)
                      ).scalar_one_or_none()


def url(t, p=None, s=None) -> str:
    out = f"/site/layouts/{t.id}"
    if p is not None:
        out += f"/placements/{p.id}"
    if s is not None:
        out += f"/slots/{s.id}"
    return out


def a_class(db, title="Adavus for beginners", status="published") -> Item:
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status=status,
                visibility="public")
    db.add(item)
    db.flush()
    db.add(Collection(item_id=item.id, kind="programme"))
    db.commit()
    return item


# ---------------------------------------------------------------------------------------------------------------
# Every seeded layout opens, and the seed is sound
# ---------------------------------------------------------------------------------------------------------------

def test_every_layout_and_every_block_on_it_opens(client, seeded):
    listing = client.get("/site/layouts").text
    templates = list(seeded.execute(select(CmsPageTemplate)).scalars())
    assert len(templates) >= 25
    for t in templates:
        assert f'href="/site/layouts/{t.id}"' in listing
        page = client.get(url(t))
        assert page.status_code == 200 and t.name in page.text
        assert "To fix" not in page.text, (t.code, layouts.problems(seeded, t))
        for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id)).scalars():
            assert client.get(url(t, p)).status_code == 200, (t.code, p.id)
    assert "to fix" not in listing
    assert 'href="/site/layouts"' in listing and 'href="/site/mudras"' in listing   # in the menu


def test_unknown_addresses_are_not_found(client, seeded):
    home, gurus = template(seeded, "home"), template(seeded, "gurus")
    p = placement_with(seeded, home, "hero")
    assert client.get("/site/layouts/9999").status_code == 404
    assert client.get(url(gurus, p)).status_code == 404            # a block of another page
    assert post(client, url(home, p) + "/slots/999999", source="text", text="x").status_code == 404


# ---------------------------------------------------------------------------------------------------------------
# Filling slots
# ---------------------------------------------------------------------------------------------------------------

def test_the_teams_own_words_are_saved_and_checked(client, seeded):
    home = template(seeded, "home")
    p = placement_with(seeded, home, "hero")
    headline = slot_of(seeded, p, "text")
    r = post(client, url(home, p, headline), source="text", text="Learn classical dance from the masters")
    assert "saved" in r.text and "Learn classical dance from the masters" in r.text
    assert fill(seeded, p, headline).config == {"text": "Learn classical dance from the masters"}
    action = seeded.execute(select(AdminAction).where(AdminAction.action == "layout.fill")).scalars().all()[-1]
    assert action.after_json["config"]["text"].startswith("Learn")

    if headline.max_length:
        r = post(client, url(home, p, headline), source="text", text="x" * (headline.max_length + 1))
        assert "Not saved" in r.text and "characters" in r.text
        assert fill(seeded, p, headline).config["text"].startswith("Learn")   # unchanged


def test_a_button_needs_a_safe_link(client, seeded):
    home = template(seeded, "home")
    p, button = next((p, s) for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == home.id))
                     .scalars() for s in [slot_of(seeded, p, "cta")] if s is not None)
    r = post(client, url(home, p, button), source="text", label="Start", url="javascript:alert(1)")
    assert "Not saved" in r.text and "the link must start with" in r.text
    r = post(client, url(home, p, button), source="text", label="Start learning", url="/dance-classes", style="primary")
    assert fill(seeded, p, button).config == {"label": "Start learning", "url": "/dance-classes", "style": "primary"}


def test_a_rule_is_checked_before_it_is_saved(client, seeded):
    home = template(seeded, "home")
    p, cards = next((p, s) for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == home.id))
                    .scalars() for s in [slot_of(seeded, p, "content_array", "card")] if s is not None)
    before = fill(seeded, p, cards)
    old = (before.source, before.config) if before else None
    # A fixed page has no subject to stand in for {subject}, and an album can't be filtered by level.
    r = post(client, url(home, p, cards), source="query", subject="album", level="beginner", limit="3")
    assert "Not saved" in r.text and "album cannot be filtered by level" in r.text
    r = post(client, url(home, p, cards), source="query", subject="class", category="{subject}", limit="3")
    assert "needs an entity page" in r.text
    after = fill(seeded, p, cards)
    assert ((after.source, after.config) if after else None) == old
    post(client, url(home, p, cards), source="query", subject="class", format="workshop", sort="starts_soon", limit="3")
    assert fill(seeded, p, cards).config == {"subject": "class", "format": "workshop", "sort": "starts_soon",
                                             "limit": 3}


def test_entity_fields_are_offered_only_where_they_fit(client, seeded):
    cls = template(seeded, "class")
    p = placement_with(seeded, cls, "hero")
    headline = slot_of(seeded, p, "text")
    assert "title" in layouts.entity_fields_for(headline, "class")
    assert "cover" not in layouts.entity_fields_for(headline, "class")          # media, not text
    assert "entity" not in layouts.sources_for(headline, None)                  # a fixed page has no subject
    r = post(client, url(cls, p, headline), source="entity", field="cover")
    assert "Not saved" in r.text
    post(client, url(cls, p, headline), source="entity", field="short_description")
    assert fill(seeded, p, headline).config == {"field": "short_description"}


def test_a_hand_picked_list(client, seeded):
    home = template(seeded, "home")
    p, cards = next((p, s) for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == home.id))
                    .scalars() for s in [slot_of(seeded, p, "content_array", "card")] if s is not None)
    one, two = a_class(seeded, "Adavus"), a_class(seeded, "Jathis", status="draft")
    article = Item(kind="article", slug="news", title="Adavus in the news", status="published")
    seeded.add(article)
    seeded.commit()

    found = client.get(url(home, p) + f"?find={cards.id}&q=adavus").text
    assert "Adavus" in found and "Adavus in the news" in found                 # a card slot shows both
    picks_url = url(home, p, cards) + "/picks"
    post(client, picks_url, kind="item", target_id=str(one.id))
    post(client, picks_url, kind="item", target_id=str(two.id))
    f = fill(seeded, p, cards)
    assert f.source == "picked" and f.config is None
    picks = list(seeded.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id == f.id)
                                .order_by(CmsSlotPick.position)).scalars())
    assert [k.item_id for k in picks] == [one.id, two.id]
    assert "already in the list" in post(client, picks_url, kind="item", target_id=str(one.id)).text
    assert "not found" in post(client, picks_url, kind="item", target_id="999999").text

    post(client, f"{picks_url}/{picks[1].id}/move", direction="up")
    seeded.expire_all()
    assert [k.item_id for k in seeded.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id == f.id)
                                              .order_by(CmsSlotPick.position)).scalars()] == [two.id, one.id]
    assert "Jathis (not live)" in client.get(url(home, p)).text

    post(client, f"{picks_url}/{picks[0].id}/remove")
    assert "the last one" in post(client, f"{picks_url}/{picks[1].id}/remove").text
    assert len(list(seeded.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id == f.id)).scalars())) == 1

    # Choosing a rule instead drops the picked rows.
    post(client, url(home, p, cards), source="query", subject="class", limit="3")
    assert fill(seeded, p, cards).source == "query"
    assert not list(seeded.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id == f.id)).scalars())


def test_only_what_suits_the_slot_can_be_picked(client, seeded):
    from app import fill_rules
    t, p, slot = next((t, p, s) for t in seeded.execute(select(CmsPageTemplate)).scalars()
                      for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id)).scalars()
                      for s in seeded.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id == p.block_id)).scalars()
                      if layouts.pick_kinds(s) == ["item"] and "class" in fill_rules.subjects_for(s.content_type))
    cls = a_class(seeded)
    person = Contributor(contributor_type="guru", display_name="Guru Shobha", status="active")
    seeded.add(person)
    seeded.commit()
    r = post(client, url(t, p, slot) + "/picks", kind="contributor", target_id=str(person.id))
    assert "can't be picked" in r.text
    assert "Guru Shobha" not in client.get(url(t, p) + f"?find={slot.id}&q=shobha").text
    post(client, url(t, p, slot) + "/picks", kind="item", target_id=str(cls.id))
    assert fill(seeded, p, slot).source == "picked"


def test_clearing_a_required_slot_without_a_default_is_refused(client, seeded):
    for t in seeded.execute(select(CmsPageTemplate)).scalars():
        for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id,
                                                           CmsPlacement.is_active.is_(True))).scalars():
            for s in seeded.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id == p.block_id,
                                                               CmsBlockSlot.is_required.is_(True))).scalars():
                if s.fallback_value is None and fill(seeded, p, s) is not None:
                    r = post(client, url(t, p, s) + "/clear")
                    assert "would break the page" in r.text and "must be filled" in r.text
                    assert fill(seeded, p, s) is not None
                    return
    pytest.skip("no required slot without a default in the seed")


# ---------------------------------------------------------------------------------------------------------------
# Blocks on a page
# ---------------------------------------------------------------------------------------------------------------

def test_adding_ordering_and_switching_off_blocks(client, seeded):
    about = template(seeded, "about")
    zone = seeded.execute(select(CmsZone).where(CmsZone.can_skip.is_(True)).order_by(CmsZone.sort_order)).scalars()
    zone = next(z for z in zone if any(z.code in (b.suited_zones or []) and b.is_active
                                       for b in seeded.execute(select(CmsBlock)).scalars()))
    block = next(b for b in seeded.execute(select(CmsBlock).order_by(CmsBlock.id)).scalars()
                 if zone.code in (b.suited_zones or []) and b.is_active)
    wrong = next(b for b in seeded.execute(select(CmsBlock)).scalars() if zone.code not in (b.suited_zones or []))

    r = post(client, url(about) + "/placements", zone_id=str(zone.id), block_id=str(wrong.id))
    assert "can't go in" in r.text
    r = post(client, url(about) + "/placements", zone_id=str(zone.id), block_id=str(block.id), heading="New here")
    added = seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == about.id)
                           .order_by(CmsPlacement.id.desc())).scalars().first()
    assert added.block_id == block.id and added.heading == "New here"
    assert r.url.path == url(about, added) and "Now fill its slots" in r.text

    in_zone = lambda: [p.id for p in seeded.execute(select(CmsPlacement).where(  # noqa: E731
        CmsPlacement.template_id == about.id, CmsPlacement.zone_id == zone.id)
        .order_by(CmsPlacement.sort_order, CmsPlacement.id)).scalars()]
    seeded.expire_all()
    if len(in_zone()) > 1:
        post(client, url(about, added) + "/move", direction="up")
        seeded.expire_all()
        assert in_zone().index(added.id) == len(in_zone()) - 2

    r = post(client, url(about, added), heading="", starts_at="2027-01-10T09:00", ends_at="2027-01-01T09:00",
             is_active="1")
    assert "must be after" in r.text
    post(client, url(about, added), heading="Gita Govinda", starts_at="2027-01-01T09:00", ends_at="2027-01-10T09:00",
         is_active="1")
    seeded.expire_all()
    p = seeded.get(CmsPlacement, added.id)
    assert p.heading == "Gita Govinda" and p.starts_at.day == 1 and p.ends_at.day == 10
    assert "From " in client.get(url(about)).text                            # scheduled
    post(client, url(about, added), heading="Gita Govinda")                  # unticked: switched off
    seeded.expire_all()
    assert seeded.get(CmsPlacement, added.id).is_active is False

    # every change is in the admin's audit log, with who made it
    from app.models import AdminAction
    logged = seeded.execute(select(AdminAction).where(AdminAction.target_type == "cms_placement",
                                                      AdminAction.target_id == str(added.id))
                            .order_by(AdminAction.id)).scalars().all()
    actions = [a.action for a in logged]
    assert actions[0] == "layout.placement.add" and actions.count("layout.placement") >= 2
    assert all(a.actor_id is not None for a in logged)


def test_a_zone_that_must_have_a_block_keeps_one(client, seeded):
    home = template(seeded, "home")
    must = [z for z in seeded.execute(select(CmsZone)).scalars() if not z.can_skip]
    assert must, "the seed has a zone that can't be left out"
    zone = must[0]
    only = [p for p in seeded.execute(select(CmsPlacement).where(
        CmsPlacement.template_id == home.id, CmsPlacement.zone_id == zone.id, CmsPlacement.is_active.is_(True),
        CmsPlacement.replaces_placement_id.is_(None))).scalars()]
    if len(only) != 1:
        pytest.skip("home has more than one block in that zone")
    r = post(client, url(home, only[0]), heading=only[0].heading or "")
    assert "would break the page" in r.text and "cannot be left out" in r.text
    seeded.expire_all()
    assert seeded.get(CmsPlacement, only[0].id).is_active is True


def test_a_page_is_switched_off_and_on(client, seeded):
    about = template(seeded, "about")
    assert "Switched off" in post(client, url(about) + "/switch").text
    seeded.expire_all()
    assert seeded.get(CmsPageTemplate, about.id).is_active is False
    post(client, url(about) + "/switch")
    seeded.expire_all()
    assert seeded.get(CmsPageTemplate, about.id).is_active is True


def test_looking_is_allowed_but_changing_needs_the_permission(seeded):
    make_account(seeded, "viewer@natyasutra.com", "admin", policy=None)
    viewer = signed_in("viewer@natyasutra.com")
    home = template(seeded, "home")
    p = placement_with(seeded, home, "hero")
    page = viewer.get(url(home, p))
    assert page.status_code == 200 and "Use this" not in page.text
    token = csrf(page.text)
    assert viewer.post(url(home) + "/switch", data={"csrf_token": token}).status_code == 403
    assert viewer.post(url(home, p, slot_of(seeded, p, "text")),
                       data={"csrf_token": token, "source": "text", "text": "x"}).status_code == 403


# ---------------------------------------------------------------------------------------------------------------
# Preview through the site API
# ---------------------------------------------------------------------------------------------------------------

def test_the_preview_shows_what_the_site_api_builds(client, seeded, monkeypatch):
    home = template(seeded, "home")
    p = placement_with(seeded, home, "hero")
    asked = []

    def fake(path, params):
        asked.append((path, params))
        return site_preview.Answer(True, 200, {
            "page": {"template": "home", "path": "/", "canonical_path": "/", "title": "Home"},
            "intent": {}, "blocks": [{
                "placement_id": p.id, "block_slug": "hero", "zone": "orientation", "layout": "hero",
                "heading": None, "slots": {
                    "headline": "Learn dance", "cta": {"kind": "cta", "label": "Start", "url": "/x", "style": "primary"},
                    "cards": [{"kind": "card", "title": f"Class {n}"} for n in range(6)]}}]})

    monkeypatch.setattr(site_preview, "_get", fake)
    page = client.get(url(home) + "/preview").text
    assert asked == [("/api/compose", {"path": "/"})]
    assert "Learn dance" in page and "Button “Start” → /x" in page and "6: Class 0; Class 1" in page
    assert f'href="{url(home, p)}"' in page and "Open the live page" in page
    assert "Drafts can't be previewed yet" in page and "Open the preview" not in page   # no PREVIEW_SECRET


def test_a_subject_layout_is_previewed_on_a_live_page_from_the_sitemap(client, seeded, monkeypatch):
    cls = template(seeded, "class")

    def fake(path, params):
        if path == "/api/sitemap":
            return site_preview.Answer(True, 200, {"pages": [{"path": "/", "subject": None},
                                                             {"path": "/classes/adavus", "subject": "class"}]})
        return site_preview.Answer(False, 404, error="The site has no page at this address now")

    monkeypatch.setattr(site_preview, "_get", fake)
    page = client.get(url(cls) + "/preview").text
    assert 'value="/classes/adavus"' in page and "no page at this address" in page


def test_the_preview_says_when_the_site_api_is_off_or_away(client, seeded, monkeypatch):
    home = template(seeded, "home")
    settings = get_settings()
    monkeypatch.setattr(settings, "site_api_url", "")
    assert "SITE_API_URL is not set" in client.get(url(home) + "/preview").text
    monkeypatch.setattr(settings, "site_api_url", "http://127.0.0.1:9")      # nothing listens there
    assert "could not be reached" in client.get(url(home) + "/preview").text


SECRET = "p" * 40


@pytest.fixture
def previews_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "preview_secret", SECRET)
    monkeypatch.setattr(get_settings(), "site_url", "https://www.example.test")


def answering(asked):
    def fake(path, params):
        asked.append((path, dict(params)))
        if path == "/api/sitemap":
            return site_preview.Answer(True, 200, {"pages": []})
        return site_preview.Answer(True, 200, {"page": {"template": "class", "path": params["path"],
                                                        "canonical_path": params["path"], "title": "A draft"},
                                               "intent": {}, "blocks": []})
    return fake


def test_with_previews_set_up_the_preview_shows_drafts_through_a_signed_link(client, seeded, monkeypatch,
                                                                             previews_on):
    from urllib.parse import parse_qs, urlparse

    from app import preview_token
    asked = []
    monkeypatch.setattr(site_preview, "_get", answering(asked))
    home = template(seeded, "home")
    page = client.get(url(home) + "/preview").text
    (path, params), = asked
    grant = preview_token.read(SECRET, params["preview"])
    assert params["path"] == "/" and grant.at is None
    assert grant.account_id == seeded.execute(select(Account.id).where(Account.email == "editor@natyasutra.com")
                                              ).scalar_one()
    link = re.search(r'href="(https://www\.example\.test/preview\?[^"]+)"', page).group(1)
    query = parse_qs(urlparse(html.unescape(link)).query)
    assert query["path"] == ["/"] and preview_token.read(SECRET, query["token"][0])
    assert "Drafts are included" in page and "Open the preview on the site" in page

    asked.clear()
    client.get(url(home) + "/preview?path=/&at=2027-01-01T09:00")
    assert preview_token.read(SECRET, asked[0][1]["preview"]).at.isoformat() == "2027-01-01T09:00:00"
    asked.clear()
    page = html.unescape(client.get(url(home) + "/preview?path=/&at=soon").text)
    assert "could not be read" in page and preview_token.read(SECRET, asked[0][1]["preview"]).at is None
    asked.clear()
    page = client.get(url(home) + "/preview?path=/&show=live").text
    assert "preview" not in asked[0][1] and "Live content only" in page and "Open the preview" not in page


def test_a_subject_layout_with_only_drafts_is_previewed_on_one_of_them(client, seeded, monkeypatch, previews_on):
    asked = []
    monkeypatch.setattr(site_preview, "_get", answering(asked))
    cls = template(seeded, "class")
    a_class(seeded, "Abhinaya basics", status="draft")
    client.get(url(cls) + "/preview")
    assert asked[-1][1]["path"] == f"{cls.route_prefix}/abhinaya-basics"
    asked.clear()
    page = client.get(url(cls) + "/preview?show=live").text                   # live only: the sitemap has none
    assert [p for p, _ in asked] == ["/api/sitemap"] and "No live page uses this layout" in page


def test_a_refused_preview_link_is_explained(monkeypatch, previews_on):
    import io
    import urllib.error
    import urllib.request

    def refuse(url, timeout):
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(b'{"detail": "This preview link '
                                                                              b'is not valid."}'))
    monkeypatch.setattr(get_settings(), "site_api_url", "http://api.test")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    answer = site_preview.compose("/", "v1.x.y")
    assert answer.status == 401 and "is not valid" in answer.error and "SITE_API_PREVIEW_SECRET" in answer.error


def test_the_mudra_list_links_each_mudra_to_its_preview(client, seeded, monkeypatch):
    mudras_from_seed(seeded, publish=False)
    assert "Preview on the site" not in client.get("/site/mudras").text
    monkeypatch.setattr(get_settings(), "preview_secret", SECRET)
    page = html.unescape(client.get("/site/mudras").text)
    assert page.count("Preview on the site") == 52 and "/preview?path=%2Fmudra%2Fpataka&token=v1." in page


def test_describe_reads_every_kind_of_slot_value():
    assert site_preview.describe(None) == "(empty)"
    assert site_preview.describe([]) == "(none)"
    assert site_preview.describe({"kind": "media", "type": "image", "url": "u", "key": "a.webp"}) == "Picture: a.webp"
    assert site_preview.describe({"kind": "testimonial", "rating": 5, "author": "Asha", "text": "Lovely"}) == \
        "5★ Asha: Lovely"
    assert site_preview.describe("x" * 200).endswith("…")


# ---------------------------------------------------------------------------------------------------------------
# Mudras
# ---------------------------------------------------------------------------------------------------------------

def mudra(db, slug) -> tuple[Item, Mudra]:
    item = db.execute(select(Item).where(Item.kind == "mudra", Item.slug == slug)).scalar_one()
    return item, db.get(Mudra, item.id)


def test_the_mudra_drafts_are_checked_and_published(client, seeded):
    mudras_from_seed(seeded, publish=False)
    page = client.get("/site/mudras").text
    assert "52 hand gestures" in page and "0 live" in page and "49 ready to publish" in page
    assert "3 need a meaning" in page

    no_meaning = seeded.execute(select(Item).join(Mudra, Mudra.item_id == Item.id)
                                .where(Mudra.meaning.is_(None))).scalars().first()
    r = post(client, f"/site/mudras/{no_meaning.id}/publish", action="now")
    assert "Still missing: a meaning" in r.text

    pataka, _ = mudra(seeded, "pataka")
    post(client, f"/site/mudras/{pataka.id}/publish", action="now")
    seeded.expire_all()
    assert seeded.get(Item, pataka.id).status == "published"

    r = post(client, "/site/mudras/publish-ready")
    assert "Published 48 mudras" in r.text
    seeded.expire_all()
    assert seeded.execute(select(Item).where(Item.kind == "mudra", Item.status == "published")).scalars().all().__len__() == 49
    assert "No mudra is ready" in post(client, "/site/mudras/publish-ready").text

    post(client, f"/site/mudras/{no_meaning.id}", meaning="Plough", short_description="Used for a plough.")
    seeded.expire_all()
    assert seeded.get(Mudra, no_meaning.id).meaning == "Plough"
    post(client, f"/site/mudras/{no_meaning.id}/publish", action="now")
    seeded.expire_all()
    assert seeded.get(Item, no_meaning.id).status == "published"

    r = post(client, f"/site/mudras/{pataka.id}", meaning="")
    assert "A live mudra needs its meaning" in r.text
    post(client, f"/site/mudras/{pataka.id}/publish", action="unpublish")
    seeded.expire_all()
    assert seeded.get(Item, pataka.id).status == "draft"


def test_mudras_need_the_publish_permission(seeded):
    mudras_from_seed(seeded, publish=False)
    make_account(seeded, "viewer@natyasutra.com", "admin", policy=None)
    viewer = signed_in("viewer@natyasutra.com")
    page = viewer.get("/site/mudras")
    assert page.status_code == 200 and "Publish now" not in page.text
    pataka, _ = mudra(seeded, "pataka")
    token = csrf(page.text)
    assert viewer.post(f"/site/mudras/{pataka.id}/publish", data={"csrf_token": token, "action": "now"}).status_code == 403
    assert viewer.post("/site/mudras/publish-ready", data={"csrf_token": token}).status_code == 403


# ---------------------------------------------------------------------------------------------------------------
# A media slot's picture: uploaded, or one already on the site (step 6a)
# ---------------------------------------------------------------------------------------------------------------

@pytest.fixture
def storage_folder(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "media_bucket", "")
    monkeypatch.setattr(settings, "media_dir", str(tmp_path))
    return tmp_path


def _png(width=1200, height=600) -> bytes:
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (width, height), (120, 30, 60)).save(out, "PNG")
    return out.getvalue()


def _uploaded(data: bytes, name="hero.png") -> str:
    """What the browser leaves in the picture field after an upload: a key under uploads/ with the file there."""
    from app import uploads
    key = f"uploads/2026/12/{name}"
    uploads.storage().write(key, data, "image/png")
    return key


def _library_photo(db, title, key, alt=None):
    from tests.conftest import make_item
    from app.models import Media
    item = make_item(db, title, status="published")
    item.kind = "media"
    db.add(Media(item_id=item.id, media_type="photo", source="upload", storage_key=key, alt_text=alt,
                 mime_type="image/webp", width=1600, height=900))
    db.commit()
    return item


def _media_slot(seeded):
    for t in seeded.execute(select(CmsPageTemplate).order_by(CmsPageTemplate.id)).scalars():
        for p in seeded.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id)
                                .order_by(CmsPlacement.id)).scalars():
            slot = seeded.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id == p.block_id,
                                                             CmsBlockSlot.slot_type == "media")).scalars().first()
            if slot is not None and "text" in layouts.sources_for(slot, t.subject):
                return t, p, slot
    raise AssertionError("the seed has no media slot the team can fill")


def test_a_picture_uploaded_from_the_computer_fills_a_media_slot(client, seeded, storage_folder):
    t, p, slot = _media_slot(seeded)
    page_html = client.get(url(t, p)).text
    assert 'name="image_key"' in page_html and "data-upload" in page_html
    assert "There are no pictures in the media library yet" in page_html

    key = _uploaded(_png())
    r = post(client, url(t, p, slot), source="text", image_key=key, pick_key="")
    assert "saved" in r.text, r.text[:2000]
    seeded.expire_all()
    assert fill(seeded, p, slot).config == {"image_key": key}
    assert (storage_folder / "uploads/2026/12/hero/w800.webp").is_file()          # claimed: web sizes made
    assert "picture-preview" in client.get(url(t, p)).text                         # shown on the form

    # Saved again unchanged: not checked again (the file could have been tidied away), still the same picture
    (storage_folder / key).unlink()
    r = post(client, url(t, p, slot), source="text", image_key=key, pick_key="")
    assert "saved" in r.text
    # A new upload that isn't a picture is refused, and nothing changes
    bad = _uploaded(b"not a picture at all", "notes.png")
    r = post(client, url(t, p, slot), source="text", image_key=bad, pick_key="")
    assert "not a picture" in r.text
    seeded.expire_all()
    assert fill(seeded, p, slot).config == {"image_key": key}


def test_a_picture_already_on_the_site_can_be_found_and_chosen(client, seeded, storage_folder):
    t, p, slot = _media_slot(seeded)
    _library_photo(seeded, "Margam at the Music Academy", "legacy/photos/margam_2019.jpg", alt="Dancers on stage")
    _library_photo(seeded, "Workshop poster", "uploads/2026/11/poster.png")
    gone = _library_photo(seeded, "Old banner", "uploads/2026/10/banner.png")
    gone.status = "archived"
    seeded.commit()

    page_html = html.unescape(client.get(url(t, p)).text)
    assert "The newest pictures on the site" in page_html
    assert "Margam at the Music Academy" in page_html and "Workshop poster" in page_html
    assert "Old banner" not in page_html                                           # archived: not offered

    found = html.unescape(client.get(url(t, p) + "?pq=margam_2019").text)          # by file name, _ taken literally
    assert "Margam at the Music Academy" in found and "Workshop poster" not in found
    assert "No picture on the site matches that" in client.get(url(t, p) + "?pq=nothing-like-it").text
    by_alt = html.unescape(client.get(url(t, p) + "?pq=dancers").text)            # by alt text
    assert "Margam at the Music Academy" in by_alt and "Workshop poster" not in by_alt

    r = post(client, url(t, p, slot), source="text", image_key="", pick_key="legacy/photos/margam_2019.jpg")
    assert "saved" in r.text
    seeded.expire_all()
    assert fill(seeded, p, slot).config == {"image_key": "legacy/photos/margam_2019.jpg"}

    # A new upload and a picked picture at once: which one was meant? Refused.
    key = _uploaded(_png(), "other.png")
    r = post(client, url(t, p, slot), source="text", image_key=key, pick_key="uploads/2026/11/poster.png")
    assert "Choose one picture" in r.text
    # Picking while the field still holds the picture now is the usual case
    r = post(client, url(t, p, slot), source="text", image_key="legacy/photos/margam_2019.jpg",
             pick_key="uploads/2026/11/poster.png")
    assert "saved" in r.text
    seeded.expire_all()
    assert fill(seeded, p, slot).config == {"image_key": "uploads/2026/11/poster.png"}
    # A picture and a video at once is still refused
    r = post(client, url(t, p, slot), source="text", image_key="uploads/2026/11/poster.png",
             video_url="https://www.youtube.com/watch?v=abc")
    assert "not both" in r.text
    # A pick must be a picture in the library: an unchecked upload can't be slipped in that way
    r = post(client, url(t, p, slot), source="text", image_key="", pick_key=_uploaded(b"junk", "sneaky.png"))
    assert "not in the site's media library" in r.text
    seeded.expire_all()
    assert fill(seeded, p, slot).config == {"image_key": "uploads/2026/11/poster.png"}
