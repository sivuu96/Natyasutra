import pytest

from app import articles as svc
from app.content import ValidationError
from app.models import Article, ContentChange
from tests.conftest import make_account

BASE = {"title": "NatyaSutra launches intermediate classes", "short_description": "New level.",
        "body": "First paragraph.\n\nSecond paragraph.", "status": "published", "visibility": "public",
        "article_type": "latest_update", "source_name": "", "source_url": "", "published_on": "2026-03-14",
        "related_class_id": ""}


@pytest.fixture
def editor(db, refs):
    return make_account(db, "anitha@invis.in", "admin")


def test_a_latest_update_needs_no_source_and_saving_never_publishes(db, editor, refs):
    item = svc.create_article(db, editor, BASE)  # BASE still says published: it is ignored
    assert item.kind == "article" and item.status == "draft"
    assert db.get(Article, item.id).source_name is None


def test_media_coverage_needs_a_source_name(db, editor, refs):
    with pytest.raises(ValidationError, match="say where it was published"):
        svc.create_article(db, editor, {**BASE, "article_type": "media", "source_name": ""})


def test_links_must_be_https(db, editor, refs):
    with pytest.raises(ValidationError, match="https://"):
        svc.create_article(db, editor, {**BASE, "source_url": "http://example.org/story"})


def test_dates_must_be_real_dates(db, editor, refs):
    with pytest.raises(ValidationError, match="day, month, year"):
        svc.create_article(db, editor, {**BASE, "published_on": "14/03/2026"})


def test_editing_an_article_logs_the_change(db, editor, refs):
    item = svc.create_article(db, editor, BASE)
    article = db.get(Article, item.id)
    svc.update_article(db, item, article, editor, {**BASE, "title": "Renamed article"})
    change = db.query(ContentChange).filter_by(item_id=item.id).order_by(ContentChange.id.desc()).first()
    assert change.before_json["title"] == BASE["title"]
    assert change.after_json["title"] == "Renamed article"
