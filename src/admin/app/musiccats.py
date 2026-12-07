"""Music categories (2026-12-07): the sub-menu under Music, as Art forms is under Dance classes.

The old site's music categories are one tree that mixes kinds: styles (Classical, Folk, Traditional),
instruments under Classical (Veena Recital, Flute Recital, Violin Recital, Mrudangam, Ghatam, Vocal),
languages under Language (Malayalam, Hindi, Tamil, Sanskrit) and Composer. They are kept as one tree,
grouped, so nothing is lost: a category is a dim_category row of domain 'music', with at most one
level of groups (parent_id). Albums are filed under them on their Categories tab (cnt_item_category);
an album can be in several.

Each category was a page of the old site (tb_music_category.filename), so it keeps its web address
(slug) and has search-engine text and a share picture. Hidden ones (is_active 0) stay on the albums
that have them but can't be chosen for others.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.artforms import slugify
from app.content import ValidationError, require_text
from app.models import Account, Collection, DimCategory, Item, ItemCategory
from app.web import audit

DOMAIN = "music"


@dataclass
class CategoryRow:
    category: DimCategory
    albums: int
    live_albums: int
    children: list["CategoryRow"] = field(default_factory=list)


def _album_counts(db: Session) -> dict[int, tuple[int, int]]:
    rows = db.execute(
        select(ItemCategory.category_id, func.count(),
               func.sum(case((Item.status == "published", 1), else_=0)))
        .join(Item, Item.id == ItemCategory.item_id).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "album", Item.deleted_at.is_(None))
        .group_by(ItemCategory.category_id)).all()
    return {cid: (total, int(live or 0)) for cid, total, live in rows}


def tree(db: Session, hidden: bool = False) -> list[CategoryRow]:
    """The groups in order, each with the categories inside it."""
    stmt = select(DimCategory).where(DimCategory.domain == DOMAIN)
    if not hidden:
        stmt = stmt.where(DimCategory.is_active.is_(True))
    cats = list(db.execute(stmt.order_by(DimCategory.sort_order, DimCategory.id)).scalars())
    counts = _album_counts(db)
    rows = {c.id: CategoryRow(c, *counts.get(c.id, (0, 0))) for c in cats}
    top = []
    for c in cats:
        if c.parent_id in rows:
            rows[c.parent_id].children.append(rows[c.id])
        else:
            top.append(rows[c.id])
    return top


def hidden_count(db: Session) -> int:
    return db.execute(select(func.count()).select_from(DimCategory).where(
        DimCategory.domain == DOMAIN, DimCategory.is_active.is_(False))).scalar_one()


def get(db: Session, category_id: int) -> DimCategory:
    category = db.get(DimCategory, category_id)
    if category is None or category.domain != DOMAIN:
        raise LookupError(category_id)
    return category


def groups(db: Session, exclude: int | None = None) -> list[DimCategory]:
    """The categories another can sit inside: the top-level ones."""
    return list(db.execute(select(DimCategory).where(
        DimCategory.domain == DOMAIN, DimCategory.parent_id.is_(None), DimCategory.id != (exclude or 0))
        .order_by(DimCategory.sort_order, DimCategory.id)).scalars())


def _parent(db: Session, raw, category: DimCategory | None) -> int | None:
    try:
        parent_id = int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        raise ValidationError("Please choose the group from the list.")
    if parent_id is None:
        return None
    parent = db.get(DimCategory, parent_id)
    if parent is None or parent.domain != DOMAIN or parent.parent_id is not None:
        raise ValidationError("Please choose the group from the list.")
    if category is not None:
        if parent.id == category.id:
            raise ValidationError("A category can't be inside itself.")
        if db.execute(select(DimCategory.id).where(DimCategory.parent_id == category.id)).first():
            raise ValidationError("This category has categories inside it, so it can't go inside another. "
                                  "Move those out first.")
    return parent_id


def _slug(db: Session, raw: str | None, category_id: int | None) -> str | None:
    slug = slugify(raw or "")[:120] or None
    if slug and db.execute(select(DimCategory.id).where(
            DimCategory.domain == DOMAIN, DimCategory.slug == slug, DimCategory.id != (category_id or 0))).first():
        raise ValidationError("Another music category already uses that web address. Choose a different one.")
    return slug


def create(db: Session, actor: Account, name: str, parent_raw=None) -> DimCategory:
    name = require_text(name, "Name of the category", 120)
    parent_id = _parent(db, parent_raw, None)
    clash = db.execute(select(DimCategory).where(
        DimCategory.domain == DOMAIN, func.lower(DimCategory.label) == name.lower(),
        DimCategory.parent_id.is_(None) if parent_id is None else DimCategory.parent_id == parent_id)).scalars().first()
    if clash is not None:
        raise ValidationError(f"{clash.label} is already there" + ("" if clash.is_active else
                                                                    " (hidden: show it again from its page)") + ".")
    base = f"music-{slugify(name) or 'new'}"[:60]
    code, n = base, 2
    while db.execute(select(DimCategory.id).where(DimCategory.code == code)).first():
        code, n = f"{base[:56]}-{n}", n + 1
    order = db.execute(select(func.max(DimCategory.sort_order)).where(DimCategory.domain == DOMAIN)).scalar() or 0
    category = DimCategory(code=code, domain=DOMAIN, parent_id=parent_id, label=name, sort_order=order + 1,
                           slug=_slug(db, name, None), is_active=True)
    db.add(category)
    db.flush()
    audit(db, actor, "musiccategory.add", "dim_category", category.id,
          after={"label": name, "parent_id": parent_id, "slug": category.slug})
    db.commit()
    return category


def save(db: Session, actor: Account, category: DimCategory, form) -> dict:
    from app.forms import Field, parse
    data = parse([Field("label", "Name", required=True, max=120),
                  Field("slug", "Web address", max=120),
                  Field("description", "Description", "textarea", max=500),
                  Field("meta_title", "Title for search engines", max=255),
                  Field("meta_description", "Description for search engines", "textarea", max=500),
                  Field("share_image_key", "Share picture", max=500),
                  Field("sort_order", "Order in lists", "int", min=0, max=9999),
                  Field("is_active", "Can be chosen", "bool")], form)
    data["parent_id"] = _parent(db, form.get("parent_id"), category)
    if db.execute(select(DimCategory.id).where(
            DimCategory.domain == DOMAIN, func.lower(DimCategory.label) == data["label"].lower(),
            DimCategory.id != category.id,
            DimCategory.parent_id.is_(None) if data["parent_id"] is None
            else DimCategory.parent_id == data["parent_id"])).first():
        raise ValidationError("Another category in the same group already has that name.")
    data["slug"] = _slug(db, data["slug"], category.id)
    data["sort_order"] = data["sort_order"] or 0
    for key in ("description", "meta_title", "meta_description", "share_image_key"):
        data[key] = data[key] or None
    if data["share_image_key"] and not data["share_image_key"].startswith(("https://", "http://")):
        raise ValidationError("The share picture must be a link starting with https://.")
    changed = {k: (getattr(category, k), v) for k, v in data.items() if getattr(category, k) != v}
    for key, (_, value) in changed.items():
        setattr(category, key, value)
    if changed:
        audit(db, actor, "musiccategory.update", "dim_category", category.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()
    return changed


def albums_in(db: Session, category_id: int) -> list[Item]:
    return list(db.execute(
        select(Item).join(Collection, Collection.item_id == Item.id)
        .join(ItemCategory, ItemCategory.item_id == Item.id)
        .where(Collection.kind == "album", ItemCategory.category_id == category_id, Item.deleted_at.is_(None))
        .order_by(Item.status == "archived", Item.status != "published", Item.title)).scalars())


def children_of(db: Session, category_id: int) -> list[DimCategory]:
    return list(db.execute(select(DimCategory).where(DimCategory.parent_id == category_id)
                           .order_by(DimCategory.sort_order, DimCategory.id)).scalars())
