"""Review of 2026-12-13: customers' Country and Paid orders filters, a fee with no project, no "No kind yet"
tab, and the one-off fix (joined dates, the old "other artists", the old projects, newspapers)."""

import importlib.util
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from app import people, revenue
from app.models import (
    Account, Article, BankAccount, Collection, Contributor, ContributorArea, DimCountry, Item, Payout, Profile,
    Publication,
)
from tests.conftest import make_account, make_class, make_collection
from tests.test_review18 import _sale
from tests.test_review3 import admin, client  # noqa: F401


def _fix():
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / "fourteenth_review.py"
    spec = importlib.util.spec_from_file_location("fourteenth_review", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_customers_filter_by_country_and_by_more_than_so_many_paid_orders(db, refs, admin, client):
    india, usa = DimCountry(alpha_2="IN", name="India"), DimCountry(alpha_2="US", name="United States")
    db.add_all([india, usa])
    db.commit()
    cls = make_class(db, admin, "Bharatanatyam")
    many, two, none = (make_account(db, f"{n}@example.com", "customer") for n in ("many", "two", "none"))
    for account, country in ((many, india), (two, usa), (none, india)):
        profile = db.get(Profile, account.id) or Profile(account_id=account.id)
        profile.country_id = country.id
        db.merge(profile)
    db.commit()
    for n in range(6):
        _sale(db, many, cls, f"M-{n}")
    _sale(db, two, cls, "T-1")
    _sale(db, two, cls, "T-2", status="refunded")  # counted, as the Paid orders column counts it

    def shown(**kw):
        return {a.email.split("@")[0] for a, _ in db.execute(people.customers_query(**kw)).all()} & {"many", "two", "none"}
    assert shown(country_id=india.id) == {"many", "none"} and shown(country_id=usa.id) == {"two"}
    assert shown(paid_orders="1") == {"many", "two"} and shown(paid_orders="5") == {"many"}
    assert shown(paid_orders="10") == set()
    page = client.get("/customers").text
    assert "More than 5" in page and "India (2)" in page and "United States (1)" in page
    assert "many@example.com" not in client.get(f"/customers?country={usa.id}").text


def test_a_fee_can_be_paid_with_no_project(db, refs, admin):
    guru = db.get(Contributor, refs["guru"])
    payout = revenue.record_project_fee(db, admin, guru.id, None, Decimal("4000"), "INR", "Singing for a recording",
                                        date(2026, 12, 1))
    assert payout.project_item_id is None and payout.kind == "project_fee"


def test_artists_have_no_no_kind_yet_tab(db, refs, admin, client):
    assert "?kind=none" not in client.get("/people").text  # the tab is gone


def test_the_fix_dates_customers_folds_in_the_other_artists_and_drops_the_old_projects(db, refs, admin, tmp_path):
    fix = _fix()
    for table in ("usr_contributors", "cnt_item"):  # kept by the DDL, not the model
        for column in ("legacy_table VARCHAR(40)", "legacy_id INTEGER"):
            db.execute(text(f"ALTER TABLE {table} ADD COLUMN {column}"))
    # joined dates
    customer = make_account(db, "old@example.com", "customer")
    customer.legacy_source, customer.legacy_id = "tb_student", 24
    db.commit()
    csv_file = tmp_path / "join.csv"
    csv_file.write_text("student_id,joined\n24,2019-10-31 14:07:25\n", encoding="utf-8")
    fix.JOIN_DATES = csv_file
    assert fix.join_dates(db, admin, apply=True) == 1
    assert db.get(Account, customer.id).created_at == datetime(2019, 10, 31, 14, 7, 25)
    assert fix.join_dates(db, admin, apply=False) == 0

    # the old "other artists"
    def person(name, table, legacy_id):
        p = Contributor(contributor_type="artist", display_name=name, status="active")
        db.add(p)
        db.flush()
        db.execute(text("UPDATE usr_contributors SET legacy_table=:t, legacy_id=:i WHERE id=:p"),
                   {"t": table, "i": legacy_id, "p": p.id})
        return p
    madhu, madhu_paid = person("Kottakkal Madhu", "tb_music_artist", 9), person("Kottakkal Madhu", "tb_other_artist", 5)
    test_record = person("Ajithkumar", "tb_other_artist", 1)
    kannan = person("Kannan K P", "tb_other_artist", 4)
    project = make_collection(db, admin, "project", "Gita Govindam Mohiniyattam")
    db.execute(text("UPDATE cnt_item SET legacy_table='tb_project', legacy_id=3 WHERE id=:i"), {"i": project.id})
    bank = BankAccount(contributor_id=madhu_paid.id, holder_name="Kottakkal Madhu", account_number_enc=b"x",
                       account_last4="1234")
    db.add(bank)
    db.flush()
    fee = Payout(contributor_id=madhu_paid.id, bank_account_id=bank.id, kind="project_fee", project_item_id=project.id,
                 amount=Decimal("25000"), currency="INR", status="paid", requested_by=admin.id,
                 paid_on=date(2003, 6, 20), remarks="Paid through the old site.")
    db.add(fee)
    db.commit()

    assert fix.merge_artists(db, admin, apply=True) == 1
    assert db.get(Contributor, madhu_paid.id).merged_into_id == madhu.id
    assert db.get(BankAccount, bank.id).contributor_id == madhu.id and db.get(Payout, fee.id).contributor_id == madhu.id
    assert fix.delete_test_artist(db, admin, apply=True) == 1 and db.get(Contributor, test_record.id).deleted_at
    assert fix.music_kind(db, admin, apply=True) == 1
    assert db.get(ContributorArea, (kannan.id, refs["music"])) is not None
    assert fix.fee_date(db, admin, apply=True) == 1 and db.get(Payout, fee.id).paid_on == date(2023, 6, 20)
    assert fix.projects(db, admin, apply=True) == 1
    fee = db.get(Payout, fee.id)
    assert fee.project_item_id is None and fee.remarks.endswith("Project fee for Gita Govindam Mohiniyattam.")
    assert db.get(Item, project.id).deleted_at is not None
    # a second run finds nothing to do
    assert (fix.merge_artists(db, admin, apply=False), fix.delete_test_artist(db, admin, apply=False),
            fix.music_kind(db, admin, apply=False), fix.fee_date(db, admin, apply=False),
            fix.projects(db, admin, apply=False)) == (0, 0, 0, 0, 0)
    assert "Kottakkal Madhu" in [p.display_name for p in db.execute(people.contributors_query()).scalars()]


def test_the_fix_tidies_newspaper_names_into_one_per_paper(db, refs, admin):
    fix = _fix()
    papers = {name: Publication(name=name) for name in ("The New Indian Express", "New Indian Express", "DECCAN HERALD")}
    db.add_all(papers.values())
    db.commit()
    items = []
    for name in papers:
        item = Item(kind="article", slug=name.lower().replace(" ", "-"), title=name, status="published",
                    visibility="public", created_by=admin.id)
        db.add(item)
        db.flush()
        db.add(Article(item_id=item.id, article_type_id=refs["media"], publication_id=papers[name].id))
        items.append(item)
    db.commit()
    assert fix.papers(db, admin, apply=True) == 2
    names = sorted(p.name for p in db.query(Publication).all())
    assert names == ["Deccan Herald", "The New Indian Express"]
    assert db.get(Article, items[1].id).publication_id == papers["The New Indian Express"].id
    assert fix.papers(db, admin, apply=False) == 0


def test_back_from_someones_earnings_goes_to_them_and_on_back_to_where_they_were_opened(db, refs, admin, client):
    """The loop (review, 2026-12-13): artist > See their earnings > back to the artist, whose back link then
    led to their earnings again, and so on."""
    guru = db.get(Contributor, refs["guru"])
    person, earnings = f"/people/{guru.id}", f"/revenue/person/{guru.id}"
    client.get("/people")
    client.get(person, headers={"referer": "http://testserver/people"})
    page = client.get(earnings, headers={"referer": f"http://testserver{person}"}).text
    assert f'<a href="{person}">&larr; Guru Test</a>' in page  # its back link: the artist
    page = client.get(person, headers={"referer": f"http://testserver{earnings}"}).text
    assert '<a href="/people">&larr; Artists</a>' in page and f'href="{earnings}">&larr;' not in page
    # the Revenue page's Person filter, and old links, lead to the person's own page
    answer = client.get(f"/revenue?person={guru.id}&date_from=2026-01-01", follow_redirects=False)
    assert answer.headers["location"] == f"{earnings}?date_from=2026-01-01"


def test_someones_payouts_have_their_own_page_with_a_way_back(db, refs, admin, client):
    guru = db.get(Contributor, refs["guru"])
    person, payouts = f"/people/{guru.id}?tab=work", f"/payouts/person/{guru.id}"
    client.get("/people")
    assert f'href="{payouts}"' in client.get(person, headers={"referer": "http://testserver/people"}).text
    page = client.get(payouts, headers={"referer": f"http://testserver{person}"}).text
    assert "<h1>Guru Test: payouts</h1>" in page and f'<a href="{person}">&larr; Guru Test</a>' in page
    page = client.get(person, headers={"referer": f"http://testserver{payouts}"}).text
    assert '<a href="/people">&larr; Artists</a>' in page and f'href="{payouts}">&larr;' not in page
    assert client.get(f"/payouts?person={guru.id}", follow_redirects=False).headers["location"].startswith(payouts)


def test_articles_link_to_bundles_and_live_collections_and_search_lists_them_with_the_classes(db, refs, admin, client):
    """Review, 2026-12-13: the Intermediate Lessons bundle and the Gita Govinda collection were missing from
    the classes an article links to, and search listed them apart from the classes."""
    from app import articles
    from app.models import Price
    bundle = make_collection(db, admin, "collection", "Intermediate Pack")
    plain = make_collection(db, admin, "collection", "Intermediate Story")
    hidden = make_collection(db, admin, "collection", "Intermediate Draft")
    for c in (bundle, plain):
        c.status, c.visibility = "published", "public"
    db.add(Price(item_id=bundle.id, access_model="subscription", price_kind="fresh", price_inr=6000,
                 is_active=True))
    cls = make_class(db, admin, "Intermediate Kathak")
    db.commit()
    options = dict(articles.class_options(db))
    assert options[bundle.id] == "Intermediate Pack (bundle)"
    assert options[plain.id] == "Intermediate Story (collection)"
    assert options[cls.id] == "Intermediate Kathak"
    assert hidden.id not in options
    item = articles.create_article(db, admin, articles.SECTIONS["updates"],
                                   {"title": "News", "body": "Hello", "status": "draft", "visibility": "public"})
    articles.add_link(db, item, admin, "class", str(bundle.id))
    assert [(l["title"], l["url"]) for l in articles.links(db, item.id)] == [
        ("Intermediate Pack (bundle)", f"/collections/{bundle.id}")]
    page = client.get("/search?q=Intermediate").text
    classes = page.split("<h2>Classes</h2>")[1].split("</table>")[0]
    assert f'href="/collections/{bundle.id}"' in classes and "Bundle of classes" in classes
    assert f'href="/collections/{plain.id}"' in classes and "Collection of classes" in classes
    assert f'href="/classes/{cls.id}"' in classes


def test_a_deleted_classs_sales_are_found_by_name_listed_under_deleted_and_shown_read_only(db, refs, admin, client):
    """Review, 2026-12-13: Neela Varnam's orders seemed lost after the 64 removed classes were deleted. They
    were kept, but the Orders search didn't look at what was bought and a deleted class couldn't be opened."""
    buyer = make_account(db, "buyer@example.org", "customer")
    gone = make_class(db, admin, "Neela Varnam Old")
    order = _sale(db, buyer, gone, "NV-1")
    gone.deleted_at = datetime(2026, 12, 12, 12, 0)
    db.commit()
    # the Orders list finds it by the class's name
    found = client.get("/orders?q=Neela+Varnam").text
    assert f'href="/orders/{order.id}"' in found
    # the class lists have a Deleted tab with it
    listing = client.get("/classes?status=deleted").text
    assert "Deleted <span" in listing and f'/classes/{gone.id}' in listing
    assert f'/classes/{gone.id}' not in client.get("/classes").text
    # its page is read-only, with its sale and its buyer
    details = client.get(f"/classes/{gone.id}").text
    main = details.split("<main", 1)[1]
    assert "Deleted on" in main and "1 order · 1 buyer" in main and "method=\"post\"" not in main
    sales = client.get(f"/classes/{gone.id}?tab=sales").text
    assert f'href="/orders/{order.id}"' in sales and "buyer@example.org" in sales
    # the order and the customer's access link to it
    assert f'<a href="/classes/{gone.id}">Neela Varnam Old</a> <span class="muted">(deleted)</span>' in client.get(
        f"/orders/{order.id}").text
    # a class that isn't deleted, or no class at all, is not shown this way
    assert client.get("/classes/999999").status_code == 404


def test_orders_and_customers_show_the_country_and_access_can_show_30_days(db, refs, admin, client):
    """Review, 2026-12-13: a Country column and filter on Orders (no Paid through column, the day without the
    time), Country in place of Account on Customers, and Ending in 30 days on Access."""
    india, usa = DimCountry(alpha_2="IN", name="India"), DimCountry(alpha_2="US", name="United States")
    db.add_all([india, usa])
    db.commit()
    cls = make_class(db, admin, "Mohiniyattam Basics")
    here, there = make_account(db, "here@example.com", "customer"), make_account(db, "there@example.com", "customer")
    for account, country in ((here, india), (there, usa)):
        profile = db.get(Profile, account.id) or Profile(account_id=account.id)
        profile.country_id = country.id
        db.merge(profile)
    db.commit()
    mine, theirs = _sale(db, here, cls, "IN-1"), _sale(db, there, cls, "US-1")
    page = client.get("/orders").text
    table = page.split("<table", 1)[1]
    assert "<th>Country</th>" in table and "Paid through</th>" not in table
    row = table.split("IN-1", 1)[1].split("</tr>", 1)[0]
    assert "India" in row
    assert mine.created_at.strftime("%H:%M") not in table.split("IN-1", 1)[0].rsplit("<tr>", 1)[1]
    only_us = client.get(f"/orders?country={usa.id}").text
    assert "US-1" in only_us and "IN-1" not in only_us
    customers = client.get("/customers").text
    assert "<th>Country</th>" in customers and "<th>Account</th>" not in customers
    assert "United States" in customers.split("there@example.com", 1)[1].split("</tr>", 1)[0]
    access = client.get("/access?state=active&ending=30").text
    assert 'href="/access?state=active&amp;ending=30" class="current"' in access or \
        'href="/access?state=active&ending=30" class="current"' in access


def test_a_picture_opens_over_the_page_not_at_its_storage_address(db, refs, admin, client):
    from app.models import Media
    cls = make_class(db, admin, "Pictured Class")
    picture = Item(kind="media", slug="pic", title="Cover photo", status="published", visibility="public",
                   created_by=admin.id)
    db.add(picture)
    db.flush()
    db.add(Media(item_id=picture.id, media_type="photo", source="external", external_ref="https://example.org/cover.jpg",
                 alt_text="Dancer on stage"))
    from app.models import ItemMedia
    db.add(ItemMedia(item_id=cls.id, media_id=picture.id, role="cover"))
    db.commit()
    page = client.get(f"/classes/{cls.id}?tab=images").text
    link = page.split('class="picture-row"', 1)[1].split(">", 1)[0]
    assert "data-preview" in link and 'target="_blank"' not in link and "Dancer on stage" in link
