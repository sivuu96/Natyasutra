"""Articles as two kinds (review, 2026-12-13): Latest updates (a page: text, videos, search-engine box) and
Media coverage (a card that links out: headline, newspaper from a list, date, link, clipping PDF)."""

import pytest

from app import articles as svc
from app import uploads
from app.content import ValidationError
from app.models import Article, ArticleLink, ContentChange, DimCategory, Item, Publication
from tests.conftest import make_account, make_class

UPDATES, MEDIA = svc.SECTIONS["updates"], svc.SECTIONS["media"]
UPDATE = {"title": "NatyaSutra launches intermediate classes", "short_description": "New level.",
          "body": "First paragraph.\n\nSecond paragraph.", "status": "published", "visibility": "public",
          "meta_title": "Intermediate classes", "meta_description": "Learn the next level.", "tags": "kathak, new"}
COVERAGE = {"title": "A keeper of art", "visibility": "public", "publication_id": "", "new_publication": "The Hindu",
            "published_on": "2015-07-23", "source_url": "https://www.thehindu.com/story", "clipping_key": ""}


@pytest.fixture
def editor(db, refs):
    return make_account(db, "anitha@invis.in", "admin")


def test_a_latest_update_keeps_its_search_engine_box_and_saving_never_publishes(db, editor, refs):
    item = svc.create_article(db, editor, UPDATES, UPDATE)  # UPDATE still says published: it is ignored
    assert item.kind == "article" and item.status == "draft"
    assert (item.meta_title, item.meta_description) == ("Intermediate classes", "Learn the next level.")
    assert svc.section_of(db, db.get(Article, item.id)) is UPDATES
    svc.update_article(db, item, db.get(Article, item.id), editor, {**UPDATE, "meta_title": "Next level"})
    assert db.get(Item, item.id).meta_title == "Next level"


def test_media_coverage_needs_its_newspaper_and_date_and_adds_a_new_paper_once(db, editor, refs):
    with pytest.raises(ValidationError, match="newspaper or channel"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "new_publication": ""})
    with pytest.raises(ValidationError, match="date it appeared"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "published_on": ""})
    first = svc.create_article(db, editor, MEDIA, COVERAGE)
    second = svc.create_article(db, editor, MEDIA, {**COVERAGE, "title": "Quest", "new_publication": "the hindu"})
    papers = db.query(Publication).all()
    assert len(papers) == 1 and papers[0].name == "The Hindu"
    assert db.get(Article, first.id).publication_id == db.get(Article, second.id).publication_id == papers[0].id


def test_links_must_be_https_and_dates_real(db, editor, refs):
    with pytest.raises(ValidationError, match="https://"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "source_url": "http://example.org/story"})
    with pytest.raises(ValidationError, match="day, month, year"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "published_on": "14/03/2026"})


def test_the_clipping_must_be_an_uploaded_pdf(db, editor, refs, tmp_path, monkeypatch):
    store = uploads.FolderStorage(tmp_path, "secret")
    monkeypatch.setattr(uploads, "storage", lambda: store)
    store.write("uploads/2026/12/a.pdf", b"%PDF-1.4 clipping", "application/pdf")
    store.write("uploads/2026/12/b.pdf", b"not a pdf", "application/pdf")
    item = svc.create_article(db, editor, MEDIA, {**COVERAGE, "clipping_key": "uploads/2026/12/a.pdf"})
    assert db.get(Article, item.id).clipping_key == "uploads/2026/12/a.pdf"
    with pytest.raises(ValidationError, match="PDF"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "clipping_key": "uploads/2026/12/b.pdf"})
    with pytest.raises(ValidationError, match="PDF"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "clipping_key": "https://example.org/x.pdf"})
    # saving again with the clipping it has keeps it
    svc.update_article(db, item, db.get(Article, item.id), editor, {**COVERAGE, "clipping_key": "uploads/2026/12/a.pdf"})
    assert db.get(Article, item.id).clipping_key == "uploads/2026/12/a.pdf"


def test_an_article_links_to_any_number_of_artists_art_forms_and_classes(db, editor, refs):
    item = svc.create_article(db, editor, UPDATES, UPDATE)
    first, second = make_class(db, editor, "Kathak Basics"), make_class(db, editor, "Odissi Basics")
    for cls in (first, second):
        svc.add_link(db, item, editor, "class", str(cls.id))
    svc.add_link(db, item, editor, "artist", str(refs["guru"]))
    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    db.get(DimCategory, refs["kathak"]).parent_id = root.id
    db.commit()
    svc.add_link(db, item, editor, "art_form", str(refs["kathak"]))
    with pytest.raises(ValidationError, match="already linked"):
        svc.add_link(db, item, editor, "class", str(first.id))
    shown = svc.links(db, item.id)
    assert [(s["kind"], s["title"]) for s in shown] == [("artist", "Guru Test"), ("art_form", "Kathak"),
                                                        ("class", "Kathak Basics"), ("class", "Odissi Basics")]
    svc.remove_link(db, item, editor, str(shown[-1]["id"]))
    assert db.query(ArticleLink).filter_by(article_item_id=item.id).count() == len(shown) - 1


def test_a_latest_update_takes_youtube_or_vimeo_videos_in_order(db, editor, refs):
    item = svc.create_article(db, editor, UPDATES, UPDATE)
    svc.add_video(db, item, editor, "Launch", "https://www.youtube.com/watch?v=abc")
    svc.add_video(db, item, editor, "Teaser", "https://vimeo.com/123")
    with pytest.raises(ValidationError, match="YouTube or Vimeo"):
        svc.add_video(db, item, editor, "Other", "https://example.org/v")
    assert [v.title for _, v, _ in svc.videos(db, item.id)] == ["Launch", "Teaser"]
    second = svc.videos(db, item.id)[1][1]
    svc.move_video(db, item, editor, second.id, "1")
    assert [v.title for _, v, _ in svc.videos(db, item.id)] == ["Teaser", "Launch"]


def test_editing_an_article_logs_the_change(db, editor, refs):
    item = svc.create_article(db, editor, UPDATES, UPDATE)
    svc.update_article(db, item, db.get(Article, item.id), editor, {**UPDATE, "title": "Renamed article"})
    change = db.query(ContentChange).filter_by(item_id=item.id).order_by(ContentChange.id.desc()).first()
    assert change.before_json["title"] == UPDATE["title"]
    assert change.after_json["title"] == "Renamed article"
