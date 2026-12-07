"""The fifth review (2026-12-07). Everyone is an artist: "Gurus and artists" becomes Artists, split by kind
(one kind per section: Dance, Music, Beyond Dance), each with their main art form, and a level for dance
artists (Veteran Guru, Contemporary Guru, Art Practitioner). Their page shows Live like every other page,
and "Active" becomes "Can be chosen". Beyond Dance calls its things series. Free is its own part of the
sidebar. There is no separate media library: audio, tracks and videos are added where they are used."""

import re

import pytest
from fastapi.testclient import TestClient

from app import items, mailer, people
from app.content import ValidationError
from app.main import app
from app.models import (Collection, Contributor, ContributorArea, DimCategory, DimClassArea, Item, ItemMedia, Media,
                        Membership)
from tests.conftest import make_account, make_class, make_collection


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


@pytest.fixture
def client(db, refs, admin):
    client = TestClient(app)
    client.post("/login", data={"email": "anitha@invis.in", "csrf_token": csrf(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == "anitha@invis.in"][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf(client.get("/login/code").text)})
    return client


@pytest.fixture
def culture(db):
    area = DimClassArea(code="culture", label="Beyond Dance", short_label="Beyond Dance", category_domain="culture",
                        category_label="Topic", item_noun="series", item_noun_plural="series", sort_order=3)
    db.add(area)
    db.commit()
    return area


def csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def category(db, domain, label, active=True):
    c = DimCategory(code=f"{domain}-{label.lower()}", domain=domain, label=label, is_active=active)
    db.add(c)
    db.commit()
    return c


def artist(db, name, *kinds, status="active", ctype="artist"):
    person = Contributor(contributor_type=ctype, display_name=name, status=status)
    db.add(person)
    db.flush()
    for area_id, main_id, level in kinds:
        db.add(ContributorArea(contributor_id=person.id, area_id=area_id, main_category_id=main_id, guru_level=level))
    db.commit()
    return person


# ---------- 4, 5, 6, 7. Artists, by kind, with their main art form and level ----------

def test_artists_are_listed_by_kind_with_their_main_art_form_and_live_page(db, refs, admin, client):
    veena = category(db, "music", "Veena Recital")
    rajashree = artist(db, "Rajashree Warrier", (refs["dance"], refs["kathak"], "veteran"),
                       (refs["music"], veena.id, None))
    artist(db, "Jayalakshmi Sekhar", (refs["music"], veena.id, None))
    artist(db, "Invis Multimedia", ctype="producer")
    db.get(Contributor, rajashree.id).profile_status = "published"
    db.commit()

    page = client.get("/people").text
    assert "<h1>Artists</h1>" in page and "What they are" not in page and "Active" not in page
    assert re.search(r">Dance artists \(1\)<", page) and re.search(r">Music artists \(2\)<", page)
    assert re.search(r">Producers \(1\)<", page)
    row = page[page.index("Rajashree Warrier"):page.index("</tr>", page.index("Rajashree Warrier"))]
    assert "Kathak" in row and "Veteran Guru" in row and "Veena Recital" in row and ">Live<" in row

    dance = client.get("/people?kind=dance").text
    assert "Rajashree Warrier" in dance and "Jayalakshmi" not in dance and "Main dance form" in dance
    music = client.get("/people?kind=music").text
    assert "Main music style" in music and "Kathak" not in music  # only the music kind's main category
    assert "Jayalakshmi" not in client.get(f"/people?kind=music&form={refs['kathak']}").text
    assert ">Not live<" in client.get("/people?kind=music&page=not_live").text
    assert "Rajashree" not in client.get("/people?page=not_live").text
    assert client.get("/people?type=guru").text.count("Rajashree Warrier") == 1  # an old link still filters
    sidebar = client.get("/").text
    assert re.search(r'href="/people"[^>]*>Artists<', sidebar)


def test_kinds_main_art_form_and_level_are_set_on_the_artists_page(db, refs, admin, client, culture):
    hidden = category(db, "dance", "Online Workshop", active=False)
    ayurveda = category(db, "culture", "Ayurveda")
    person = artist(db, "M. R. Hari", (culture.id, None, None))
    page = client.get(f"/people/{person.id}").text
    assert "Dance forms" not in page and "Main topic" in page and "Veteran Guru" in page
    assert "Respected masters with years of experience" in page  # the level's meaning, as the business wrote it
    token = csrf(page)

    form = {"kind_dance": "1", "main_dance": str(refs["kathak"]), "level_dance": "practitioner",
            "kind_culture": "1", "main_culture": str(ayurveda.id)}
    client.post(f"/people/{person.id}/kinds", data={"csrf_token": token, **form})
    db.expire_all()
    kinds = {k.area.code: k for k in people.kinds_of(db, [person.id])[person.id]}
    assert (kinds["dance"].main.label, kinds["dance"].level_label, kinds["culture"].main.label) == (
        "Kathak", "Art Practitioner", "Ayurveda")
    lead = client.get(f"/people/{person.id}").text
    assert "Dance artist (Kathak), Art Practitioner" in lead and "Beyond Dance artist (Ayurveda)" in lead

    with pytest.raises(ValidationError, match="from the list"):  # a music category is not a dance form
        people.save_kinds(db, admin, person, {"kind_dance": "1", "main_dance": str(ayurveda.id)})
    with pytest.raises(ValidationError, match="hidden"):
        people.save_kinds(db, admin, person, {"kind_dance": "1", "main_dance": str(hidden.id)})
    with pytest.raises(ValidationError, match="at least one"):
        people.save_kinds(db, admin, person, {})
    people.save_kinds(db, admin, person, {"kind_culture": "1"})  # untick dance
    assert [k.area.code for k in people.kinds_of(db, [person.id])[person.id]] == ["culture"]


def test_can_be_chosen_replaces_active_and_decides_who_can_teach(db, refs, admin, client, culture):
    dancer = artist(db, "Geeta Chandran", (refs["dance"], refs["kathak"], "contemporary"))
    artist(db, "Retired Guru", (refs["dance"], refs["kathak"], "veteran"), status="inactive")
    artist(db, "M. R. Hari", (culture.id, None, None))
    artist(db, "Margi Damu", (refs["music"], None, None))
    page = client.get(f"/people/{dancer.id}").text
    assert "Can be chosen" in page and ">Active<" not in page
    names = [p.display_name for p in people.teachers(db, refs["dance"])]
    assert names == ["Geeta Chandran"]  # a dance class's teacher is a dance artist who can be chosen
    assert [p.display_name for p in people.teachers(db, culture.id)] == ["M. R. Hari"]

    client.post(f"/people/{dancer.id}/profile", data={"csrf_token": csrf(page), "display_name": "Geeta Chandran"})
    db.expire_all()
    assert db.get(Contributor, dancer.id).status == "inactive"  # unticked
    assert "Can't be chosen" in client.get("/people?kind=dance").text
    assert people.teachers(db, refs["dance"]) == []

    cls = make_class(db, admin, "Bharatanatyam Basics")
    db.get(Collection, cls.id).area_id = refs["dance"]
    from app.models import ItemContributor
    db.add(ItemContributor(item_id=cls.id, contributor_id=dancer.id, role_id=refs["primary"], display_order=0))
    db.commit()
    details = client.get(f"/classes/{cls.id}").text  # the class keeps its teacher
    assert "Geeta Chandran (can&#39;t be chosen now)" in details or "Geeta Chandran (can't be chosen now)" in details


def test_adding_an_artist_ticks_their_kinds_or_makes_a_producer(db, refs, admin, client):
    page = client.get("/people/new?kind=dance").text
    assert "Add an artist" in page and re.search(r'value="dance" checked', page)
    token = csrf(page)
    again = client.post("/people/new", data={"csrf_token": token, "display_name": "Sudha", "what": "artist"}).text
    assert "Tick at least one kind" in again and 'value="Sudha"' in again
    client.post("/people/new", data={"csrf_token": token, "display_name": "Sudha", "what": "artist",
                                     "kind": ["dance", "music"]})
    sudha = db.execute(Contributor.__table__.select().where(Contributor.display_name == "Sudha")).first()
    assert {k.area.code for k in people.kinds_of(db, [sudha.id])[sudha.id]} == {"dance", "music"}
    client.post("/people/new", data={"csrf_token": token, "display_name": "Invis Multimedia", "what": "producer",
                                     "kind": ["dance"]})
    producer = db.execute(Contributor.__table__.select().where(Contributor.display_name == "Invis Multimedia")).first()
    assert producer.contributor_type == "producer" and people.kinds_of(db, [producer.id]) == {}
    with pytest.raises(ValidationError, match="already exists"):
        people.create_contributor(db, admin, "Sudha", ["dance"])


def test_a_person_merged_away_leads_to_the_one_kept(db, refs, admin, client):
    kept = artist(db, "Dr Deepti Omchery Bhalla", (refs["dance"], refs["kathak"], "contemporary"))
    gone = artist(db, "Dr. Deepti Omchery Bhalla", (refs["music"], None, None))
    db.get(Contributor, gone.id).merged_into_id = kept.id
    db.commit()
    response = client.get(f"/people/{gone.id}?tab=work", follow_redirects=False)
    assert response.headers["location"] == f"/people/{kept.id}?tab=work"
    assert "Dr. Deepti" not in client.get("/people").text
    assert "Dr. Deepti" in client.get(f"/people/{kept.id}").text  # "the old site also had ..."
    assert gone.id not in [c.id for c in items.contributors(db)]


def test_an_art_forms_artists_are_the_ones_whose_main_form_it_is(db, refs, admin, client):
    from app import artforms
    kathak, odissi = artforms.create_art_form(db, admin, "Manipuri"), artforms.create_art_form(db, admin, "Odissi")
    artist(db, "Pali Chandra", (refs["dance"], kathak.id, "contemporary"))
    artist(db, "Madhavi Mudgal", (refs["dance"], odissi.id, "veteran"))
    page = client.get(f"/art-forms/{kathak.id}?tab=gurus").text
    assert "Pali Chandra" in page and "Madhavi" not in page and "Contemporary Guru" in page and ">Not live<" in page


# ---------- 1. Beyond Dance has series, not classes ----------

def test_beyond_dance_calls_its_things_series(db, refs, admin, client, culture):
    nav = client.get("/").text
    assert re.search(r'href="/classes/section/culture"[^>]*>Series<', nav)
    listing = client.get("/classes/section/culture").text
    assert "Add a series" in listing and "Add a class" not in listing and "Each series has" in listing
    assert "<h1>Add a series</h1>" in client.get("/classes/new?area=culture").text
    assert "Add a class" in client.get("/classes/section/dance").text  # dance keeps its classes
    series = make_class(db, admin, "Ayurveda for Dancers")
    db.get(Collection, series.id).area_id = culture.id
    db.commit()
    assert "Beyond Dance series" in client.get(f"/classes/{series.id}").text


# ---------- 2. Free is its own part of the sidebar ----------

def test_free_has_its_own_group_with_a_page_for_each_part(db, refs, admin, client, culture):
    nav = client.get("/").text
    free = nav[nav.index('data-group="Free"'):]
    free = free[:free.index("</details>")]
    assert 'href="/free/dance"' in free and 'href="/free/culture"' in free and 'href="/free/albums"' in free
    assert ">Dance videos<" in free and ">Beyond Dance videos<" in free and ">Music albums<" in free
    assert re.search(r'data-group="Free"\s+open data-main', nav)
    page = client.get("/free/culture").text
    assert "<h1>Free beyond dance videos</h1>" in page and re.search(r'href="/free/culture" class="current"', page)
    assert client.get("/free?tab=albums", follow_redirects=False).headers["location"] == "/free/albums"
    assert client.get("/free", follow_redirects=False).headers["location"] == "/free/dance"
    assert client.get("/free/nowhere").status_code == 404


# ---------- 3. no separate media library: add where it is used ----------

def test_audio_tracks_and_videos_are_added_where_they_are_used(db, refs, admin, client):
    assert 'href="/media"' not in client.get("/").text
    cls = make_class(db, admin, "Kathak Basics")
    db.get(Item, cls.id).status = "published"
    db.commit()
    page = client.get(f"/classes/{cls.id}?tab=audio").text
    assert "media library" not in page and "/media/new" not in page
    client.post(f"/classes/{cls.id}/audio/new", data={"csrf_token": csrf(page), "title": "Tatkar practice",
                                                       "url": "https://files.example/tatkar.mp3"})
    link = db.execute(ItemMedia.__table__.select().where(ItemMedia.item_id == cls.id)).first()
    audio = db.get(Item, link.media_id)
    assert (audio.title, audio.status, db.get(Media, audio.id).media_type, link.role) == (
        "Tatkar practice", "published", "audio", "audio")  # live with its class
    bad = client.post(f"/classes/{cls.id}/audio/new", data={"csrf_token": csrf(page), "title": "X",
                                                             "url": "http://files.example/x.mp3"}).text
    assert "https://" in bad

    album = make_collection(db, admin, "album", "Veena Melodies")
    tracks = client.get(f"/music/{album.id}?tab=members").text
    assert "Link to the track file" in tracks and "media library" not in tracks
    items.new_member(db, album, admin, "Raga Mohanam", "https://files.example/mohanam.mp3")
    member = db.execute(Membership.__table__.select().where(Membership.collection_item_id == album.id)).first()
    assert (db.get(Item, member.item_id).status, db.get(Media, member.item_id).media_type) == ("draft", "track")

    playlist = items.create_collection(db, admin, "video_playlist", "Adavus", area_id=refs["dance"])
    with pytest.raises(ValidationError, match="YouTube"):
        items.new_member(db, playlist, admin, "Lesson", "https://vimeo.com/1")
    items.new_member(db, playlist, admin, "Adavu 1", "https://www.youtube.com/watch?v=abc")
    images = client.get(f"/music/{album.id}?tab=images").text
    assert "Add an image" in images and "library" not in images


def test_every_tab_of_an_artists_page_opens(db, refs, admin, client):
    """The Work tab names each credit's kind ("Class"): the artist-kind helper must not hide that."""
    from app.models import ItemContributor
    person = artist(db, "M. R. Hari", (refs["dance"], refs["kathak"], "contemporary"))
    cls = make_class(db, admin, "Miyawaki Afforestation")
    db.add(ItemContributor(item_id=cls.id, contributor_id=person.id, role_id=refs["primary"], display_order=0))
    db.commit()
    for tab in ("profile", "biography", "work", "bank", "login"):
        response = client.get(f"/people/{person.id}?tab={tab}")
        assert response.status_code == 200, tab
    assert "Miyawaki Afforestation" in client.get(f"/people/{person.id}?tab=work").text


def test_the_lists_credited_on_number_matches_the_artists_tab(db, refs, admin, client):
    """Something deleted (an old duplicate class) is left out of both, so the two numbers agree."""
    from datetime import datetime

    from app.models import ItemContributor
    person = artist(db, "Smitha Rajan", (refs["dance"], refs["kathak"], "contemporary"))
    kept, gone = make_class(db, admin, "Mohiniyattam Basics"), make_class(db, admin, "Old Duplicate")
    for item in (kept, gone):
        db.add(ItemContributor(item_id=item.id, contributor_id=person.id, role_id=refs["primary"], display_order=0))
    db.get(Item, gone.id).deleted_at = datetime.utcnow()
    db.commit()
    assert people.credit_counts(db, [person.id]) == {person.id: 1}
    assert "Old Duplicate" not in client.get(f"/people/{person.id}?tab=work").text


def test_the_albums_list_finds_albums_in_latest_without_a_tag_on_the_row(db, refs, admin, client):
    from app import latest
    shown, other = make_collection(db, admin, "album", "Veena Melodies"), make_collection(db, admin, "album", "Flute Ragas")
    latest.set_shown(db, admin, db.get(Item, shown.id), True)
    page = client.get("/music").text
    assert "Veena Melodies" in page and "Flute Ragas" in page and 'name="latest"' in page
    assert 'title="Ticked: Show in Latest"' not in page  # no Latest tag on any row
    ticked = client.get("/music?latest=1").text
    assert "Veena Melodies" in ticked and "Flute Ragas" not in ticked
    assert re.search(r'name="latest" value="1"\s+checked', ticked)
    assert other.id
