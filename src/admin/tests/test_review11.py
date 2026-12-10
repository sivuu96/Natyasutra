"""The seventh review (2026-12-10): India and abroad on an item's Sales tab, how many Latest shows, one
description with headings (no separate sections), art form tags, and filters on an art form's classes."""

import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app import artforms, latest, richtext
from app.content import ValidationError
from app.models import Collection, DimCategory, Item, Order, OrderItem, Setting
from tests.conftest import make_class, make_collection
from tests.test_review3 import admin, client, csrf  # noqa: F401 (admin and client are fixtures)

DDL = Path(__file__).resolve().parents[2] / "db" / "ddl"


# ---------- 1. India and abroad on the Sales tab ----------

def test_the_sales_tab_splits_india_and_abroad(db, refs, admin, client):
    from tests.conftest import make_account
    customer = make_account(db, "ravi@example.org", "customer")
    cls = make_class(db, admin, "Bharatanatyam Basics")
    for number, currency, inr, usd in (("IN-1", "INR", "1500", None), ("IN-2", "INR", "1000", None),
                                       ("US-1", "USD", "0", "25")):
        order = Order(account_id=customer.id, order_number=number, status="paid", currency=currency,
                      subtotal_inr=Decimal(inr), discount_inr=0, tax_inr=0, total_inr=Decimal(inr), refunded_inr=0,
                      total_usd=Decimal(usd) if usd else None)
        db.add(order)
        db.flush()
        db.add(OrderItem(order_id=order.id, item_id=cls.id, unit_price_inr=Decimal(inr), line_total_inr=Decimal(inr),
                         line_total_usd=Decimal(usd) if usd else None, tax_inr=0))
    db.commit()
    page = client.get(f"/classes/{cls.id}?tab=sales").text
    assert "All time: 3 sold, before refunds." in page
    india = page.split(">India <")[1].split("</div>")[0]
    abroad = page.split(">Abroad <")[1].split("</div>")[0]
    assert "2 sold" in india and "2,500" in india
    assert "1 sold" in abroad and "25" in abroad


# ---------- 2. How many Latest shows ----------

def _live_album(db, admin, title, ticked_days_ago, refs=None):
    """A live dance class ticked for Latest (albums were in Latest until the ninth review)."""
    album = make_class(db, admin, title)
    db.get(Collection, album.id).area_id = refs["dance"]
    item = db.get(Item, album.id)
    item.status, item.visibility, item.published_from = "published", "public", datetime(2020, 1, 1)
    db.commit()
    latest.set_shown(db, admin, item, True)
    from app.models import Latest
    db.get(Latest, item.id).added_at = datetime.utcnow() - timedelta(days=ticked_days_ago)
    db.commit()
    return item


def test_only_the_newest_ticked_show_in_latest_and_the_rest_stay_ticked(db, refs, admin, client):
    assert latest.max_shown(db) == 3
    oldest = _live_album(db, admin, "Oldest Album", 40, refs)
    newer = [_live_album(db, admin, f"Album {n}", n, refs) for n in (3, 2, 1)]
    listed = latest.entries(db)
    assert [e.item.id for e in listed if e.on_site] == [a.id for a in reversed(newer)]
    out = next(e for e in listed if e.item.id == oldest.id)
    assert not out.on_site and out.why_not == "Only the newest 3 show in Latest"
    assert latest.state(db, oldest)["ticked"] and latest.state(db, oldest)["crowded_out"]
    assert "newer ones have taken its place" in client.get(f"/classes/{oldest.id}").text

    page = client.get("/settings/lists").text
    assert 'action="/settings/latest-max"' in page
    client.post("/settings/latest-max", data={"csrf_token": csrf(page), "max": "4"})
    db.expire_all()
    assert latest.max_shown(db) == 4 and db.get(Setting, latest.MAX_CODE).int_value == 4
    assert all(e.on_site for e in latest.entries(db))
    for wrong in (0, 51, None):
        with pytest.raises(ValidationError, match="from 1 to 50"):
            latest.set_max_shown(db, admin, wrong)


# ---------- 3. One description, with headings ----------

@pytest.mark.parametrize("typed, kept", [
    ("<h1>Intro</h1><p>Text</p><h4>Small</h4>", "<h2>Intro</h2><p>Text</p><h3>Small</h3>"),
    ("<h2>Credits</h2><h3>Music</h3><p>G. S. Rajan</p>", "<h2>Credits</h2><h3>Music</h3><p>G. S. Rajan</p>"),
    ("<ul><li><h2>In a list</h2></li></ul>", "<ul><li>In a list</li></ul>"),
])
def test_a_description_keeps_headings_and_sub_headings(typed, kept):
    assert richtext.clean(typed) == kept


def test_there_are_no_separate_sections_any_more(db, refs, admin, client):
    cls = make_class(db, admin)
    page = client.get(f"/classes/{cls.id}").text
    assert "More about this class" not in page and "Add a section" not in page
    assert re.search(r'<label for="description">Description\b', page)
    assert client.post(f"/items/{cls.id}/sections/add", data={"csrf_token": csrf(page)}).status_code in (404, 405)


def test_the_merge_file_adds_sections_to_the_end_of_the_description():
    sql = (DDL / "040_drop_sections_into_description.sql").read_text(encoding="utf-8")
    assert "SET SESSION group_concat_max_len" in sql
    assert "ORDER BY s.display_order, s.id" in sql  # in their order
    assert "'&amp;'" in sql and "'&lt;'" in sql  # titles are escaped
    assert "CONCAT(IFNULL(d.html_text, ''), m.more_text)" in sql  # after the description
    assert sql.rstrip().endswith("x.code = 'extra';")  # and the sections go


# ---------- 5. Art form tags ----------

def _kathak_is_an_art_form(db, refs) -> DimCategory:
    kathak = db.get(DimCategory, refs["kathak"])
    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    kathak.parent_id = root.id
    db.commit()
    return kathak


def test_an_art_form_page_has_tags(db, refs, admin, client):
    kathak = _kathak_is_an_art_form(db, refs)
    artforms.make_page(db, admin, kathak)
    page = client.get(f"/art-forms/{kathak.id}").text
    assert 'name="tags"' in page
    client.post(f"/art-forms/{kathak.id}", data={
        "csrf_token": csrf(page), "label": "Kathak", "slug": "kathak", "short_description": "", "description": "",
        "meta_title": "", "meta_description": "", "sort_order": "0", "is_active": "1",
        "tags": "Kathak,  Lucknow gharana , kathak"})
    from app import items
    assert items.tags_text(db, artforms.page_of(db, kathak.id).id) == "Kathak, Lucknow gharana"


# ---------- 4 and 6. The art forms list and an art form's classes ----------

def test_the_art_forms_list_has_no_workshops_column(db, refs, admin, client):
    assert "Workshops and webinars" not in client.get("/art-forms").text


def test_an_art_forms_classes_can_be_filtered(db, refs, admin, client):
    from app.models import ItemCategory
    _kathak_is_an_art_form(db, refs)
    made = {}
    for title, fmt, status in (("Kathak Basics", "class", "published"), ("Kathak Footwork", "workshop", "draft"),
                               ("Abhinaya Talk", "webinar", "published")):
        item = make_class(db, admin, title)
        db.get(Item, item.id).status = status
        db.get(Collection, item.id).format = fmt
        db.get(Collection, item.id).level_id = refs["level"] if fmt == "class" else None
        db.add(ItemCategory(item_id=item.id, category_id=refs["kathak"], is_primary=True))
        made[title] = item
    db.commit()

    def titles(**filters):
        return [i.title for i, _, _ in artforms.classes_of(db, refs["kathak"], **filters)]
    assert titles() == ["Abhinaya Talk", "Kathak Basics"]  # live only: the draft workshop is left out
    assert titles(q="kathak") == ["Kathak Basics"]
    assert titles(format="webinar") == ["Abhinaya Talk"]
    assert titles(level_id=refs["level"]) == ["Kathak Basics"]

    base = f"/art-forms/{refs['kathak']}?tab=classes"
    page = client.get(base + "&type=webinar").text
    assert "Abhinaya Talk" in page and "Kathak Basics" not in page and "1 shown." in page
    assert "None match these filters." in client.get(base + "&q=nothing-like-this").text
