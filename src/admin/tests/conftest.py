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
