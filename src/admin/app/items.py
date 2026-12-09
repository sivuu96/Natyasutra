"""What every catalogue item shares, whatever its kind: details, description, images, credits,
categories, tags, search-engine fields, members (for collections) and where it is used.

Classes (app/classes.py) and articles (app/articles.py) keep their own rules, and use these
helpers for the parts they share with everything else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import richtext
from app.content import VISIBILITY_LABELS, ValidationError, log_change, move_in, require_choice, require_text
from app.models import (
    Account, Article, Collection, ContentSection, Contributor, DiscountItem, DimCategory, DimLanguage,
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
    "album": CollectionType("album", "Music album", "Music", "/music", ("track", "audio"), "track",
                            priced=True, dates_label="Release window", category_domain="music",
                            default_role="artist", intro="Albums with their tracks, artists and prices."),
    "photo_gallery": CollectionType("photo_gallery", "Photo gallery section", "Photo gallery", "/photo-gallery",
                                    ("photo",), "photo", dates_label="Event dates", category_domain="dance",
                                    intro="Sections of the Photo gallery, such as an event or a set of mudras."),
    "video_gallery": CollectionType("video_gallery", "Video gallery section", "Video gallery", "/video-gallery",
                                    ("video",), "video", dates_label="Event dates", category_domain="dance",
                                    intro="Sections of the Video gallery: YouTube videos and Instagram reels."),
    "project": CollectionType("project", "Project", "Projects", "/collections", None, "item",
                              intro="Productions, such as Gita Govindam. Artist fees are paid as payouts."),
    "collection": CollectionType("collection", "Collection", "Collections", "/collections", None, "item",
                                 intro="Hand-picked groups of classes or other content."),
    "category": CollectionType("category", "Topic page", "Topic pages", "/collections", None, "item",
                               category_domain="culture",
                               intro="Pages for a topic, such as Ayurveda or Heritage. Dance form pages are under Art forms."),
    "video_playlist": CollectionType("video_playlist", "Free video playlist", "Free video playlists", "/playlists",
                                     ("video",), "video",
                                     intro="Free videos on YouTube, in a section such as Dance. No dance class is free: "
                                           "free dance content is these videos."),
    "playlist": CollectionType("playlist", "Customer playlist", "Customer playlists", "/collections",
                               ("track", "audio"), "track", can_create=False,
                               intro="Playlists customers made for themselves. Shown here to look at only."),
}
for _t in COLLECTION_TYPES.values():
    _t.tabs = ["details", "members"] + (["videos"] if _t.kind == "album" else []) \
        + ["images", "people", "categories"] + (["pricing", "sales"] if _t.priced else []) + ["more", "history"]

KIND_PATHS = {"article": "/articles", "media": "/media", "product": "/products"}


def collection_kind(db: Session, item_id: int) -> str | None:
    return db.execute(select(Collection.kind).where(Collection.item_id == item_id)).scalar()


def item_url(db: Session, item: Item) -> str:
    if item.kind == "collection":
        kind = collection_kind(db, item.id)
        if kind == "programme":
            return f"/classes/{item.id}"
        if kind == "category":
            art_form = _art_form_url(db, item.id)
            if art_form:
                return art_form
        ctype = COLLECTION_TYPES.get(kind)
        return f"{ctype.path if ctype else '/collections'}/{item.id}"
    return f"{KIND_PATHS.get(item.kind, '/media')}/{item.id}"


def _art_form_url(db: Session, item_id: int) -> str | None:
    """An art form's page is edited on the art form (app/artforms.py)."""
    from app.artforms import art_form_of_page
    category = art_form_of_page(db, item_id)
    return f"/art-forms/{category.id}" if category else None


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
            elif kind == "category" and _art_form_url(db, item.id):
                urls[item.id] = _art_form_url(db, item.id)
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
                visibility: str = "public") -> Item:
    title = require_text(title, "Title", 255)
    item = Item(kind=kind, slug=unique_slug(db, kind, title), title=title, status=status, visibility=visibility,
                created_by=actor.id, updated_by=actor.id)
    db.add(item)
    db.flush()
    return item


def create_collection(db: Session, actor: Account, ckind: str, title: str, category_id: int | None = None,
                      area_id: int | None = None) -> Item:
    if ckind == "category":
        if not category_id:
            raise ValidationError("Please choose what this page is for.")
        taken = db.execute(select(Collection.item_id).where(Collection.category_id == category_id)).scalar()
        if taken:
            raise ValidationError("That already has a page.")
    if ckind == "video_playlist":
        from app.models import DimClassArea
        if area_id is None or db.get(DimClassArea, area_id) is None:
            raise ValidationError("Please choose the section the playlist is in, such as Dance.")
    item = create_item(db, actor, "collection", title)
    db.add(Collection(item_id=item.id, kind=ckind, category_id=category_id if ckind == "category" else None,
                      area_id=area_id if ckind == "video_playlist" else None))
    log_change(db, item, actor, {"title": (None, item.title)}, action="create")
    db.commit()
    return item


# ---------- description ----------

def _section_type_id(db: Session, code: str = "description") -> int | None:
    return db.execute(select(DimSectionType.id).where(DimSectionType.code == code)).scalar()


def html_from_text(text_value: str) -> str:
    """What was typed in a rich-text box (or plain text), cleaned to the formatting allowed."""
    return richtext.clean(text_value)


def text_from_html(value: str | None) -> str:
    """The words of rich text (for history and checks)."""
    return richtext.plain(value)


def description_text(db: Session, item_id: int) -> str:
    type_id = _section_type_id(db)
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == type_id)).scalars().first()
    return richtext.clean(section.html_text) if section else ""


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


# ---------- titled sections: the long description ----------
# The old site kept a class's long description as titled sections (INTRODUCTION, ABOUT THE
# COMPOSITION, Credits ...), loaded as section type 'extra'. They are edited as plain text: a blank
# line starts a paragraph, a line starting with "- " is a bullet. A section is rewritten only when
# its text is changed, so the old formatting stays on the ones nobody edits. A section is a heading
# (heading_level 1) or a smaller heading under the heading before it (2), as an article's sub-pages
# were on the old site.

SECTION_TYPE = "extra"


def section_text(value: str | None) -> str:
    """A section's text for its rich-text box."""
    return richtext.clean(value)


def section_html(text_value: str) -> str:
    return richtext.clean(text_value)


def sections(db: Session, item_id: int) -> list[ContentSection]:
    type_id = _section_type_id(db, SECTION_TYPE)
    return list(db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == type_id)
        .order_by(ContentSection.display_order, ContentSection.id)).scalars())


def _section(db: Session, item: Item, section_id: int) -> ContentSection:
    section = db.get(ContentSection, section_id)
    if section is None or section.item_id != item.id or section.section_type_id != _section_type_id(db, SECTION_TYPE):
        raise ValidationError("That section is not on this item.")
    return section


HEADING_LEVELS = {1: "Heading", 2: "Sub-heading"}


def save_section(db: Session, item: Item, actor: Account, section_id: int | None, title: str | None,
                 text_value: str | None, level=None) -> bool:
    """Add a section (section_id None) or change one. Returns whether anything changed."""
    heading = require_text(title, "Heading", 255)
    body = require_text(text_value, "Section text", 40000)
    if richtext.is_empty(body):
        raise ValidationError("Please write the section text.")
    level = 2 if str(level or "").strip() == "2" else 1
    if section_id is None:
        type_id = _section_type_id(db, SECTION_TYPE)
        if type_id is None:
            raise ValidationError("The 'extra' section type is missing from Settings > Lists > Text section types.")
        order = max((s.display_order for s in sections(db, item.id)), default=-1) + 1
        db.add(ContentSection(item_id=item.id, section_type_id=type_id, title=heading, heading_level=level,
                              html_text=section_html(body), display_order=order))
        db.flush()
        log_change(db, item, actor, {"section": (None, heading)})
        db.commit()
        return True
    section = _section(db, item, section_id)
    changed = {}
    if (section.title or "") != heading:
        changed["section heading"] = (section.title, heading)
        section.title = heading
    if (section.heading_level or 1) != level:
        changed["heading size"] = (HEADING_LEVELS[section.heading_level or 1], HEADING_LEVELS[level])
        section.heading_level = level
    if richtext.clean(section.html_text) != richtext.clean(body):
        changed["section text"] = (richtext.plain(section.html_text), richtext.plain(body))
        section.html_text = richtext.clean(body)
    if changed:
        log_change(db, item, actor, changed)
    db.commit()
    return bool(changed)


def _number_sections(db: Session, rows: list[ContentSection]) -> None:
    """Give the sections the places 0, 1, 2… in the order of `rows`. No two sections of an item may hold
    the same place at any moment (uq_section_position), so they first step aside to free places past the
    end (the column is unsigned, so not below 0)."""
    aside = max((row.display_order or 0 for row in rows), default=0) + len(rows) + 1
    for position, row in enumerate(rows):
        row.display_order = aside + position
    db.flush()
    for position, row in enumerate(rows):
        row.display_order = position
    db.flush()


def remove_section(db: Session, item: Item, actor: Account, section_id: int) -> None:
    section = _section(db, item, section_id)
    heading = section.title
    db.delete(section)
    db.flush()
    _number_sections(db, sections(db, item.id))
    log_change(db, item, actor, {"section": (heading, None)})
    db.commit()


def move_section(db: Session, item: Item, actor: Account, section_id: int, direction: str) -> None:
    rows = sections(db, item.id)
    index = next((i for i, other in enumerate(rows) if other.id == section_id), None)
    target = move_in(rows, index, direction, "That section is not on this item.")
    if target is not None:
        _number_sections(db, rows)
        log_change(db, item, actor, {"section order": (index + 1, target + 1)})
    db.commit()


# ---------- the basic details every item has ----------

def update_basics(db: Session, item: Item, actor: Account, form, extra: dict | None = None) -> dict:
    """Title, short description, description and visibility, plus `extra` changes already applied by
    the caller ({name: (before, after)}). Saving never publishes: that is the Publish card."""
    title = require_text(form.get("title"), "Title", 255)
    short = require_text(form.get("short_description"), "Short description", 500, required=False)
    visibility = require_choice(form.get("visibility"), VISIBILITY_LABELS, "who can see it")
    has_description = "description" in form
    description = require_text(form.get("description"), "Description", 40000, required=False) if has_description else None

    changed = dict(extra or {})
    for name, value in (("title", title), ("short_description", short or None), ("visibility", visibility)):
        if (getattr(item, name) or None) != (value or None):
            changed[name] = (getattr(item, name), value)
            setattr(item, name, value)
    if has_description:
        before = description_text(db, item.id)
        description = richtext.clean(description)
        if before != description:
            set_description(db, item.id, description)
            changed["description"] = (richtext.plain(before), richtext.plain(description))
    db.flush()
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
        Field("meta_title", "Title for search engines", max=255),
        Field("meta_description", "Description for search engines", "textarea", max=500),
        Field("slug", "Web address", required=True, max=190),
        Field("tags", "Tags", max=1000),
    ]
    data = parse(fields, form)
    slug = _slug_re.sub("-", data["slug"].lower()).strip("-")
    if not slug:
        raise ValidationError("The web address needs at least one letter or number.")
    if db.execute(select(Item.id).where(Item.kind == item.kind, Item.slug == slug, Item.id != item.id)).first():
        raise ValidationError("Another item already uses that web address. Choose a different one.")
    data["slug"] = slug
    changed = {}
    for name in ("language_id", "meta_title", "meta_description", "slug"):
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
        from app import uploads
        url = (url or "").strip()
        if url.startswith(uploads.UPLOADED):
            where = uploads.media_columns(uploads.claim(url))
        elif url.startswith("https://"):
            where = {"source": "external", "external_ref": url[:500]}
        else:
            raise ValidationError("Paste a link to the image that starts with https://, upload one from your computer, "
                                  "or choose one from the library.")
        photo = create_item(db, actor, "media", alt_text or f"{item.title} {role}", status="published",
                            visibility="public")
        db.add(Media(item_id=photo.id, media_type=ROLE_MEDIA_TYPES.get(role, "photo"), alt_text=(alt_text or None),
                     **where))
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
    stmt = select(Contributor).where(Contributor.status == "active", Contributor.merged_into_id.is_(None))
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
        if collection_kind(db, collection_id) == "video_playlist":
            stmt = stmt.where(Media.source == "youtube")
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
        if collection_kind(db, collection.id) == "video_playlist" and media.source != "youtube":
            raise ValidationError("Only YouTube videos can go in a free video playlist. Vimeo videos are paid: "
                                  "they go in a class.")
    if db.get(Membership, (collection.id, item_id)) is not None:
        raise ValidationError("That is already in here.")
    order = db.execute(select(func.coalesce(func.max(Membership.display_order), 0))
                       .where(Membership.collection_item_id == collection.id)).scalar_one() + 1
    db.add(Membership(collection_item_id=collection.id, item_id=item_id, is_preview=False, display_order=order))
    db.flush()
    log_change(db, collection, actor, {"members": (None, member.title)})
    db.commit()


def new_member(db: Session, collection: Item, actor: Account, title: str | None, url: str | None) -> Item:
    """A new track or video made right here, from its title and link (there is no separate media library).
    It follows its album or playlist: live with it when that is live, otherwise Not live until it is published."""
    from app.catalogue import YOUTUBE
    from app.publishing import india_now
    ckind = collection_kind(db, collection.id)
    ctype = COLLECTION_TYPES.get(ckind)
    if ctype is None or not ctype.member_types:
        raise ValidationError("Choose something from the list instead.")
    title = require_text(title, "Title", 255)
    url = (url or "").strip()
    media_type = ctype.member_types[0]
    if media_type == "video":
        if not YOUTUBE.match(url):
            raise ValidationError("Give the video's YouTube link (https://www.youtube.com/...). Free videos are on YouTube.")
        source = "youtube"
    else:
        if not url.startswith("https://"):
            raise ValidationError("Give the link to the file. It must start with https://.")
        source = "external"
    live = collection.status == "published"
    member = create_item(db, actor, "media", title, status="published" if live else "draft")
    member.published_from = india_now() if live else None
    db.add(Media(item_id=member.id, media_type=media_type, source=source, external_ref=url[:500]))
    db.flush()
    log_change(db, member, actor, {"title": (None, member.title), "link": (None, url)}, action="create")
    add_member(db, collection, actor, member.id, ctype.member_types)
    return member


def _membership(db: Session, collection_id: int, item_id: int) -> Membership:
    link = db.get(Membership, (collection_id, item_id))
    if link is None:
        raise ValidationError("That is not in here.")
    return link


def remove_member(db: Session, collection: Item, actor: Account, item_id: int) -> None:
    link = _membership(db, collection.id, item_id)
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
    links = renumber(db, collection.id)
    index = next((i for i, l in enumerate(links) if l.item_id == item_id), None)
    target = move_in(links, index, direction)
    if target is not None:
        for position, link in enumerate(links, start=1):
            link.display_order = position
        log_change(db, collection, actor, {"order": (index + 1, target + 1)})
    db.commit()


def toggle_preview(db: Session, collection: Item, actor: Account, item_id: int) -> None:
    """A free sample in something sold, such as a track of an album. A class's free part is its
    YouTube trailers (app/classes.py), and in a free playlist everything is free."""
    ctype = COLLECTION_TYPES.get(collection_kind(db, collection.id))
    if ctype is None or not ctype.priced:
        raise ValidationError("Only something that is sold, such as an album, has free previews.")
    link = _membership(db, collection.id, item_id)
    link.is_preview = not link.is_preview
    log_change(db, collection, actor, {"free preview": (None, "on" if link.is_preview else "off"),
                                       "item": (None, db.get(Item, item_id).title)})
    db.commit()


# ---------- where an item is used ----------

def used_in(db: Session, item_id: int) -> dict:
    groups = [tuple(r) for r in db.execute(
        select(Item, Collection.kind, Membership.is_preview).join(Membership, Membership.collection_item_id == Item.id)
        .join(Collection, Collection.item_id == Item.id)
        .where(Membership.item_id == item_id, Item.deleted_at.is_(None))).all()]
    as_image = [tuple(r) for r in db.execute(
        select(Item, ItemMedia.role).join(ItemMedia, ItemMedia.item_id == Item.id)
        .where(ItemMedia.media_id == item_id, Item.deleted_at.is_(None))).all()]
    sold = db.execute(select(func.count()).select_from(OrderItem).where(OrderItem.item_id == item_id)).scalar_one()
    discounts = db.execute(select(func.count()).select_from(DiscountItem).where(DiscountItem.item_id == item_id)).scalar_one()
    urls = item_urls(db, [g[0] for g in groups] + [a[0] for a in as_image])
    return {"groups": groups, "as_image": as_image, "sold": sold,
            "discounts": discounts, "urls": urls}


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
        (count(select(func.count()).select_from(DiscountItem).where(DiscountItem.item_id == item_id)), "discount", "discounts"),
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


def free_albums(db: Session, removed: bool | None = False) -> list[Item]:
    """Music albums whose current price is free, live ones first. removed: True for the removed ones
    only, None for all."""
    from app.models import Price
    free = select(Price.item_id).where(Price.is_active.is_(True), Price.price_kind == "fresh",
                                       Price.access_model == "free")
    stmt = (select(Item).join(Collection, Collection.item_id == Item.id)
            .where(Collection.kind == "album", Item.deleted_at.is_(None), Item.id.in_(free)))
    if removed is not None:
        stmt = stmt.where((Item.status == "archived") if removed else (Item.status != "archived"))
    return list(db.execute(stmt.order_by(Item.status != "published", Item.title)).scalars())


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


# ---------- free videos ----------

def free_playlists(db: Session, area_id: int, removed: bool = False) -> list[tuple[Item, int]]:
    """A section's free video playlists, with how many videos each has. Live ones first.
    removed: the removed ones instead."""
    counts = (select(Membership.collection_item_id.label("cid"), func.count().label("n"))
              .join(Item, Item.id == Membership.item_id).where(Item.deleted_at.is_(None))
              .group_by(Membership.collection_item_id).subquery())
    return [tuple(r) for r in db.execute(
        select(Item, func.coalesce(counts.c.n, 0)).join(Collection, Collection.item_id == Item.id)
        .outerjoin(counts, counts.c.cid == Item.id)
        .where(Collection.kind == "video_playlist", Collection.area_id == area_id, Item.deleted_at.is_(None),
               (Item.status == "archived") if removed else (Item.status != "archived"))
        .order_by(Item.status != "published", Item.title)).all()]


def free_videos(db: Session, area_id: int, playlist_id: int | None = None, q: str = "") -> list[dict]:
    """A section's free videos: the YouTube videos in its free video playlists, in playlist order.
    Each row has the video, its media, its playlist, the playlist's main guru and main category."""
    playlists = {p.id: p for p, _ in free_playlists(db, area_id)}
    if playlist_id:
        playlists = {k: v for k, v in playlists.items() if k == playlist_id}
    if not playlists:
        return []
    stmt = (select(Item, Media, Membership.collection_item_id).join(Media, Media.item_id == Item.id)
            .join(Membership, Membership.item_id == Item.id)
            .where(Membership.collection_item_id.in_(list(playlists)), Item.deleted_at.is_(None),
                   Media.media_type == "video"))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    rows = db.execute(stmt.order_by(Membership.collection_item_id, Membership.display_order, Item.id)).all()
    teachers = dict(db.execute(
        select(ItemContributor.item_id, Contributor.display_name)
        .join(Contributor, Contributor.id == ItemContributor.contributor_id)
        .join(DimRole, DimRole.id == ItemContributor.role_id)
        .where(ItemContributor.item_id.in_(list(playlists)), DimRole.code == "primary")).all())
    forms = dict(db.execute(
        select(ItemCategory.item_id, DimCategory.label).join(DimCategory, DimCategory.id == ItemCategory.category_id)
        .where(ItemCategory.item_id.in_(list(playlists)), ItemCategory.is_primary.is_(True))).all())
    ordered = sorted(rows, key=lambda r: (playlists[r[2]].title.lower(), r[2]))
    return [{"video": video, "media": media, "playlist": playlists[pid], "teacher": teachers.get(pid),
             "category": forms.get(pid)} for video, media, pid in ordered]


# ---------- an album's videos ----------
# A music album can have videos (cnt_item_media role 'video'), in order. They are YouTube links and
# free to watch; buying an album buys its tracks.

def album_videos(db: Session, album_id: int) -> list[tuple[ItemMedia, Item, Media]]:
    return [tuple(r) for r in db.execute(
        select(ItemMedia, Item, Media).join(Item, Item.id == ItemMedia.media_id)
        .join(Media, Media.item_id == ItemMedia.media_id)
        .where(ItemMedia.item_id == album_id, ItemMedia.role == "video", Item.deleted_at.is_(None))
        .order_by(ItemMedia.display_order, ItemMedia.media_id)).all()]


def _album_video_links(db: Session, album_id: int) -> list[ItemMedia]:
    links = list(db.execute(select(ItemMedia).where(ItemMedia.item_id == album_id, ItemMedia.role == "video")
                            .order_by(ItemMedia.display_order, ItemMedia.media_id)).scalars())
    for position, link in enumerate(links, start=1):
        link.display_order = position
    return links


def add_album_video(db: Session, album: Item, actor: Account, title: str | None, url: str | None) -> Item:
    """A new YouTube video on the album. It is live with the album when the album is live."""
    from app.catalogue import YOUTUBE
    from app.publishing import india_now
    if collection_kind(db, album.id) != "album":
        raise ValidationError("Videos are added to a music album here.")
    url = (url or "").strip()
    if not YOUTUBE.match(url):
        raise ValidationError("Give a YouTube link (https://www.youtube.com/...). An album's videos are free, "
                              "so they are on YouTube.")
    live = album.status == "published"
    video = create_item(db, actor, "media", title or "", status="published" if live else "draft")
    video.published_from = india_now() if live else None
    db.add(Media(item_id=video.id, media_type="video", source="youtube", external_ref=url[:500]))
    db.flush()
    order = len(_album_video_links(db, album.id)) + 1
    db.add(ItemMedia(item_id=album.id, media_id=video.id, role="video", display_order=order))
    db.flush()
    log_change(db, video, actor, {"title": (None, video.title), "link": (None, url)}, action="create")
    log_change(db, album, actor, {"videos": (None, video.title)})
    db.commit()
    return video


def remove_album_video(db: Session, album: Item, actor: Account, video_id: int) -> None:
    link = db.get(ItemMedia, (album.id, video_id, "video"))
    if link is None:
        raise ValidationError("That video is not on this album.")
    db.delete(link)
    db.flush()
    _album_video_links(db, album.id)
    log_change(db, album, actor, {"videos": (db.get(Item, video_id).title, None)})
    db.commit()


def move_album_video(db: Session, album: Item, actor: Account, video_id: int, direction: str) -> None:
    links = _album_video_links(db, album.id)
    index = next((i for i, link in enumerate(links) if link.media_id == video_id), None)
    target = move_in(links, index, direction, "That video is not on this album.")
    if target is not None:
        for position, link in enumerate(links, start=1):
            link.display_order = position
        log_change(db, album, actor, {"video order": (index + 1, target + 1)})
    db.commit()
