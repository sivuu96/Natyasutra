"""Test setup: an in-memory SQLite database holding the real composer seed.

The zones, blocks, slots, variants, page templates, placements and fills are read from the schema files
(000_11_seed.sql and 058_page_composer.sql) and saved through the ORM, so the tests compose the very pages a
migrated site has. Content (classes, gurus, reviews) is made per test with the helpers below.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from decimal import Decimal

# Always the in-memory database, whatever the shell has set (see admin/tests/conftest.py for why).
os.environ["SITE_API_DATABASE_URL"] = "sqlite://"
os.environ["SITE_API_MEDIA_BASE_URL"] = "https://media.test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, SmallInteger  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import models as m  # noqa: E402
from migrate import DDL_DIR  # noqa: E402
from seed_sql import seed_state  # noqa: E402
from site_api import main  # noqa: E402
from site_api.db import engine  # noqa: E402

NOW = datetime(2026, 12, 17, 10, 0)
SEED_FILES = ("000_11_seed.sql", "058_page_composer.sql")
TABLES = ("dim_class_area", "dim_contributor_role", "dim_article_type", "dim_section_type", "dim_track_type",
          "dim_experience", "dim_learning_state", "cnt_site_page", "cms_zone", "cms_layout", "cms_block",
          "cms_block_slot", "cms_block_variant", "cms_cta_style", "dim_mudra_group", "cms_page_template",
          "cms_placement", "cms_slot_fill")
FIXED_TEMPLATE = re.compile(r"INSERT INTO cms_page_template \(id, code, name, site_page_id\)\s*SELECT (\d+), "
                            r"'(\w+)', '([^']*)', id FROM cnt_site_page WHERE path = '([^']*)'")
ADDED_PAGE = re.compile(r"INSERT INTO cnt_site_page \(path, name, sort_order\)\s*SELECT '([^']*)', '([^']*)', (\d+)")
MUDRA = re.compile(r"SELECT '([a-z]+)' AS slug, '([a-z\-]+)' AS grp, (NULL|'(?:[^']|'')*') AS meaning, (\d+) AS n")

MODELS = {mapper.class_.__tablename__: mapper.class_ for mapper in m.Base.registry.mappers}


def _value(column, raw):
    if raw is None:
        return None
    t = column.type
    if isinstance(t, JSON):
        return json.loads(raw)
    if isinstance(t, Boolean):
        return raw == "1"
    if isinstance(t, (Integer, SmallInteger)) or getattr(t, "python_type", None) is int:
        return int(raw)
    if isinstance(t, Numeric):
        return Decimal(raw)
    if isinstance(t, DateTime):
        return datetime.fromisoformat(raw)
    if isinstance(t, Date):
        return date.fromisoformat(raw)
    try:
        if t.python_type is int:
            return int(raw)
    except NotImplementedError:
        pass
    return raw


def load_seed(db: Session) -> None:
    state = seed_state(*SEED_FILES)
    sql = (DDL_DIR / "058_page_composer.sql").read_text(encoding="utf-8")
    for table in TABLES:
        model = MODELS[table]
        columns = model.__table__.columns
        for row in state.get(table, []):
            db.add(model(**{k: _value(columns[k], v) for k, v in row.items() if k in columns}))
        if table == "cnt_site_page":
            db.flush()
            have = {p.path for p in db.query(m.SitePage)}
            for path, name, order in ADDED_PAGE.findall(sql):
                if path not in have:
                    db.add(m.SitePage(path=path, name=name, sort_order=int(order)))
            db.flush()
        if table == "cms_page_template":
            db.flush()
            pages = {p.path: p.id for p in db.query(m.SitePage)}
            for tid, code, name, path in FIXED_TEMPLATE.findall(sql):
                db.add(m.CmsPageTemplate(id=int(tid), code=code, name=name, site_page_id=pages[path]))
        db.flush()
    db.commit()


@pytest.fixture(autouse=True)
def fresh_database():
    m.Base.metadata.drop_all(engine())
    m.Base.metadata.create_all(engine())
    with Session(engine()) as db:
        load_seed(db)
    main.app.dependency_overrides[main.get_now] = lambda: NOW
    yield
    main.app.dependency_overrides.clear()


@pytest.fixture
def db():
    with Session(engine(), expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client():
    return TestClient(main.app)


# ---------------------------------------------------------------------------------------------------------------
# Content helpers
# ---------------------------------------------------------------------------------------------------------------

def mudras_from_seed(db: Session, publish: bool = True) -> None:
    """The 52 seeded mudras, as cnt_item and cnt_mudra rows (058 makes cnt_mudra with INSERT ... SELECT)."""
    sql = (DDL_DIR / "058_page_composer.sql").read_text(encoding="utf-8")
    groups = {g.code: g.id for g in db.query(m.DimMudraGroup)}
    for slug, grp, meaning, n in MUDRA.findall(sql):
        item = m.Item(kind="mudra", slug=slug, title=slug.capitalize(), status="published" if publish else "draft",
                      visibility="public")
        db.add(item)
        db.flush()
        db.add(m.Mudra(item_id=item.id, group_id=groups[grp], display_order=int(n),
                       meaning=None if meaning == "NULL" else meaning[1:-1].replace("''", "'")))
    db.commit()


def category(db: Session, code: str, label: str, domain: str = "dance", with_page: bool = True) -> m.DimCategory:
    """A dance form (art form): a category inside the Dance root, with its page."""
    root = db.query(m.DimCategory).filter_by(domain=domain, parent_id=None).first()
    if root is None:
        root = m.DimCategory(code=f"{domain}-{domain}", domain=domain, label=domain.capitalize())
        db.add(root)
        db.flush()
    c = m.DimCategory(code=code, domain=domain, parent_id=root.id, label=label)
    db.add(c)
    db.flush()
    if with_page:
        page = m.Item(kind="collection", slug=code, title=label, status="published", visibility="public",
                      short_description=f"All about {label}")
        db.add(page)
        db.flush()
        db.add(m.Collection(item_id=page.id, kind="category", category_id=c.id))
    db.commit()
    return c


def guru(db: Session, name: str, form: m.DimCategory | None = None, live: bool = True) -> m.Contributor:
    c = m.Contributor(contributor_type="guru", display_name=name, profile_status="published" if live else "draft")
    db.add(c)
    db.flush()
    db.add(m.ContributorProfile(contributor_id=c.id, short_bio=f"{name} teaches.", biography="<p>Long life.</p>",
                                profile_image_key=f"uploads/2026/12/{c.id}.webp"))
    if form is not None:
        db.add(m.ContributorCategory(contributor_id=c.id, category_id=form.id))
    db.commit()
    return c


def picture(db: Session, item: m.Item, role: str = "cover", key: str | None = None) -> m.Item:
    pic = m.Item(kind="media", slug=f"pic-{item.slug}-{role}", title=f"{item.title} {role}", status="published")
    db.add(pic)
    db.flush()
    db.add(m.Media(item_id=pic.id, media_type="photo", source="upload",
                   storage_key=key or f"uploads/2026/12/{item.slug}-{role}.webp"))
    db.add(m.ItemMedia(item_id=item.id, media_id=pic.id, role=role))
    db.commit()
    return pic


def a_class(db: Session, slug: str, form: m.DimCategory | None = None, teacher: m.Contributor | None = None,
            status: str = "published", fmt: str = "class", price: float | None = 2499, views: int = 0,
            starts_at: datetime | None = None, area: str = "dance") -> m.Item:
    item = m.Item(kind="collection", slug=slug, title=slug.replace("-", " ").title(), status=status,
                  visibility="public", short_description=f"Learn {slug}")
    db.add(item)
    db.flush()
    area_id = db.query(m.DimClassArea).filter_by(code=area).one().id
    db.add(m.Collection(item_id=item.id, kind="programme", format=fmt, area_id=area_id, starts_at=starts_at,
                        category_id=form.id if form else None))
    if form is not None:
        db.add(m.ItemCategory(item_id=item.id, category_id=form.id, is_primary=True))
    if teacher is not None:
        db.add(m.ItemContributor(item_id=item.id, contributor_id=teacher.id, role_id=1))
    if price is not None:
        db.add(m.Price(item_id=item.id, access_model="free" if price == 0 else "purchase", price_inr=price,
                       valid_from=datetime(2026, 1, 1)))
    db.add(m.ItemStats(item_id=item.id, views_30d=views))
    db.commit()
    return item


def review(db: Session, item: m.Item, rating: int = 5, text: str | None = "Wonderful teacher.",
           status: str = "approved", email: str | None = None) -> m.RatingReview:
    account = m.Account(email=email or f"learner{db.query(m.Account).count() + 1}@example.com", status="active")
    db.add(account)
    db.flush()
    db.add(m.Profile(account_id=account.id, full_name="Asha Rao"))
    r = m.RatingReview(item_id=item.id, account_id=account.id, rating=rating, review_text=text,
                       moderation_status=status)
    db.add(r)
    db.commit()
    return r


def blocks(body: dict, slug: str) -> list[dict]:
    return [b for b in body["blocks"] if b["block_slug"] == slug]


def block(body: dict, slug: str) -> dict:
    found = blocks(body, slug)
    assert len(found) == 1, f"{slug}: {len(found)} blocks in {[b['block_slug'] for b in body['blocks']]}"
    return found[0]


def compose(client: TestClient, path: str, **params) -> dict:
    r = client.get("/api/compose", params={"path": path, **params})
    assert r.status_code == 200, r.text
    return r.json()
