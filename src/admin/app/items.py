"""What every catalogue item shares, whatever its kind: details, description, images, credits,
categories, tags, search-engine fields, members (for collections) and where it is used.

Classes (app/classes.py) and articles (app/articles.py) keep their own rules, and use these
helpers for the parts they share with everything else.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.content import STATUS_LABELS, VISIBILITY_LABELS, ValidationError, log_change, require_choice, require_text
from app.models import (
    Account, Article, Collection, ContentSection, Contributor, CouponItem, DimCategory, DimLanguage,
    DimRole, DimSectionType, Entitlement, Item, ItemCategory, ItemContributor, ItemMedia, ItemTag, Media,
    Membership, OrderItem, Payout, Product, RatingReview, Tag,
)


@dataclass
class CollectionType:
    kind: str
    label: str
    plural: str
    path: str
    member_types: tuple[str, ...] | None   # media types allowed as members; None means any item
    member_noun: str
    priced: bool = False
    dates_label: str | None = None        # "Release window", "Event dates"
    category_domain: str | None = None
    default_role: str | None = None
    can_create: bool = True
    intro: str = ""
    tabs: list[str] = field(default_factory=list)


COLLECTION_TYPES: dict[str, CollectionType] = {
    "album": CollectionType("album", "Music album", "Music albums", "/music", ("track", "audio"), "track",
                            priced=True, dates_label="Release window", category_domain="music",
                            default_role="artist", intro="Albums with their tracks, artists and prices."),
    "gallery": CollectionType("gallery", "Gallery", "Galleries", "/galleries", ("photo", "video"),
                              "photo or video", dates_label="Event dates", category_domain="dance",
                              intro="Picture and video galleries from performances and events."),
    "project": CollectionType("project", "Project", "Projects", "/collections", None, "item",
                              intro="Productions, such as Gita Govindam. Artist fees are paid as payouts."),
    "collection": CollectionType("collection", "Collection", "Collections", "/collections", None, "item",
                                 intro="Hand-picked groups of classes or other content."),
    "category": CollectionType("category", "Dance form page", "Dance form pages", "/collections", None, "item",
                               category_domain="dance", intro="The page for a dance form, with its images and text."),
    "playlist": CollectionType("playlist", "Customer playlist", "Customer playlists", "/collections",
                               ("track", "audio"), "track", can_create=False,
                               intro="Playlists customers made for themselves. Shown here to look at only."),
}
for _t in COLLECTION_TYPES.values():
    _t.tabs = ["details", "members", "images", "people", "categories"] + (["pricing", "sales"] if _t.priced else []) \
        + ["more", "history"]

KIND_PATHS = {"article": "/articles", "media": "/media", "product": "/products"}


def collection_kind(db: Session, item_id: int) -> str | None:
    return db.execute(select(Collection.kind).where(Collection.item_id == item_id)).scalar()


def item_url(db: Session, item: Item) -> str:
    if item.kind == "collection":
        kind = collection_kind(db, item.id)
        if kind == "programme":
            return f"/classes/{item.id}"
        ctype = COLLECTION_TYPES.get(kind)
        return f"{ctype.path if ctype else '/collections'}/{item.id}"
    return f"{KIND_PATHS.get(item.kind, '/media')}/{item.id}"


def item_urls(db: Session, items: list[Item]) -> dict[int, str]:
    """item_url for many items, with one query for the collection kinds."""
    ids = [i.id for i in items if i.kind == "collection"]
    kinds = dict(db.execute(select(Collection.item_id, Collection.kind).where(Collection.item_id.in_(ids or [0]))).all())
    urls = {}
    for item in items:
        if item.kind == "collection":
            kind = kinds.get(item.id)
            if kind == "programme":
                urls[item.id] = f"/classes/{item.id}"
            else:
                ctype = COLLECTION_TYPES.get(kind)
                urls[item.id] = f"{ctype.path if ctype else '/collections'}/{item.id}"
        else:
            urls[item.id] = f"{KIND_PATHS.get(item.kind, '/media')}/{item.id}"
    return urls


def get_item(db: Session, item_id: int, kind: str | None = None) -> Item:
    item = db.get(Item, item_id)
    if item is None or item.deleted_at is not None or (kind and item.kind != kind):
        raise LookupError("item")
    return item


def get_collection(db: Session, item_id: int, ckind: str) -> tuple[Item, Collection]:
    item = get_item(db, item_id, "collection")
    collection = db.get(Collection, item_id)
    if collection is None or collection.kind != ckind:
        raise LookupError("collection")
    return item, collection


_slug_re = re.compile(r"[^a-z0-9]+")


def unique_slug(db: Session, kind: str, title: str, exclude_id: int | None = None) -> str:
    base = (_slug_re.sub("-", title.lower()).strip("-") or kind)[:180]
    slug, n = base, 2
    while True:
        stmt = select(Item.id).where(Item.kind == kind, Item.slug == slug)
        if exclude_id:
            stmt = stmt.where(Item.id != exclude_id)
        if not db.execute(stmt).first():
            return slug
        slug, n = f"{base}-{n}", n + 1


def create_item(db: Session, actor: Account, kind: str, title: str, status: str = "draft",
                visibility: str = "hidden") -> Item:
    title = require_text(title, "Title", 255)
    item = Item(kind=kind, slug=unique_slug(db, kind, title), title=title, status=status, visibility=visibility,
                created_by=actor.id, updated_by=actor.id)
    db.add(item)
    db.flush()
    return item


def create_collection(db: Session, actor: Account, ckind: str, title: str, category_id: int | None = None) -> Item:
    if ckind == "category":
        if not category_id:
            raise ValidationError("Please choose the dance form this page is for.")
        taken = db.execute(select(Collection.item_id).where(Collection.category_id == category_id)).scalar()
        if taken:
            raise ValidationError("That dance form already has a page.")
    item = create_item(db, actor, "collection", title)
    db.add(Collection(item_id=item.id, kind=ckind, category_id=category_id if ckind == "category" else None))
    log_change(db, item, actor, {"title": (None, item.title)}, action="create")
    db.commit()
    return item


# ---------- description ----------

def _section_type_id(db: Session, code: str = "description") -> int | None:
    return db.execute(select(DimSectionType.id).where(DimSectionType.code == code)).scalar()


def html_from_text(text_value: str) -> str:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", (text_value or "").strip()) if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)


def text_from_html(value: str | None) -> str:
    text_value = re.sub(r"</p>\s*<p>", "\n\n", value or "")
    text_value = re.sub(r"<br\s*/?>", "\n", text_value)
    return html.unescape(re.sub(r"<[^>]+>", "", text_value)).strip()


def description_text(db: Session, item_id: int) -> str:
    type_id = _section_type_id(db)
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == type_id)).scalars().first()
    return text_from_html(section.html_text) if section else ""


def set_description(db: Session, item_id: int, text_value: str) -> None:
    type_id = _section_type_id(db)
    if type_id is None:
        raise ValidationError("The description section type is missing from the reference lists.")
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == type_id)).scalars().first()
    body = html_from_text(text_value)
    if section is None:
        if body:
            db.add(ContentSection(item_id=item_id, section_type_id=type_id, html_text=body, display_order=0))
    elif body:
        section.html_text = body
    else:
        db.delete(section)


# ---------- the basic details every item has ----------

def update_basics(db: Session, item: Item, actor: Account, form, publish_check=None,
                  extra: dict | None = None) -> dict:
    """Title, short description, description, status and visibility, plus `extra` changes already
    applied by the caller ({name: (before, after)}). publish_check returns a list of what is missing."""
    title = require_text(form.get("title"), "Title", 255)
    short = require_text(form.get("short_description"), "Short description", 500, required=False)
    status = require_choice(form.get("status"), STATUS_LABELS, "a status")
    visibility = require_choice(form.get("visibility"), VISIBILITY_LABELS, "who can see it")
    has_description = "description" in form
    description = require_text(form.get("description"), "Description", 20000, required=False) if has_description else None

    changed = dict(extra or {})
    for name, value in (("title", title), ("short_description", short or None), ("visibility", visibility)):
        if (getattr(item, name) or None) != (value or None):
            changed[name] = (getattr(item, name), value)
            setattr(item, name, value)
    if has_description:
        before = description_text(db, item.id)
        if before != description:
            set_description(db, item.id, description)
            changed["description"] = (before, description)
    db.flush()
    if status == "published" and item.status != "published" and publish_check is not None:
        missing = publish_check()
        if missing:
            db.rollback()
            raise ValidationError("This can't go live yet. Still missing: "
                                  + ", ".join(m.lower() for m in missing) + ".")
    if item.status != status:
        changed["status"] = (item.status, status)
        item.status = status
    log_change(db, item, actor, changed)
    db.commit()
    return changed


# ---------- more: language, dates, search engine, address, tags ----------

def tags_for(db: Session, item_id: int) -> list[Tag]:
    return list(db.execute(select(Tag).join(ItemTag, ItemTag.tag_id == Tag.id)
                           .where(ItemTag.item_id == item_id).order_by(Tag.label)).scalars())


def update_more(db: Session, item: Item, actor: Account, form) -> dict:
    from app.forms import Field, parse
    fields = [
        Field("language_id", "Language", "choice", choices={l.id: l.label for l in languages(db)}),
        Field("published_from", "Show from", "datetime"),
        Field("published_to", "Show until", "datetime"),
        Field("meta_title", "Title for search engines", max=255),
        Field("meta_description", "Description for search engines", "textarea", max=500),
        Field("slug", "Web address", required=True, max=190),
        Field("tags", "Tags", max=1000),
    ]
    data = parse(fields, form)
    if data["published_from"] and data["published_to"] and data["published_to"] <= data["published_from"]:
        raise ValidationError("'Show until' must be after 'Show from'.")
    slug = _slug_re.sub("-", data["slug"].lower()).strip("-")
    if not slug:
        raise ValidationError("The web address needs at least one letter or number.")
    if db.execute(select(Item.id).where(Item.kind == item.kind, Item.slug == slug, Item.id != item.id)).first():
        raise ValidationError("Another item already uses that web address. Choose a different one.")
    data["slug"] = slug
    changed = {}
    for name in ("language_id", "published_from", "published_to", "meta_title", "meta_description", "slug"):
        if getattr(item, name) != data[name]:
            changed[name] = (getattr(item, name), data[name])
            setattr(item, name, data[name])
    before_tags = sorted(t.label for t in tags_for(db, item.id))
    wanted = []
    for raw in (data["tags"] or "").split(","):
        label = raw.strip()[:120]
        if label and label.lower() not in [w.lower() for w in wanted]:
            wanted.append(label)
    if sorted(wanted) != before_tags:
        db.execute(delete(ItemTag).where(ItemTag.item_id == item.id))
        for label in wanted:
            slug_t = _slug_re.sub("-", label.lower()).strip("-")[:80] or "tag"
            tag = db.execute(select(Tag).where(Tag.slug == slug_t)).scalar_one_or_none()
            if tag is None:
                tag = Tag(slug=slug_t, label=label)
                db.add(tag)
                db.flush()
            db.add(ItemTag(item_id=item.id, tag_id=tag.id))
        changed["tags"] = (", ".join(before_tags), ", ".join(sorted(wanted)))
    db.flush()
    log_change(db, item, actor, changed)
    db.commit()
    return changed


def languages(db: Session) -> list[DimLanguage]:
    return list(db.execute(select(DimLanguage).where(DimLanguage.is_active.is_(True))
                           .order_by(DimLanguage.sort_order, DimLanguage.label)).scalars())


# ---------- images ----------

def images(db: Session, item_id: int) -> list[tuple[ItemMedia, Item, Media]]:
    return [tuple(r) for r in db.execute(
        select(ItemMedia, Item, Media).join(Item, Item.id == ItemMedia.media_id)
        .join(Media, Media.item_id == ItemMedia.media_id)
        .where(ItemMedia.item_id == item_id).order_by(ItemMedia.role, ItemMedia.display_order)).all()]


def add_image(db: Session, item: Item, actor: Account, role: str, media_id: int | None = None,
              url: str | None = None, alt_text: str | None = None) -> None:
    from app.fmt import IMAGE_ROLES, ROLE_MEDIA_TYPES
    role = require_choice(role, IMAGE_ROLES, "where the image is used")
    if media_id is None:
        url = (url or "").strip()
        if not url.startswith("https://"):
            raise ValidationError("Paste a link to the image that starts with https://, or choose one from the library.")
        photo = create_item(db, actor, "media", alt_text or f"{item.title} {role}", status="published",
                            visibility="public")
        db.add(Media(item_id=photo.id, media_type=ROLE_MEDIA_TYPES.get(role, "photo"), source="external",
                     external_ref=url[:500], alt_text=(alt_text or None)))
        db.flush()
        media_id = photo.id
    media = db.get(Media, media_id)
    if media is None:
        raise ValidationError("Please choose an image from the library.")
    if db.get(ItemMedia, (item.id, media_id, role)) is not None:
        raise ValidationError("That image is already used there.")
    order = db.execute(select(func.coalesce(func.max(ItemMedia.display_order), 0))
                       .where(ItemMedia.item_id == item.id, ItemMedia.role == role)).scalar_one() + 1
    db.add(ItemMedia(item_id=item.id, media_id=media_id, role=role, display_order=order))
    db.flush()
    log_change(db, item, actor, {f"{role} image": (None, db.get(Item, media_id).title)})
    db.commit()


def remove_image(db: Session, item: Item, actor: Account, media_id: int, role: str) -> None:
    link = db.get(ItemMedia, (item.id, media_id, role))
    if link is None:
        raise ValidationError("That image is not used here.")
    db.delete(link)
    log_change(db, item, actor, {f"{role} image": (db.get(Item, media_id).title, None)})
    db.commit()


def image_choices(db: Session, q: str = "", limit: int = 30) -> list[tuple[Item, Media]]:
    stmt = (select(Item, Media).join(Media, Media.item_id == Item.id)
            .where(Media.media_type == "photo", Item.deleted_at.is_(None)))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    return [tuple(r) for r in db.execute(stmt.order_by(Item.id.desc()).limit(limit)).all()]


# ---------- credits ----------

def credits(db: Session, item_id: int) -> list[tuple[ItemContributor, Contributor, DimRole]]:
    return [tuple(r) for r in db.execute(
        select(ItemContributor, Contributor, DimRole)
        .join(Contributor, Contributor.id == ItemContributor.contributor_id)
        .join(DimRole, DimRole.id == ItemContributor.role_id)
        .where(ItemContributor.item_id == item_id)
        .order_by(DimRole.sort_order, ItemContributor.display_order, Contributor.display_name)).all()]


def roles(db: Session) -> list[DimRole]:
    return list(db.execute(select(DimRole).where(DimRole.is_active.is_(True))
                           .order_by(DimRole.sort_order, DimRole.label)).scalars())


def contributors(db: Session, types: tuple[str, ...] | None = None) -> list[Contributor]:
    stmt = select(Contributor).where(Contributor.status == "active")
    if types:
        stmt = stmt.where(Contributor.contributor_type.in_(types))
    return list(db.execute(stmt.order_by(Contributor.display_name)).scalars())


def add_credit(db: Session, item: Item, actor: Account, contributor_id: int | None, role_id: int | None) -> None:
    person = db.get(Contributor, contributor_id) if contributor_id else None
    role = db.get(DimRole, role_id) if role_id else None
    if person is None or role is None:
        raise ValidationError("Choose a person and their role.")
    if role.code == "primary":
        existing = db.execute(select(ItemContributor).where(ItemContributor.item_id == item.id,
                                                            ItemContributor.role_id == role.id)).scalars().first()
        if existing is not None:
            raise ValidationError("There is already a primary guru. Remove them first, or choose another role.")
    if db.get(ItemContributor, (item.id, person.id, role.id)) is not None:
        raise ValidationError(f"{person.display_name} is already credited as {role.label.lower()}.")
    order = db.execute(select(func.coalesce(func.max(ItemContributor.display_order), 0))
                       .where(ItemContributor.item_id == item.id)).scalar_one() + 1
    db.add(ItemContributor(item_id=item.id, contributor_id=person.id, role_id=role.id, display_order=order))
    db.flush()
    log_change(db, item, actor, {"credits": (None, f"{person.display_name} ({role.label})")})
    db.commit()


def remove_credit(db: Session, item: Item, actor: Account, contributor_id: int, role_id: int) -> None:
    link = db.get(ItemContributor, (item.id, contributor_id, role_id))
    if link is None:
        raise ValidationError("That credit is not on this item.")
    person, role = db.get(Contributor, contributor_id), db.get(DimRole, role_id)
    db.delete(link)
    log_change(db, item, actor, {"credits": (f"{person.display_name} ({role.label})", None)})
    db.commit()


# ---------- categories ----------

def item_categories(db: Session, item_id: int) -> list[tuple[ItemCategory, DimCategory]]:
    return [tuple(r) for r in db.execute(
        select(ItemCategory, DimCategory).join(DimCategory, DimCategory.id == ItemCategory.category_id)
        .where(ItemCategory.item_id == item_id).order_by(ItemCategory.is_primary.desc(), DimCategory.label)).all()]


def categories(db: Session, domain: str | None = None) -> list[DimCategory]:
    stmt = select(DimCategory).where(DimCategory.is_active.is_(True))
    if domain:
        stmt = stmt.where(DimCategory.domain == domain)
    return list(db.execute(stmt.order_by(DimCategory.domain, DimCategory.sort_order, DimCategory.label)).scalars())


def add_category(db: Session, item: Item, actor: Account, category_id: int | None, primary: bool) -> None:
    category = db.get(DimCategory, category_id) if category_id else None
    if category is None:
        raise ValidationError("Choose a category from the list.")
    if db.get(ItemCategory, (item.id, category.id)) is not None:
        raise ValidationError("That category is already on this item.")
    if primary:
        for link in db.execute(select(ItemCategory).where(ItemCategory.item_id == item.id)).scalars():
            link.is_primary = False
    db.add(ItemCategory(item_id=item.id, category_id=category.id, is_primary=primary))
    db.flush()
    log_change(db, item, actor, {"categories": (None, category.label + (" (main)" if primary else ""))})
    db.commit()


def make_primary_category(db: Session, item: Item, actor: Account, category_id: int) -> None:
    links = list(db.execute(select(ItemCategory).where(ItemCategory.item_id == item.id)).scalars())
    if not any(l.category_id == category_id for l in links):
        raise ValidationError("That category is not on this item.")
    for link in links:
        link.is_primary = link.category_id == category_id
    log_change(db, item, actor, {"main category": (None, db.get(DimCategory, category_id).label)})
    db.commit()


def remove_category(db: Session, item: Item, actor: Account, category_id: int) -> None:
    link = db.get(ItemCategory, (item.id, category_id))
    if link is None:
        raise ValidationError("That category is not on this item.")
    db.delete(link)
    log_change(db, item, actor, {"categories": (db.get(DimCategory, category_id).label, None)})
    db.commit()


# ---------- members of a collection ----------

def members(db: Session, collection_id: int) -> list[tuple[Membership, Item, Media | None]]:
    return [tuple(r) for r in db.execute(
        select(Membership, Item, Media).join(Item, Item.id == Membership.item_id)
        .outerjoin(Media, Media.item_id == Item.id)
        .where(Membership.collection_item_id == collection_id, Item.deleted_at.is_(None))
        .order_by(Membership.display_order, Item.id)).all()]


def addable(db: Session, collection_id: int, media_types: tuple[str, ...] | None, q: str = "",
            limit: int = 50) -> list[Item]:
    in_it = select(Membership.item_id).where(Membership.collection_item_id == collection_id)
    stmt = select(Item).where(Item.deleted_at.is_(None), Item.id != collection_id, Item.id.not_in(in_it))
    if media_types:
        stmt = stmt.join(Media, Media.item_id == Item.id).where(Media.media_type.in_(media_types))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    return list(db.execute(stmt.order_by(Item.title).limit(limit)).scalars())


def add_member(db: Session, collection: Item, actor: Account, item_id: int,
               media_types: tuple[str, ...] | None) -> None:
    member = db.get(Item, item_id)
    if member is None or member.deleted_at is not None or member.id == collection.id:
        raise ValidationError("Please choose an item from the list.")
    if media_types:
        media = db.get(Media, item_id)
        if media is None or media.media_type not in media_types:
            raise ValidationError("That kind of item can't be added here.")
    if db.get(Membership, (collection.id, item_id)) is not None:
        raise ValidationError("That is already in here.")
    order = db.execute(select(func.coalesce(func.max(Membership.display_order), 0))
                       .where(Membership.collection_item_id == collection.id)).scalar_one() + 1
    db.add(Membership(collection_item_id=collection.id, item_id=item_id, is_preview=False, display_order=order))
    db.flush()
    log_change(db, collection, actor, {"members": (None, member.title)})
    db.commit()


def _membership(db: Session, collection_id: int, item_id: int) -> Membership:
    link = db.get(Membership, (collection_id, item_id))
    if link is None:
        raise ValidationError("That is not in here.")
    return link


def remove_member(db: Session, collection: Item, actor: Account, item_id: int) -> None:
    link = _membership(db, collection.id, item_id)
    record = db.get(Collection, collection.id)
    if record is not None and record.trailer_item_id == item_id:
        record.trailer_item_id = None
    db.delete(link)
    db.flush()
    renumber(db, collection.id)
    log_change(db, collection, actor, {"members": (db.get(Item, item_id).title, None)})
    db.commit()


def renumber(db: Session, collection_id: int) -> list[Membership]:
    links = list(db.execute(select(Membership).where(Membership.collection_item_id == collection_id)
                            .order_by(Membership.display_order, Membership.item_id)).scalars())
    for position, link in enumerate(links, start=1):
        link.display_order = position
    return links


def move_member(db: Session, collection: Item, actor: Account, item_id: int, direction: str) -> None:
    if direction not in ("up", "down"):
        raise ValidationError("Unknown move.")
    links = renumber(db, collection.id)
    index = next((i for i, l in enumerate(links) if l.item_id == item_id), None)
    if index is None:
        raise ValidationError("That is not in here.")
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(links):
        links[index].display_order, links[target].display_order = links[target].display_order, links[index].display_order
        log_change(db, collection, actor, {"order": (None, direction)})
    db.commit()


def toggle_preview(db: Session, collection: Item, actor: Account, item_id: int) -> None:
    link = _membership(db, collection.id, item_id)
    link.is_preview = not link.is_preview
    log_change(db, collection, actor, {"free preview": (None, "on" if link.is_preview else "off"),
                                       "item": (None, db.get(Item, item_id).title)})
    db.commit()


# ---------- where an item is used ----------

def used_in(db: Session, item_id: int) -> dict:
    groups = [tuple(r) for r in db.execute(
        select(Item, Collection.kind).join(Membership, Membership.collection_item_id == Item.id)
        .join(Collection, Collection.item_id == Item.id)
        .where(Membership.item_id == item_id, Item.deleted_at.is_(None))).all()]
    as_image = [tuple(r) for r in db.execute(
        select(Item, ItemMedia.role).join(ItemMedia, ItemMedia.item_id == Item.id)
        .where(ItemMedia.media_id == item_id)).all()]
    trailer_of = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                                 .where(Collection.trailer_item_id == item_id)).scalars())
    sold = db.execute(select(func.count()).select_from(OrderItem).where(OrderItem.item_id == item_id)).scalar_one()
    coupons = db.execute(select(func.count()).select_from(CouponItem).where(CouponItem.item_id == item_id)).scalar_one()
    urls = item_urls(db, [g[0] for g in groups] + [a[0] for a in as_image] + trailer_of)
    return {"groups": groups, "as_image": as_image, "trailer_of": trailer_of, "sold": sold,
            "coupons": coupons, "urls": urls}


def archive(db: Session, item: Item, actor: Account) -> None:
    """Take an item off the site and out of lists. It is kept, so orders and history still work."""
    if item.status != "archived":
        log_change(db, item, actor, {"status": (item.status, "archived")})
        item.status = "archived"
    db.commit()


def delete_blockers(db: Session, item_id: int) -> list[str]:
    """Why an item can't be deleted, in plain words. Empty means it has never been sold or used by a customer."""
    def count(stmt) -> int:
        return db.execute(stmt).scalar_one()
    checks = [
        (count(select(func.count()).select_from(OrderItem).where(OrderItem.item_id == item_id)), "order", "orders"),
        (count(select(func.count()).select_from(Entitlement).where(Entitlement.item_id == item_id)),
         "person with access", "people with access"),
        (count(select(func.count()).select_from(RatingReview).where(RatingReview.item_id == item_id)),
         "review", "reviews"),
        (count(select(func.count()).select_from(Payout).where(Payout.project_item_id == item_id)), "payout", "payouts"),
        (count(select(func.count()).select_from(CouponItem).where(CouponItem.item_id == item_id)), "coupon", "coupons"),
    ]
    return [f"{n} {one if n == 1 else many}" for n, one, many in checks if n]


def delete_item(db: Session, item: Item, actor: Account) -> None:
    """Delete an item that was never sold: it leaves the admin and the site. The row and its history stay."""
    blockers = delete_blockers(db, item.id)
    if blockers:
        raise ValidationError(f"This can't be deleted because it has {', '.join(blockers)}. "
                              "Remove it from the site instead; it is kept with its history.")
    log_change(db, item, actor, {"status": (item.status, "archived"), "deleted": (None, "yes")}, action="delete")
    item.status, item.deleted_at = "archived", datetime.utcnow()
    db.commit()


def free_albums(db: Session) -> list[Item]:
    """Music albums whose current price is free, live ones first."""
    from app.models import Price
    free = select(Price.item_id).where(Price.is_active.is_(True), Price.price_kind == "fresh",
                                       Price.access_model == "free")
    return list(db.execute(
        select(Item).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "album", Item.deleted_at.is_(None), Item.status != "archived", Item.id.in_(free))
        .order_by(Item.status != "published", Item.title)).scalars())


def search_items(db: Session, q: str, kinds: tuple[str, ...] | None = None, limit: int = 30) -> list[Item]:
    if not q.strip():
        return []
    stmt = select(Item).where(Item.deleted_at.is_(None), Item.title.like(f"%{q.strip()}%"))
    if kinds:
        stmt = stmt.where(Item.kind.in_(kinds))
    return list(db.execute(stmt.order_by(Item.title).limit(limit)).scalars())


def sellable_items(db: Session, q: str = "", limit: int = 40) -> list[Item]:
    """Classes, albums and products: the things an order line or coupon can point at."""
    stmt = (select(Item).outerjoin(Collection, Collection.item_id == Item.id)
            .where(Item.deleted_at.is_(None),
                   (Item.kind == "product") | Collection.kind.in_(("programme", "album"))))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    return list(db.execute(stmt.order_by(Item.title).limit(limit)).scalars())


def product_of(db: Session, item_id: int) -> Product | None:
    return db.get(Product, item_id)


def article_of(db: Session, item_id: int) -> Article | None:
    return db.get(Article, item_id)


def now() -> datetime:
    return datetime.utcnow()
