"""Free Beyond Dance series (2026-12-12): a free series is listed only under Free, not in its section's list,
and Free > Beyond Dance is one list of playlists and series, as the old site's videos were."""

from app import pricing
from app.models import Collection, DimClassArea, Item
from tests.conftest import make_class, make_collection
from tests.test_review3 import admin, client  # noqa: F401


def test_a_free_series_is_only_under_free_in_one_list_with_the_playlists(db, refs, admin, client):
    culture = DimClassArea(code="culture", label="Beyond Dance series", short_label="Beyond Dance",
                           category_domain="culture", category_label="Topic", sort_order=3, item_noun="series",
                           item_noun_plural="series")
    db.add(culture)
    db.commit()
    free, paid = make_class(db, admin, "Baul Music"), make_class(db, admin, "Ayurveda Talks")
    for s in (free, paid):
        db.get(Collection, s.id).area_id = culture.id
    db.commit()
    pricing.set_price(db, free, admin, {"access": "free"})
    pricing.set_price(db, paid, admin, {"access": "pay_once", "price": "100"})
    playlist = make_collection(db, admin, "video_playlist", "Kerala Rituals")
    db.get(Collection, playlist.id).area_id = culture.id
    db.get(Item, playlist.id).status = "published"
    db.commit()

    section = client.get("/classes/section/culture").text
    assert "Ayurveda Talks" in section and "Baul Music" not in section  # moved, not copied
    assert "free ones are under Free" in section

    page = client.get("/free/culture").text
    assert page.count('<table class="table">') == 1
    assert "Free beyond dance videos" in page
    assert "Kerala Rituals" in page and "Free video playlist" in page
    assert "Baul Music" in page and "<td>Series</td>" in page
    assert "Ayurveda Talks" not in page
    assert page.index("Kerala Rituals") < page.index("Baul Music")  # live first
