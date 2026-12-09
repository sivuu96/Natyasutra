"""Products and the media library. Collections (albums, galleries, projects) use app/items.py.

Products: a book, a planner or merchandise. Needs a stock code (SKU) and a price to go live, and
should have a cover image. Delivery is handled on the order (Sales > Shipments).

Media library: every video, track, photo, audio file and document, wherever it is used. Most are
added by link (YouTube, Vimeo, an embed link or a file link). Photos can also be uploaded from the
computer to file storage (app/uploads.py, 2026-12-09).
"""

from __future__ import annotations

import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import items, pricing
from app.classes import Check
from app.content import ValidationError, log_change
from app.forms import Field, apply
from app.models import Account, DimTrackType, Item, ItemMedia, Media, Membership, Product

YOUTUBE = re.compile(r"^https://(www\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)/")
VIMEO = re.compile(r"^https://(player\.)?vimeo\.com/")


# ---------- products ----------

def product_fields() -> list[Field]:
    return [
        Field("sku", "Stock code (SKU)", required=True, max=40, help="For example NS01/2021. Must be unique."),
        Field("weight_g", "Weight in grams", "int", min=0, max=100000),
        Field("length_mm", "Length in mm", "int", min=0, max=10000),
        Field("breadth_mm", "Breadth in mm", "int", min=0, max=10000),
        Field("height_mm", "Height in mm", "int", min=0, max=10000),
        Field("page_count", "Number of pages (books)", "int", min=0, max=10000),
    ]


def products_query(q: str = "", status: str = ""):
    stmt = select(Item, Product).join(Product, Product.item_id == Item.id).where(Item.kind == "product",
                                                                                 Item.deleted_at.is_(None))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Item.title.like(like), Product.sku.like(like)))
    if status:
        stmt = stmt.where(Item.status == status)
    return stmt.order_by(Item.title)


def get_product(db: Session, item_id: int) -> tuple[Item, Product]:
    item = items.get_item(db, item_id, "product")
    product = db.get(Product, item_id)
    if product is None:
        raise LookupError("product")
    return item, product


def _check_sku(db: Session, sku: str, item_id: int | None) -> str:
    sku = sku.strip().upper()
    stmt = select(Product.item_id).where(Product.sku == sku)
    if item_id:
        stmt = stmt.where(Product.item_id != item_id)
    if db.execute(stmt).first():
        raise ValidationError("Another product already has that stock code.")
    return sku


def create_product(db: Session, actor: Account, title: str, sku: str) -> Item:
    if not (sku or "").strip():
        raise ValidationError("Please fill in the stock code (SKU).")
    sku = _check_sku(db, sku, None)
    item = items.create_item(db, actor, "product", title)
    db.add(Product(item_id=item.id, sku=sku))
    log_change(db, item, actor, {"title": (None, item.title), "sku": (None, sku)}, action="create")
    db.commit()
    return item


def update_product_facts(db: Session, actor: Account, item: Item, product: Product, data: dict) -> dict:
    data["sku"] = _check_sku(db, data["sku"], item.id)
    return apply(product, data)


def product_checks(db: Session, item: Item, product: Product) -> list[Check]:
    has_cover = db.execute(select(ItemMedia.item_id).where(ItemMedia.item_id == item.id,
                                                           ItemMedia.role == "cover")).first() is not None
    return [
        Check("Has a stock code", bool(product.sku), True, "Add it on the Details tab."),
        Check("Has a price", pricing.has_price(db, item.id), True, "Set it on the Pricing tab."),
        Check("Has a description", bool((item.short_description or "").strip()) or bool(items.description_text(db, item.id)),
              False, "Describe the product on the Details tab."),
        Check("Has a cover image", has_cover, False, "Add one on the Images tab."),
        Check("Has a dollar price", pricing.has_dollar_price(db, item.id), False,
              "Without it, customers abroad can't buy it."),
        Check("Has its weight", product.weight_g is not None, False, "Needed to work out delivery."),
    ]


# ---------- media library ----------

def media_query(q: str = "", media_type: str = "", source: str = "", status: str = "", unused: bool = False):
    stmt = select(Item, Media).join(Media, Media.item_id == Item.id).where(Item.deleted_at.is_(None))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Item.title.like(like), Media.external_ref.like(like)))
    if media_type:
        stmt = stmt.where(Media.media_type == media_type)
    if source:
        stmt = stmt.where(Media.source == source)
    if status:
        stmt = stmt.where(Item.status == status)
    if unused:
        stmt = stmt.where(Item.id.not_in(select(Membership.item_id)), Item.id.not_in(select(ItemMedia.media_id)))
    return stmt.order_by(Item.id.desc())


def use_counts(db: Session, ids: list[int]) -> dict[int, int]:
    counts = dict(db.execute(select(Membership.item_id, func.count()).where(Membership.item_id.in_(ids or [0]))
                             .group_by(Membership.item_id)).all())
    for media_id, count in db.execute(select(ItemMedia.media_id, func.count()).where(ItemMedia.media_id.in_(ids or [0]))
                                      .group_by(ItemMedia.media_id)).all():
        counts[media_id] = counts.get(media_id, 0) + count
    return counts


def media_fields(db: Session) -> list[Field]:
    from app.fmt import MEDIA_SOURCES, MEDIA_TYPES
    tracks = {t.id: t.label for t in db.execute(select(DimTrackType).order_by(DimTrackType.sort_order)).scalars()}
    sources = {k: v for k, v in MEDIA_SOURCES.items() if k != "upload"}
    return [
        Field("media_type", "What it is", "choice", required=True, choices=MEDIA_TYPES),
        Field("source", "Where it is", "choice", required=True, choices=sources),
        Field("external_ref", "Link", "url", required=True, max=500,
              help="The YouTube or Vimeo address, the player link, or the file's address. Starts with https://."),
        Field("alt_text", "Description for people who can't see it", max=255,
              help="Needed for photos. Read aloud by screen readers."),
        Field("duration_s", "Length in seconds", "int", min=0, max=1000000),
        Field("track_type_id", "Track type (music)", "choice", choices=tracks),
    ]


def check_link(source: str, url: str) -> None:
    if source == "youtube" and not YOUTUBE.match(url):
        raise ValidationError("That is not a YouTube link. It should start with https://www.youtube.com/ or https://youtu.be/.")
    if source == "vimeo" and not VIMEO.match(url):
        raise ValidationError("That is not a Vimeo link. It should start with https://vimeo.com/ or https://player.vimeo.com/.")


def create_media(db: Session, actor: Account, title: str, data: dict) -> Item:
    check_link(data["source"], data["external_ref"])
    if data["media_type"] == "photo" and not data.get("alt_text"):
        raise ValidationError("Describe the photo for people who can't see it.")
    item = items.create_item(db, actor, "media", title, status="draft", visibility="public")
    db.add(Media(item_id=item.id, **{k: v for k, v in data.items()}))
    log_change(db, item, actor, {"title": (None, item.title), "link": (None, data["external_ref"])}, action="create")
    db.commit()
    return item


def upload_photo(db: Session, actor: Account, title: str, key: str, alt_text: str) -> Item:
    """A photo uploaded from the computer into the library (app/uploads.py). Starts Not live."""
    from app import uploads
    from app.content import require_text
    title = require_text(title, "Title", 255)
    alt_text = require_text(alt_text, "Description for people who can't see it", 255)
    if not (key or "").startswith(uploads.UPLOADED):
        raise ValidationError("Please upload a photo first.")
    picture = uploads.claim(key)
    item = items.create_item(db, actor, "media", title, status="draft", visibility="public")
    db.add(Media(item_id=item.id, media_type="photo", alt_text=alt_text, **uploads.media_columns(picture)))
    log_change(db, item, actor, {"title": (None, item.title), "file": (None, picture.key)}, action="create")
    db.commit()
    return item


def get_media(db: Session, item_id: int) -> tuple[Item, Media]:
    item = items.get_item(db, item_id, "media")
    media = db.get(Media, item_id)
    if media is None:
        raise LookupError("media")
    return item, media


def update_media(db: Session, actor: Account, item: Item, media: Media, title: str, data: dict) -> dict:
    """Title and file details. Saving never publishes: that is the Publish card."""
    from app.content import require_text
    if media.source == "upload":
        data.pop("source", None)
        data.pop("external_ref", None)
    else:
        check_link(data["source"], data["external_ref"])
    title = require_text(title, "Title", 255)
    changed = apply(media, data)
    if item.title != title:
        changed["title"] = (item.title, title)
        item.title = title
    log_change(db, item, actor, changed)
    if "source" in changed and media.media_type == "video":
        from app.classes import sync_trailers
        db.flush()
        sync_trailers(db, item.id)
    db.commit()
    return changed


# ---------- search ----------

def search(db: Session, q: str, limit: int = 40) -> dict:
    """What the search page lists for the catalogue.

    Classes match on their title or on anyone credited on them, so a guru's name finds their classes.
    Videos, tracks and photos are only counted: their titles often repeat a guru's name and crowd out
    the classes, so the page links to the media library for them instead.
    """
    from app.classes import class_facts
    from app.models import Collection, Contributor, ItemContributor
    like = f"%{q.strip()}%"
    credited = (select(ItemContributor.item_id).join(Contributor, Contributor.id == ItemContributor.contributor_id)
                .where(Contributor.display_name.like(like)))
    classes = list(db.execute(
        select(Item).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "programme", Item.deleted_at.is_(None),
               or_(Item.title.like(like), Item.id.in_(credited)))
        .order_by((Item.status == "archived"), Item.title).limit(limit)).scalars())
    facts = class_facts(db, [c.id for c in classes])
    others = list(db.execute(
        select(Item).outerjoin(Collection, Collection.item_id == Item.id)
        .where(Item.deleted_at.is_(None), Item.kind != "media",
               or_(Collection.kind.is_(None), Collection.kind != "programme"),
               or_(Item.title.like(like), Item.id.in_(credited)))
        .order_by(Item.title).limit(limit)).scalars())
    media = db.execute(select(func.count()).select_from(Item)
                       .where(Item.kind == "media", Item.deleted_at.is_(None), Item.title.like(like))).scalar_one()
    return {"classes": [(c, facts[c.id].teacher) for c in classes], "others": others, "media": media}
