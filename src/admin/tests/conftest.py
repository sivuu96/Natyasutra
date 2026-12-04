"""Test setup: an in-memory SQLite database, so no MySQL server is needed to run the tests.

The app code uses only SQLAlchemy and generic column types, so the same logic runs on
MySQL in production. The DDL itself is checked separately (db/tests).
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-for-tests-only")
os.environ.setdefault("APP_ENV", "development")

import pytest  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import mailer  # noqa: E402
from app.db import engine  # noqa: E402
from app.models import Account, AccountRole, Base, Item  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    mailer._outbox.clear()
    yield


@pytest.fixture
def db():
    with Session(engine, expire_on_commit=False) as session:
        yield session


def make_account(db: Session, email: str, role: str | None, status: str = "active") -> Account:
    account = Account(email=email, status=status)
    db.add(account)
    db.flush()
    if role:
        db.add(AccountRole(account_id=account.id, role=role))
    db.commit()
    return account


def make_item(db: Session, title: str = "Beginners Lessons", status: str = "draft") -> Item:
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status=status,
                visibility="hidden")
    db.add(item)
    db.commit()
    return item


def seed_reference(db: Session) -> dict:
    """Reference rows every class and article needs. Returns the ids the tests use."""
    from app.models import (
        Contributor, DimArticleType, DimCategory, DimLevel, DimRole, DimSectionType,
    )
    primary = DimRole(code="primary", label="Primary guru")
    co = DimRole(code="co_teacher", label="Co-teacher")
    description = DimSectionType(code="description", label="Description")
    latest = DimArticleType(code="latest_update", label="Latest Updates")
    media = DimArticleType(code="media", label="Media")
    level = DimLevel(code="beginner", label="Beginner")
    kathak = DimCategory(code="dance-kathak", domain="dance", label="Kathak")
    guru = Contributor(contributor_type="guru", display_name="Guru Test", status="active")
    db.add_all([primary, co, description, latest, media, level, kathak, guru])
    db.commit()
    return {"primary": primary.id, "description": description.id, "latest": latest.id,
            "media": media.id, "level": level.id, "kathak": kathak.id, "guru": guru.id}


@pytest.fixture
def refs(db):
    return seed_reference(db)


def make_video(db: Session, title: str, status: str = "published") -> Item:
    from app.models import Media
    item = Item(kind="media", slug=title.lower().replace(" ", "-") + "-" + str(abs(hash(title)) % 10**6),
                title=title, status=status, visibility="public")
    db.add(item)
    db.flush()
    db.add(Media(item_id=item.id, media_type="video", source="vimeo", external_ref="https://player.vimeo.com/video/1"))
    db.commit()
    return item


def make_class(db: Session, actor: Account, title: str = "Kathak Beginners") -> Item:
    from app.models import Collection
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status="draft",
                visibility="hidden", created_by=actor.id)
    db.add(item)
    db.flush()
    db.add(Collection(item_id=item.id, kind="programme"))
    db.commit()
    return item
