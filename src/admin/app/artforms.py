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

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import items, publishing, richtext
from app.content import ValidationError, require_text
from app.models import (
    Account, ArtFormQuote, Collection, Contributor, ContributorArea, DimCategory, DimLevel, Item, ItemCategory, LevelTag,
    Membership, Tag,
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
    live_classes: int  # classes, workshops and webinars on the site now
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


def programme_page(db: Session, level_id: int) -> Item | None:
    """A programme's page (twelfth review, 2026-12-12): a collection of kind 'category' with the
    programme as its level, holding its pictures and history, as an art form's page does. It is always
    on the site: a programme is shown or hidden with "Can be chosen", as before."""
    return db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                      .where(Collection.kind == "category", Collection.level_id == level_id,
                             Collection.category_id.is_(None), Item.deleted_at.is_(None))).scalars().first()


def ensure_programme_page(db: Session, actor: Account, level: DimLevel) -> Item:
    """The programme's page, made the first time it is needed (live, titled as the programme)."""
    from datetime import datetime
    page = programme_page(db, level.id)
    if page is None:
        page = items.create_item(db, actor, "collection", level.label, status="published")
        page.published_from = datetime.utcnow()
        db.add(Collection(item_id=page.id, kind="category", level_id=level.id))
        items.log_change(db, page, actor, {"title": (None, page.title)}, action="create")
        db.commit()
    return page


def programme_of_page(db: Session, item_id: int) -> DimLevel | None:
    level_id = db.execute(select(Collection.level_id).where(
        Collection.item_id == item_id, Collection.kind == "category", Collection.category_id.is_(None))).scalar()
    return db.get(DimLevel, level_id) if level_id else None


def page_ids(db: Session) -> list[int]:
    """Every art form's and programme's page: they are edited there, not under Collections."""
    return art_form_page_ids(db) + list(db.execute(select(Collection.item_id).where(
        Collection.kind == "category", Collection.category_id.is_(None), Collection.level_id.is_not(None))).scalars())


def art_form_page_ids(db: Session) -> list[int]:
    return list(db.execute(select(Collection.item_id).join(DimCategory, DimCategory.id == Collection.category_id)
                           .where(Collection.kind == "category", DimCategory.domain == DOMAIN,
                                  DimCategory.parent_id.is_not(None))).scalars())


def get_art_form(db: Session, category_id: int) -> DimCategory:
    category = db.get(DimCategory, category_id)
    if not is_art_form(category):
        raise LookupError(category_id)
    return category


def _class_counts(db: Session, category_ids: list[int]) -> dict[int, int]:
    """category id -> its live classes, workshops and webinars."""
    return {cid: int(n or 0) for cid, n in db.execute(
        select(ItemCategory.category_id, func.count())
        .join(Item, Item.id == ItemCategory.item_id).join(Collection, Collection.item_id == Item.id)
        .where(ItemCategory.category_id.in_(category_ids or [0]), ItemCategory.is_primary.is_(True),
               Collection.kind == "programme", publishing.live_where())
        .group_by(ItemCategory.category_id)).all()}


def art_forms(db: Session, hidden: bool = False) -> list[ArtFormRow]:
    """The art forms that can be chosen, or (hidden=True) the hidden ones."""
    cats = list(db.execute(select(DimCategory).where(
        DimCategory.domain == DOMAIN, DimCategory.parent_id.is_not(None), DimCategory.is_active.is_(not hidden))
        .order_by(DimCategory.sort_order, DimCategory.label)).scalars())
    ids = [c.id for c in cats]
    counts = _class_counts(db, ids)
    gurus = dict(db.execute(select(ContributorArea.main_category_id, func.count())
                            .join(Contributor, Contributor.id == ContributorArea.contributor_id)
                            .where(ContributorArea.main_category_id.in_(ids or [0]), Contributor.merged_into_id.is_(None),
                                   Contributor.deleted_at.is_(None))
                            .group_by(ContributorArea.main_category_id)).all())
    pages = {cid: item for item, cid in db.execute(
        select(Item, Collection.category_id).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "category", Collection.category_id.in_(ids or [0]), Item.deleted_at.is_(None)))}
    return [ArtFormRow(c, pages.get(c.id), counts.get(c.id, 0), gurus.get(c.id, 0)) for c in cats]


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
        if "share_image_key" in form:  # the page's Social share image, set in the box (ninth review)
            share_change = items.set_share_picture(db, page, actor, form.get("share_image_key"))
            if share_change:
                page_changes["share picture"] = share_change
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


def classes_of(db: Session, category_id: int, q: str = "", format: str = "",
               level_id: int | None = None) -> list[tuple[Item, Collection, DimLevel | None]]:
    """The live classes, workshops and webinars filed under this art form (as on the site); narrowed by
    title, type (class, workshop, webinar) and programme when asked. Live packs of its classes are listed
    too, marked Bundle (review, 2026-12-12)."""
    rows = _art_form_rows(db, category_id, q, format, level_id)
    if format in ("", "class"):
        found = _art_form_rows(db, category_id, "", "", level_id) if q.strip() or format else rows
        level_of = {i.id: lv for i, _, lv in found}
        for bundle, collection, members in _live_bundles_with(db, list(level_of)):
            if not q.strip() or q.strip().lower() in bundle.title.lower():
                rows.append((bundle, collection, next((level_of[m] for m in members if level_of.get(m)), None)))
        rows.sort(key=lambda r: r[0].title.lower())
    return rows


def _art_form_rows(db: Session, category_id: int, q: str, format: str, level_id: int | None) -> list[tuple]:
    where = [ItemCategory.category_id == category_id, ItemCategory.is_primary.is_(True),
             Collection.kind == "programme", publishing.live_where()]
    if q.strip():
        where.append(Item.title.like(f"%{q.strip()}%"))
    if format:
        where.append(Collection.format == format)
    if level_id:
        where.append(Collection.level_id == level_id)
    return [tuple(r) for r in db.execute(
        select(Item, Collection, DimLevel).join(Collection, Collection.item_id == Item.id)
        .join(ItemCategory, ItemCategory.item_id == Item.id).outerjoin(DimLevel, DimLevel.id == Collection.level_id)
        .where(*where).order_by(Item.title)).all()]


def _live_bundles_with(db: Session, class_ids: list[int]) -> list[tuple[Item, Collection, list[int]]]:
    """Live bundles (collections of classes with a price) that hold any of these classes, with which."""
    from app.classes import bundle_ids
    ids = bundle_ids(db)
    if not ids or not class_ids:
        return []
    held: dict[int, list[int]] = {}
    for bundle_id, class_id in db.execute(select(Membership.collection_item_id, Membership.item_id).where(
            Membership.collection_item_id.in_(ids), Membership.item_id.in_(class_ids))).all():
        held.setdefault(bundle_id, []).append(class_id)
    return [(item, collection, held[item.id]) for item, collection in db.execute(
        select(Item, Collection).join(Collection, Collection.item_id == Item.id)
        .where(Item.id.in_(list(held) or [0]), publishing.live_where())).all()]


def gurus_of(db: Session, category_id: int) -> list[tuple[Contributor, str | None]]:
    """The artists whose main art form this is, with their level (Veteran Guru...)."""
    return [tuple(r) for r in db.execute(
        select(Contributor, ContributorArea.guru_level)
        .join(ContributorArea, ContributorArea.contributor_id == Contributor.id)
        .where(ContributorArea.main_category_id == category_id, Contributor.merged_into_id.is_(None),
               Contributor.deleted_at.is_(None))
        .order_by(Contributor.display_name)).all()]


# ---------- quotes from its artists ----------
# On the art form's page, a quote and a picture change together, one artist after another (eighth review,
# 2026-12-10). Each artist whose main art form it is can have one quote here; those without one are not
# in it. The picture is one set for this art form, or else the artist's profile photo.

def quotes_of(db: Session, category_id: int) -> dict[int, ArtFormQuote]:
    """artist id -> their quote on this art form's page."""
    return {q.contributor_id: q for q in db.execute(
        select(ArtFormQuote).where(ArtFormQuote.category_id == category_id)).scalars()}


def shown_quotes(db: Session, category_id: int) -> list[tuple[ArtFormQuote, Contributor]]:
    """The quotes the page shows, in their order: artists whose main art form it is, not deleted."""
    return [tuple(r) for r in db.execute(
        select(ArtFormQuote, Contributor).join(Contributor, Contributor.id == ArtFormQuote.contributor_id)
        .join(ContributorArea, (ContributorArea.contributor_id == Contributor.id)
              & (ContributorArea.main_category_id == category_id))
        .where(ArtFormQuote.category_id == category_id, Contributor.merged_into_id.is_(None),
               Contributor.deleted_at.is_(None))
        .order_by(ArtFormQuote.display_order, Contributor.display_name)).all()]


def save_quote(db: Session, actor: Account, category: DimCategory, contributor_id: int | None, form) -> bool:
    """Set, change or (empty quote) take off an artist's quote on this art form's page. True if it changed."""
    from app.uploads import picture_value
    if contributor_id not in {g.id for g, _ in gurus_of(db, category.id)}:
        raise ValidationError(f"Only an artist whose main art form is {category.label} can be quoted on its page.")
    quote = " ".join(require_text(form.get("quote"), "Quote", 1000, required=False).split())
    picture = picture_value(form.get("picture"), "The picture")
    row = db.get(ArtFormQuote, (category.id, contributor_id))
    if "display_order" in form:
        raw_order = (form.get("display_order") or "").strip() or "0"
        if not raw_order.isdigit() or int(raw_order) > 999:
            raise ValidationError("The order must be a whole number from 0 to 999.")
        order = int(raw_order)
    elif row is not None:
        order = row.display_order
    else:  # a new quote goes last (its order is changed with the arrows on the Quotes tab)
        order = min(999, (db.execute(select(func.max(ArtFormQuote.display_order))
                                     .where(ArtFormQuote.category_id == category.id)).scalar() or 0) + 1)
    before = {"quote": row.quote_text, "picture": row.picture_key, "order": row.display_order} if row else None
    if not quote:
        if row is None:
            return False
        db.delete(row)
        after = None
    else:
        if row is None:
            row = ArtFormQuote(category_id=category.id, contributor_id=contributor_id)
            db.add(row)
        row.quote_text, row.picture_key, row.display_order, row.updated_by = quote, picture, order, actor.id
        after = {"quote": quote, "picture": picture, "order": order}
    if before == after:
        db.rollback()
        return False
    audit(db, actor, "art_form.quote", "category", category.id, before={"artist": contributor_id, **(before or {})},
          after={"artist": contributor_id, **(after or {})})
    db.commit()
    return True


def move_quote(db: Session, actor: Account, category: DimCategory, contributor_id: int, direction: str) -> bool:
    """Move an artist's quote one place up or down on the page. The quotes are numbered 1, 2, 3... again."""
    shown = [q for q, _ in shown_quotes(db, category.id)]
    at = next((i for i, q in enumerate(shown) if q.contributor_id == contributor_id), None)
    if at is None:
        raise ValidationError("That artist has no quote on this page.")
    to = at - 1 if direction == "up" else at + 1 if direction == "down" else at
    if to == at or not 0 <= to < len(shown):
        return False
    shown[at], shown[to] = shown[to], shown[at]
    for n, q in enumerate(shown, start=1):
        q.display_order = n
    audit(db, actor, "art_form.quote_move", "category", category.id, after={"artist": contributor_id, "direction": direction})
    db.commit()
    return True


# ---------- programmes ----------

@dataclass
class ProgrammeRow:
    level: DimLevel
    live_classes: int  # on the site now


def programmes(db: Session, hidden: bool = False) -> list[ProgrammeRow]:
    levels = list(db.execute(select(DimLevel).where(DimLevel.is_active.is_(not hidden))
                             .order_by(DimLevel.sort_order, DimLevel.label)).scalars())
    counts = {lid: int(n or 0) for lid, n in db.execute(
        select(Collection.level_id, func.count()).join(Item, Item.id == Collection.item_id)
        .where(Collection.kind == "programme", Collection.level_id.in_([l.id for l in levels] or [0]),
               publishing.live_where())
        .group_by(Collection.level_id)).all()}
    return [ProgrammeRow(level, counts.get(level.id, 0)) for level in levels]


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
                  Field("tags", "Tags", max=1000),
                  Field("sort_order", "Order in lists", "int", min=0, max=9999),
                  Field("is_active", "Can be chosen", "bool")], form)
    tags = data.pop("tags")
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
    if "tags" in form:
        tag_change = set_programme_tags(db, level, tags)
        if tag_change:
            changed["tags"] = tag_change
    if changed:
        audit(db, actor, "programme.update", "dim_level", level.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
        page = programme_page(db, level.id)
        if page is not None:  # its History tab, and the page's title follows the name
            if page.title != level.label:
                page.title = level.label
            items.log_change(db, page, actor, changed)
    db.commit()
    return changed


def programme_tags(db: Session, level_id: int) -> str:
    """A programme's tags as typed in its Tags box."""
    return ", ".join(db.execute(select(Tag.label).join(LevelTag, LevelTag.tag_id == Tag.id)
                                .where(LevelTag.level_id == level_id).order_by(Tag.label)).scalars())


def set_programme_tags(db: Session, level: DimLevel, typed: str | None) -> tuple[str, str] | None:
    """Give the programme the tags typed. Returns (before, after) if they changed."""
    before = programme_tags(db, level.id)
    wanted = items.typed_tags(typed)
    if sorted(wanted) == sorted(t for t in before.split(", ") if t):
        return None
    db.execute(delete(LevelTag).where(LevelTag.level_id == level.id))
    for label in wanted:
        db.add(LevelTag(level_id=level.id, tag_id=items.tag_named(db, label).id))
    db.flush()
    return before, ", ".join(sorted(wanted))


def classes_in(db: Session, level_id: int) -> list[tuple[Item, Collection, DimCategory | None]]:
    """The programme's live classes, workshops and webinars (as on the site), with their art form."""
    rows = [tuple(r) for r in db.execute(
        select(Item, Collection).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "programme", Collection.level_id == level_id, publishing.live_where())
        .order_by(Item.title)).all()]
    forms = dict(db.execute(select(ItemCategory.item_id, DimCategory).join(
        DimCategory, DimCategory.id == ItemCategory.category_id).where(
        ItemCategory.item_id.in_([i.id for i, _ in rows] or [0]), ItemCategory.is_primary.is_(True))).all())
    found = [(item, collection, forms.get(item.id)) for item, collection in rows]
    for bundle, collection, members in _live_bundles_with(db, [i.id for i, _ in rows]):  # marked Bundle
        found.append((bundle, collection, next((forms[m] for m in members if forms.get(m)), None)))
    return sorted(found, key=lambda r: r[0].title.lower())

