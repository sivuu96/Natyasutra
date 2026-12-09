"""The Photo gallery and the Video gallery (2026-12-07).

Each gallery is a page of the site made of sections, such as "Kerala Folk Art Forms" or "First
Anniversary Celebration". A section is a collection (cnt_collection.kind photo_gallery or
video_gallery) with its own title, descriptions, event dates, publish state and search-engine text,
and its place on the gallery page (sort_order, lower first; a new section goes to the top, as the
old site showed its newest first).

A section holds photos, or videos, in order (cnt_membership), each with a title and a description
(the media item's title and short description). A photo is uploaded from the computer to file
storage (app/uploads.py), or added by its picture's link. A video is a YouTube link or an Instagram reel.
The old site's galleries (tb_pgallery, tb_vgallery) are the sections.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import items
from app.content import ValidationError, log_change, move_in, require_text
from app.models import Account, Collection, Item, ItemMedia, Media, Membership

KINDS = ("photo_gallery", "video_gallery")
PATHS = {"photo_gallery": "/photo-gallery", "video_gallery": "/video-gallery"}
INSTAGRAM = re.compile(r"^https://(www\.)?instagram\.com/(reel|reels|p|tv)/[A-Za-z0-9_-]+/?(\?.*)?$")
PICTURE = re.compile(r"^https://[^\s<>\"]+$")


@dataclass
class Section:
    item: Item
    collection: Collection
    count: int
    live_count: int
    cover: Media | None


def sections(db: Session, kind: str) -> list[Section]:
    """A gallery's sections in their order on the page (removed ones last)."""
    rows = db.execute(select(Item, Collection).join(Collection, Collection.item_id == Item.id)
                      .where(Collection.kind == kind, Item.deleted_at.is_(None))).all()
    ids = [i.id for i, _ in rows] or [0]
    counts = dict(db.execute(select(Membership.collection_item_id, func.count())
                             .join(Item, Item.id == Membership.item_id)
                             .where(Membership.collection_item_id.in_(ids), Item.deleted_at.is_(None))
                             .group_by(Membership.collection_item_id)).all())
    live = dict(db.execute(select(Membership.collection_item_id, func.count())
                           .join(Item, Item.id == Membership.item_id)
                           .where(Membership.collection_item_id.in_(ids), Item.deleted_at.is_(None),
                                  Item.status == "published")
                           .group_by(Membership.collection_item_id)).all())
    covers = _covers(db, ids)
    result = [Section(i, c, counts.get(i.id, 0), live.get(i.id, 0), covers.get(i.id)) for i, c in rows]
    result.sort(key=lambda s: (s.item.status == "archived",
                               s.collection.sort_order if s.collection.sort_order is not None else 10**6,
                               -s.item.id))
    return result


def _covers(db: Session, ids: list[int]) -> dict[int, Media]:
    """Each section's cover: its cover picture, else its first photo."""
    found: dict[int, Media] = {}
    for item_id, media in db.execute(select(ItemMedia.item_id, Media).join(Media, Media.item_id == ItemMedia.media_id)
                                     .where(ItemMedia.item_id.in_(ids), ItemMedia.role == "cover")).all():
        found.setdefault(item_id, media)
    for collection_id, media in db.execute(
            select(Membership.collection_item_id, Media).join(Media, Media.item_id == Membership.item_id)
            .where(Membership.collection_item_id.in_(ids)).order_by(Membership.display_order)).all():
        found.setdefault(collection_id, media)
    return found


def _renumber(db: Session, kind: str, ordered: list[int]) -> None:
    for place, item_id in enumerate(ordered, start=1):
        collection = db.get(Collection, item_id)
        if collection.sort_order != place:
            collection.sort_order = place


def create_section(db: Session, actor: Account, kind: str, title: str) -> Item:
    """A new section, Not live, at the top of its gallery."""
    if kind not in KINDS:
        raise ValidationError("Unknown gallery.")
    item = items.create_collection(db, actor, kind, title)
    others = [s.item.id for s in sections(db, kind) if s.item.id != item.id]
    _renumber(db, kind, [item.id] + others)
    db.commit()
    return item


def move_section(db: Session, actor: Account, item: Item, direction: str) -> None:
    collection = db.get(Collection, item.id)
    if collection is None or collection.kind not in KINDS:
        raise ValidationError("That is not a gallery section.")
    ordered = [s.item.id for s in sections(db, collection.kind)]
    index = ordered.index(item.id) if item.id in ordered else None
    other = move_in(ordered, index, direction)
    if other is None:
        return
    _renumber(db, collection.kind, ordered)
    log_change(db, item, actor, {"place in the gallery": (index + 1, other + 1)})
    db.commit()


def video_source(url: str) -> str:
    """'youtube' or 'instagram' for a link a video gallery takes; anything else is refused."""
    from app.catalogue import YOUTUBE
    if YOUTUBE.match(url):
        return "youtube"
    if INSTAGRAM.match(url):
        return "instagram"
    raise ValidationError("Give a YouTube link (https://www.youtube.com/...) or an Instagram reel "
                          "(https://www.instagram.com/reel/...).")


def _check_link(kind: str, url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValidationError("Give the photo's link." if kind == "photo_gallery" else "Give the video's link.")
    if len(url) > 500:
        raise ValidationError("That link is too long (500 characters at most).")
    if kind == "photo_gallery":
        if not PICTURE.match(url):
            raise ValidationError("Give the picture's address, starting with https://.")
        return "external"
    return video_source(url)


def _section(db: Session, section: Item) -> Collection:
    collection = db.get(Collection, section.id)
    if collection is None or collection.kind not in KINDS:
        raise ValidationError("That is not a gallery section.")
    return collection


def add(db: Session, actor: Account, section: Item, url: str | None, title: str | None,
        description: str | None) -> Item:
    """A new photo or video at the end of the section. It is live with the section when the section is live."""
    from app.publishing import india_now
    from app import uploads
    kind = _section(db, section).kind
    url = (url or "").strip()
    if kind == "photo_gallery" and url.startswith(uploads.UPLOADED):
        where = uploads.media_columns(uploads.claim(url))
    else:
        where = {"source": _check_link(kind, url), "external_ref": url}
    title = require_text(title, "Title", 255)
    description = (description or "").strip()
    if len(description) > 500:
        raise ValidationError("Please keep the description to 500 characters.")
    live = section.status == "published"
    member = items.create_item(db, actor, "media", title, status="published" if live else "draft")
    member.published_from = india_now() if live else None
    member.short_description = description or None
    photo = kind == "photo_gallery"
    db.add(Media(item_id=member.id, media_type="photo" if photo else "video", alt_text=title if photo else None,
                 **where))
    order = (db.execute(select(func.max(Membership.display_order))
                        .where(Membership.collection_item_id == section.id)).scalar() or 0) + 1
    db.add(Membership(collection_item_id=section.id, item_id=member.id, display_order=order))
    db.flush()
    log_change(db, member, actor, {"title": (None, title), "link": (None, url)}, action="create")
    log_change(db, section, actor, {"members": (None, title)})
    db.commit()
    return member


def update(db: Session, actor: Account, section: Item, member_id: int, title: str | None,
           description: str | None, url: str | None = None) -> dict:
    """A photo's or video's title, description and link, changed in place."""
    kind = _section(db, section).kind
    if db.get(Membership, (section.id, member_id)) is None:
        raise ValidationError("That is not in this section.")
    member = db.get(Item, member_id)
    media = db.get(Media, member_id)
    title = require_text(title, "Title", 255)
    description = (description or "").strip() or None
    if description and len(description) > 500:
        raise ValidationError("Please keep the description to 500 characters.")
    changed: dict = {}
    if member.title != title:
        changed["title"] = (member.title, title)
        member.title = title
        if media is not None and media.media_type == "photo":
            media.alt_text = title
    if member.short_description != description:
        changed["description"] = (member.short_description, description)
        member.short_description = description
    url = (url or "").strip()
    if url and media is not None and url != (media.external_ref or ""):
        if media.source == "upload":
            raise ValidationError("An uploaded file's link can't be changed here.")
        source = _check_link(kind, url)
        changed["link"] = (media.external_ref, url)
        media.external_ref, media.source = url, source
    if changed:
        log_change(db, member, actor, changed)
    db.commit()
    return changed


def picture_url(media: Media | None) -> str | None:
    """A picture's address to show it in the admin (its small web size, for a stored file); None for a
    file still only on the old server."""
    from app import uploads
    if media is None:
        return None
    if media.storage_key and media.width:  # uploaded, or an old site's file copied to storage
        return uploads.view_url(media.storage_key, uploads.WIDTHS[0])
    ref = media.external_ref or ""
    return ref if ref.startswith("https://") else None


def youtube_thumb(url: str | None) -> str | None:
    """The YouTube picture for a video link, to show it in the admin."""
    match = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", url or "")
    return f"https://i.ytimg.com/vi/{match.group(1)}/mqdefault.jpg" if match else None
