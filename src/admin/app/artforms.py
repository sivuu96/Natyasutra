"""Art forms and programmes: the two lists every class is filed under.

An art form (Kathak, Odissi...) is a dance category (dim_category, domain 'dance', inside the
top-level 'Dance' row) together with its public page: a collection of kind 'category' with the
page's text, pictures and publish state. The admin shows both as one thing, at /art-forms. A new
art form gets its page at once, Not live. Gurus are linked to art forms on their own page
(usr_contributor_categories); classes through their primary category.

A programme (Beginners, Master Class, Padam/Javeli...) is a dim_level row, as on the old site,
where each had its own listing page (tb_level.filename, kept as dim_level.slug). A class has one.

Hidden rows (is_active 0) stay in the database and on the classes that have them, but can't be
chosen for another class and are listed only on request. Beyond Dance topics stay in Settings > Lists;
music categories are under Music > Categories (app/musiccats.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app import items, richtext
from app.content import ValidationError, require_text
from app.models import (
    Account, Collection, Contributor, ContributorArea, DimCategory, DimLevel, Item, ItemCategory,
)
from app.web import audit

DOMAIN = "dance"
_slug_re = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    return _slug_re.sub("-", (text or "").lower()).strip("-")


# ---------- art forms ----------

@dataclass
class ArtFormRow:
    category: DimCategory
    page: Item | None
    classes: int
    live_classes: int
    workshops: int
    gurus: int


def dance_root(db: Session) -> DimCategory | None:
    """The top-level 'Dance' row every art form sits inside."""
    return db.execute(select(DimCategory).where(DimCategory.domain == DOMAIN, DimCategory.parent_id.is_(None))
                      .order_by(DimCategory.code != "dance-dance", DimCategory.id)).scalars().first()


def is_art_form(category: DimCategory | None) -> bool:
    return category is not None and category.domain == DOMAIN and category.parent_id is not None


def page_of(db: Session, category_id: int) -> Item | None:
    return db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                      .where(Collection.kind == "category", Collection.category_id == category_id,
                             Item.deleted_at.is_(None))).scalars().first()


def art_form_of_page(db: Session, item_id: int) -> DimCategory | None:
    """The art form whose page this item is, if it is one."""
    category_id = db.execute(select(Collection.category_id).where(
        Collection.item_id == item_id, Collection.kind == "category")).scalar()
    category = db.get(DimCategory, category_id) if category_id else None
    return category if is_art_form(category) else None


def art_form_page_ids(db: Session) -> list[int]:
    return list(db.execute(select(Collection.item_id).join(DimCategory, DimCategory.id == Collection.category_id)
                           .where(Collection.kind == "category", DimCategory.domain == DOMAIN,
                                  DimCategory.parent_id.is_not(None))).scalars())


def get_art_form(db: Session, category_id: int) -> DimCategory:
    category = db.get(DimCategory, category_id)
    if not is_art_form(category):
        raise LookupError(category_id)
    return category


def _class_counts(db: Session, category_ids: list[int]) -> dict[int, tuple[int, int, int]]:
    """category id -> (classes, live classes, workshops and webinars)."""
    rows = db.execute(
        select(ItemCategory.category_id,
               func.sum(case((Collection.format == "class", 1), else_=0)),
               func.sum(case(((Collection.format == "class") & (Item.status == "published"), 1), else_=0)),
               func.sum(case((Collection.format != "class", 1), else_=0)))
        .join(Item, Item.id == ItemCategory.item_id).join(Collection, Collection.item_id == Item.id)
        .where(ItemCategory.category_id.in_(category_ids or [0]), ItemCategory.is_primary.is_(True),
               Collection.kind == "programme", Item.deleted_at.is_(None), Item.status != "archived")
        .group_by(ItemCategory.category_id)).all()
    return {cid: (int(a or 0), int(b or 0), int(c or 0)) for cid, a, b, c in rows}


def art_forms(db: Session, hidden: bool = False) -> list[ArtFormRow]:
    """The art forms that can be chosen, or (hidden=True) the hidden ones."""
    cats = list(db.execute(select(DimCategory).where(
        DimCategory.domain == DOMAIN, DimCategory.parent_id.is_not(None), DimCategory.is_active.is_(not hidden))
        .order_by(DimCategory.sort_order, DimCategory.label)).scalars())
    ids = [c.id for c in cats]
    counts = _class_counts(db, ids)
    gurus = dict(db.execute(select(ContributorArea.main_category_id, func.count())
                            .join(Contributor, Contributor.id == ContributorArea.contributor_id)
                            .where(ContributorArea.main_category_id.in_(ids or [0]), Contributor.merged_into_id.is_(None))
                            .group_by(ContributorArea.main_category_id)).all())
    pages = {cid: item for item, cid in db.execute(
        select(Item, Collection.category_id).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "category", Collection.category_id.in_(ids or [0]), Item.deleted_at.is_(None)))}
    return [ArtFormRow(c, pages.get(c.id), *counts.get(c.id, (0, 0, 0)), gurus.get(c.id, 0)) for c in cats]


def hidden_count(db: Session, model) -> int:
    stmt = select(func.count()).select_from(model).where(model.is_active.is_(False))
    if model is DimCategory:
        stmt = stmt.where(DimCategory.domain == DOMAIN, DimCategory.parent_id.is_not(None))
    return db.execute(stmt).scalar_one()


def create_art_form(db: Session, actor: Account, name: str) -> DimCategory:
    name = require_text(name, "Name of the art form", 120)
    root = dance_root(db)
    if root is None:
        raise ValidationError("The top-level Dance list is missing. Add it under Settings > Lists first.")
    clash = db.execute(select(DimCategory).where(DimCategory.domain == DOMAIN,
                                                 func.lower(DimCategory.label) == name.lower())).scalars().first()
    if clash is not None:
        raise ValidationError(f"{clash.label} is already an art form"
                              + ("" if clash.is_active else " (hidden: show it again from its page)") + ".")
    base = f"dance-{slugify(name) or 'form'}"[:60]
    code, n = base, 2
    while db.execute(select(DimCategory.id).where(DimCategory.code == code)).first():
        code, n = f"{base[:56]}-{n}", n + 1
    order = db.execute(select(func.max(DimCategory.sort_order)).where(
        DimCategory.domain == DOMAIN, DimCategory.parent_id == root.id)).scalar() or 0
    category = DimCategory(code=code, domain=DOMAIN, parent_id=root.id, label=name,
                           sort_order=order + 1 if order else 0, is_active=True)
    db.add(category)
    db.flush()
    audit(db, actor, "artform.add", "dim_category", category.id, after={"label": name, "code": code})
    items.create_collection(db, actor, "category", name, category.id)  # commits
    return category


def make_page(db: Session, actor: Account, category: DimCategory) -> Item:
    if page_of(db, category.id) is not None:
        raise ValidationError("This art form already has a page.")
    return items.create_collection(db, actor, "category", category.label, category.id)


def save_art_form(db: Session, actor: Account, category: DimCategory, form) -> dict:
    """The Details tab: the name everywhere, the page's address and text, order and whether it can
    be chosen. The page's title follows the name."""
    from app.forms import Field, parse
    data = parse([Field("label", "Name", required=True, max=120),
                  Field("slug", "Web address", max=190),
                  Field("short_description", "Short description", "textarea", max=500),
                  Field("description", "Full description", "textarea", max=20000),
                  Field("meta_title", "Title for search engines", max=255),
                  Field("meta_description", "Description for search engines", "textarea", max=500),
                  Field("tags", "Tags", max=1000),
                  Field("sort_order", "Order in lists", "int", min=0, max=9999),
                  Field("is_active", "Can be chosen", "bool")], form)
    label = data["label"]
    clash = db.execute(select(DimCategory.id).where(
        DimCategory.domain == DOMAIN, func.lower(DimCategory.label) == label.lower(),
        DimCategory.id != category.id)).first()
    if clash:
        raise ValidationError("Another art form already has that name.")
    changed = {}
    for key in ("label", "sort_order", "is_active"):
        value = data[key] if key != "sort_order" else (data[key] or 0)
        if getattr(category, key) != value:
            changed[key] = (getattr(category, key), value)
            setattr(category, key, value)
    if changed:
        audit(db, actor, "artform.update", "dim_category", category.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    page = page_of(db, category.id)
    if page is not None:
        page_changes = {}
        slug = slugify(data["slug"] or "") or page.slug
        if slug != page.slug:
            if db.execute(select(Item.id).where(Item.kind == page.kind, Item.slug == slug, Item.id != page.id)).first():
                raise ValidationError("Another page already uses that web address. Choose a different one.")
            page_changes["slug"] = (page.slug, slug)
            page.slug = slug
        if page.title != label:
            page_changes["title"] = (page.title, label)
            page.title = label
        short = data["short_description"] or None
        if (page.short_description or None) != short:
            page_changes["short_description"] = (page.short_description, short)
            page.short_description = short
        for key in ("meta_title", "meta_description"):
            value = data[key] or None
            if (getattr(page, key) or None) != value:
                page_changes[key] = (getattr(page, key), value)
                setattr(page, key, value)
        if "tags" in form:  # the box is shown only with a page
            tag_change = items.set_tags(db, page, data["tags"])
            if tag_change:
                page_changes["tags"] = tag_change
        before, description = items.description_text(db, page.id), richtext.clean(data["description"])
        if before != description:
            items.set_description(db, page.id, description)
            page_changes["description"] = (richtext.plain(before), richtext.plain(description))
        if page_changes:
            page.updated_by = actor.id
            from app.content import log_change
            log_change(db, page, actor, page_changes)
        changed.update(page_changes)
    db.commit()
    return changed


def classes_of(db: Session, category_id: int, q: str = "", format: str = "", level_id: int | None = None,
               status: str = "") -> list[tuple[Item, Collection, DimLevel | None]]:
    """Every class, workshop and webinar filed under this art form, live ones first; narrowed by title,
    type (class, workshop, webinar), programme and status when asked."""
    where = [ItemCategory.category_id == category_id, ItemCategory.is_primary.is_(True),
             Collection.kind == "programme", Item.deleted_at.is_(None)]
    if q.strip():
        where.append(Item.title.like(f"%{q.strip()}%"))
    if format:
        where.append(Collection.format == format)
    if level_id:
        where.append(Collection.level_id == level_id)
    if status:
        where.append(Item.status == status)
    return list(db.execute(
        select(Item, Collection, DimLevel).join(Collection, Collection.item_id == Item.id)
        .join(ItemCategory, ItemCategory.item_id == Item.id).outerjoin(DimLevel, DimLevel.id == Collection.level_id)
        .where(*where)
        .order_by(Item.status == "archived", Item.status != "published", Item.title)).all())


def gurus_of(db: Session, category_id: int) -> list[tuple[Contributor, str | None]]:
    """The artists whose main art form this is, with their level (Veteran Guru...)."""
    return [tuple(r) for r in db.execute(
        select(Contributor, ContributorArea.guru_level)
        .join(ContributorArea, ContributorArea.contributor_id == Contributor.id)
        .where(ContributorArea.main_category_id == category_id, Contributor.merged_into_id.is_(None))
        .order_by(Contributor.display_name)).all()]


# ---------- programmes ----------

@dataclass
class ProgrammeRow:
    level: DimLevel
    classes: int
    live_classes: int


def programmes(db: Session, hidden: bool = False) -> list[ProgrammeRow]:
    levels = list(db.execute(select(DimLevel).where(DimLevel.is_active.is_(not hidden))
                             .order_by(DimLevel.sort_order, DimLevel.label)).scalars())
    counts = {lid: (int(n or 0), int(live or 0)) for lid, n, live in db.execute(
        select(Collection.level_id, func.count(), func.sum(case((Item.status == "published", 1), else_=0)))
        .join(Item, Item.id == Collection.item_id)
        .where(Collection.kind == "programme", Collection.level_id.in_([l.id for l in levels] or [0]),
               Item.deleted_at.is_(None), Item.status != "archived")
        .group_by(Collection.level_id)).all()}
    return [ProgrammeRow(level, *counts.get(level.id, (0, 0))) for level in levels]


def get_programme(db: Session, level_id: int) -> DimLevel:
    level = db.get(DimLevel, level_id)
    if level is None:
        raise LookupError(level_id)
    return level


def _programme_slug(db: Session, raw: str | None, level_id: int | None) -> str | None:
    slug = slugify(raw or "")[:120] or None
    if slug and db.execute(select(DimLevel.id).where(DimLevel.slug == slug, DimLevel.id != (level_id or 0))).first():
        raise ValidationError("Another programme already uses that web address. Choose a different one.")
    return slug


def create_programme(db: Session, actor: Account, name: str) -> DimLevel:
    name = require_text(name, "Name of the programme", 120)
    clash = db.execute(select(DimLevel).where(func.lower(DimLevel.label) == name.lower())).scalars().first()
    if clash is not None:
        raise ValidationError(f"{clash.label} is already a programme"
                              + ("" if clash.is_active else " (hidden: show it again from its page)") + ".")
    base = f"programme-{slugify(name) or 'new'}"[:60]
    code, n = base, 2
    while db.execute(select(DimLevel.id).where(DimLevel.code == code)).first():
        code, n = f"{base[:56]}-{n}", n + 1
    order = db.execute(select(func.max(DimLevel.sort_order))).scalar() or 0
    level = DimLevel(code=code, label=name, slug=_programme_slug(db, name, None), sort_order=order + 1,
                     is_active=True)
    db.add(level)
    db.flush()
    audit(db, actor, "programme.add", "dim_level", level.id, after={"label": name, "slug": level.slug})
    db.commit()
    return level


def save_programme(db: Session, actor: Account, level: DimLevel, form) -> dict:
    from app.forms import Field, parse
    data = parse([Field("label", "Name", required=True, max=120),
                  Field("slug", "Web address", max=120),
                  Field("description", "Description", "textarea", max=20000),
                  Field("meta_title", "Title for search engines", max=255),
                  Field("meta_description", "Description for search engines", "textarea", max=500),
                  Field("share_image_key", "Share picture", "picture", max=500),
                  Field("sort_order", "Order in lists", "int", min=0, max=9999),
                  Field("is_active", "Can be chosen", "bool")], form)
    if db.execute(select(DimLevel.id).where(func.lower(DimLevel.label) == data["label"].lower(),
                                            DimLevel.id != level.id)).first():
        raise ValidationError("Another programme already has that name.")
    data["slug"] = _programme_slug(db, data["slug"], level.id)
    data["sort_order"] = data["sort_order"] or 0
    data["description"] = richtext.clean(data["description"]) or None
    for key in ("meta_title", "meta_description", "share_image_key"):
        data[key] = data[key] or None
    changed = {k: (getattr(level, k), v) for k, v in data.items() if getattr(level, k) != v}
    for key, (_, value) in changed.items():
        setattr(level, key, value)
    if changed:
        audit(db, actor, "programme.update", "dim_level", level.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()
    return changed


def classes_in(db: Session, level_id: int) -> list[tuple[Item, Collection, DimCategory | None]]:
    rows = db.execute(
        select(Item, Collection).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "programme", Collection.level_id == level_id, Item.deleted_at.is_(None))
        .order_by(Item.status == "archived", Item.status != "published", Item.title)).all()
    forms = dict(db.execute(select(ItemCategory.item_id, DimCategory).join(
        DimCategory, DimCategory.id == ItemCategory.category_id).where(
        ItemCategory.item_id.in_([i.id for i, _ in rows] or [0]), ItemCategory.is_primary.is_(True))).all())
    return [(item, collection, forms.get(item.id)) for item, collection in rows]

