"""The page composer's seed (000_11_seed.sql and 058_page_composer.sql) loaded through the ORM, for tests on SQLite.

Shared by the site API's tests and the admin's: both then work on the very zones, blocks, slots, templates,
placements and fills a migrated site has. The rows are read from the schema files (seed_sql.seed_state), so the
seed is not copied anywhere. 058 makes some rows with INSERT ... SELECT, which seed_state does not run; those
(added site pages, fixed-page templates, mudras) are read with the patterns below.

Needs src/admin on the path (app.models) and src/db (this folder).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, SmallInteger
from sqlalchemy.orm import Session

from app import models as m
from migrate import DDL_DIR
from seed_sql import seed_state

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
