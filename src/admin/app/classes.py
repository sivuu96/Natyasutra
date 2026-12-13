"""Classes: a programme with its teacher, videos, prices and the rules for going live.

Business rules enforced here:
- A class can only go live if it has a teacher, at least one live video, and a price.
  The other checks (description, trailer, dollar price, cover image) are recommended, not required.
- A dance or music class is never free (app/pricing.py; a Beyond Dance series can be, twelfth review). Paid is a property of the class, not of its videos: its
  lessons are on Vimeo and only buyers watch them. Its only free part is its trailers: the class's
  YouTube videos, as many as it needs. So a video in a class is a trailer exactly when it is on
  YouTube; cnt_membership.is_preview is kept in step with that (sync_trailers), for the site.
- Prices need the price.update permission (app/perms.py). Prices themselves are in app/pricing.py.
- Every change is written to the history, with who made it and what it was before.

Sections: every class sits in one section (dim_class_area): Dance classes, Music classes, Beyond Dance (code culture),
and any a superadmin adds in Settings > Lists. A section says which categories its classes
use, so a dance class picks a dance form and a music class a music style. A class is also a class, a
workshop or a webinar. Workshops and webinars are listed together in Workshops, with how people
attend: online, in person or hybrid. Workshops and webinars can be free; classes never are. Free
videos are free video playlists (app/items.py). Going live is the Publish card (app/publishing.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.content import (STATUS_LABELS, VISIBILITY_LABELS, ValidationError, log_change, move_in, require_choice,
                         require_text)
from app import pricing, richtext
from app.items import (create_item, description_text, get_collection, link_media, linked_media,
                       move_media, new_media_for, next_member_position, renumber,
                       set_description, status_following, unique_slug, unlink_media, unlink_member)
from app.fmt import inr
from app.models import (
    Account, Collection, Contributor, ContentSection, DimCategory, DimClassArea, DimLevel, DimRole,
    DimSectionType, Item, ItemCategory, ItemContributor, ItemMedia, Latest, Media, Membership, Price,
)

FORMAT_LABELS = {"class": "Class", "workshop": "Workshop", "webinar": "Webinar"}
EVENT_FORMATS = ("workshop", "webinar")
MODE_LABELS = {"online": "Online", "in_person": "In person", "hybrid": "Hybrid"}
WHEN_LABELS = {"upcoming": "Upcoming or on now", "past": "Finished", "undated": "No dates yet"}

ACCESS_LABELS = pricing.ACCESS_LABELS
PERIOD_UNITS = pricing.PERIOD_UNITS


@dataclass
class Check:
    label: str
    ok: bool
    blocking: bool
    help: str


# ---------- lookups ----------

def get_class(db: Session, item_id: int) -> Item:
    """A class, workshop or webinar that isn't deleted. LookupError otherwise."""
    return get_collection(db, item_id, "programme")[0]


def deleted_class(db: Session, item_id: int) -> dict | None:
    """A deleted class, workshop or webinar, for its read-only page: what it was, who was credited, and how
    many bought it and still have it. None when there is no such deleted class."""
    from app.models import Entitlement, Order, OrderItem
    from app import items as items_svc
    from app import sales
    item = db.get(Item, item_id)
    collection = db.get(Collection, item_id) if item is not None else None
    if item is None or item.deleted_at is None or collection is None or collection.kind != "programme":
        return None
    sold = db.execute(select(func.count(func.distinct(Order.id)), func.count(func.distinct(Order.account_id)))
                      .join(OrderItem, OrderItem.order_id == Order.id)
                      .where(OrderItem.item_id == item_id, sales.paid_for())).one()
    now = datetime.utcnow()
    still = db.execute(select(func.count(func.distinct(Entitlement.account_id))).where(
        Entitlement.item_id == item_id, Entitlement.status == "active",
        or_(Entitlement.access_end.is_(None), Entitlement.access_end > now))).scalar_one()
    return {"item": item, "collection": collection,
            "area": db.get(DimClassArea, collection.area_id) if collection.area_id else None,
            "credits": items_svc.credits(db, item_id),
            "categories": [c.label for c in db.execute(
                select(DimCategory).join(ItemCategory, ItemCategory.category_id == DimCategory.id)
                .where(ItemCategory.item_id == item_id).order_by(DimCategory.label)).scalars()],
            "orders_count": int(sold[0] or 0), "buyers_count": int(sold[1] or 0), "still_watching": int(still or 0),
            "format_labels": FORMAT_LABELS}


def areas(db: Session, active_only: bool = True) -> list[DimClassArea]:
    stmt = select(DimClassArea).order_by(DimClassArea.sort_order, DimClassArea.label)
    if active_only:
        stmt = stmt.where(DimClassArea.is_active.is_(True))
    return list(db.execute(stmt).scalars())


def area_by_code(db: Session, code: str) -> DimClassArea | None:
    return db.execute(select(DimClassArea).where(DimClassArea.code == code)).scalars().first()


def free_items():
    """Ids of items whose current price is free."""
    return select(Price.item_id).where(Price.is_active.is_(True), Price.price_kind == "fresh",
                                       Price.access_model == "free")


def _collection(db: Session, item_id: int) -> Collection:
    return db.get(Collection, item_id)


def _teacher(db: Session, item_id: int) -> Contributor | None:
    return db.execute(
        select(Contributor).join(ItemContributor, ItemContributor.contributor_id == Contributor.id)
        .join(DimRole, DimRole.id == ItemContributor.role_id)
        .where(ItemContributor.item_id == item_id, DimRole.code == "primary")
    ).scalars().first()


def _primary_category(db: Session, item_id: int) -> DimCategory | None:
    return db.execute(
        select(DimCategory).join(ItemCategory, ItemCategory.category_id == DimCategory.id)
        .where(ItemCategory.item_id == item_id, ItemCategory.is_primary.is_(True))
    ).scalars().first()


def live_videos(db: Session, item_id: int) -> list[Item]:
    return list(db.execute(
        select(Item).join(Membership, Membership.item_id == Item.id)
        .where(Membership.collection_item_id == item_id, Item.kind == "media",
               Item.deleted_at.is_(None))
        .order_by(Membership.display_order, Item.id)
    ).scalars())


# ---------- money and wording (prices live in app/pricing.py) ----------

money = inr
price_text = pricing.price_text
price_summary = pricing.price_summary
active_prices = pricing.active_prices


# ---------- facts about many classes at once ----------

@dataclass
class Facts:
    teacher: str | None = None
    teacher_id: int | None = None
    videos: int = 0
    lessons: int = 0  # paid lessons, on Vimeo: what the class lists count
    live_videos: int = 0
    trailers: int = 0
    has_price: bool = False
    has_usd: bool = False
    price: str = "No price yet"
    has_description: bool = False
    has_cover: bool = False


def class_facts(db: Session, ids: list[int]) -> dict[int, Facts]:
    """Everything the checklist and the list need, for many classes, in a fixed number of queries."""
    facts = {i: Facts() for i in ids}
    if not ids:
        return facts
    for item_id, cid, name in db.execute(
            select(ItemContributor.item_id, Contributor.id, Contributor.display_name)
            .join(Contributor, Contributor.id == ItemContributor.contributor_id)
            .join(DimRole, DimRole.id == ItemContributor.role_id)
            .where(ItemContributor.item_id.in_(ids), DimRole.code == "primary")):
        facts[item_id].teacher, facts[item_id].teacher_id = name, cid
    for cid, total, live, trailers, lessons in db.execute(
            select(Membership.collection_item_id, func.count(),
                   func.sum(case((Item.status == "published", 1), else_=0)),
                   func.sum(case((Media.source == "youtube", 1), else_=0)),
                   func.sum(case((Media.source == "vimeo", 1), else_=0)))
            .join(Item, Item.id == Membership.item_id)
            .join(Media, Media.item_id == Item.id)
            .where(Membership.collection_item_id.in_(ids), Item.kind == "media", Item.deleted_at.is_(None))
            .group_by(Membership.collection_item_id)):
        facts[cid].videos, facts[cid].live_videos, facts[cid].trailers = total, int(live or 0), int(trailers or 0)
        facts[cid].lessons = int(lessons or 0)
    prices: dict[int, list[Price]] = {}
    for price in db.execute(select(Price).where(Price.item_id.in_(ids), Price.is_active.is_(True))
                            .order_by(Price.price_kind, Price.id)).scalars():
        prices.setdefault(price.item_id, []).append(price)
    for item_id, rows in prices.items():
        fresh = next((p for p in rows if p.price_kind == "fresh"), None)
        if fresh is None:
            continue
        f = facts[item_id]
        f.has_price = fresh.access_model == "free" or Decimal(fresh.price_inr or 0) > 0
        f.has_usd = fresh.access_model == "free" or fresh.price_usd is not None
        f.price = price_text(fresh)
        renewal = next((p for p in rows if p.price_kind == "renewal"), None)
        if renewal is not None:
            f.price += f", renew for {pricing.amounts(renewal)}"
    for item_id, short in db.execute(select(Item.id, Item.short_description).where(Item.id.in_(ids))):
        facts[item_id].has_description = bool((short or "").strip())
    for (item_id,) in db.execute(
            select(ContentSection.item_id).join(DimSectionType, DimSectionType.id == ContentSection.section_type_id)
            .where(ContentSection.item_id.in_(ids), DimSectionType.code == "description")):
        facts[item_id].has_description = True
    for (item_id,) in db.execute(select(ItemMedia.item_id).where(ItemMedia.item_id.in_(ids),
                                                                 ItemMedia.role == "home")):
        facts[item_id].has_cover = True  # the class thumbnail: the class's picture on its card
    return facts


def checks_from(f: Facts, collection: Collection | None = None) -> list[Check]:
    event = [] if collection is None or collection.format not in EVENT_FORMATS else [
        Check("Says online, in person or hybrid", collection.delivery_mode is not None, False,
              "Choose how people attend on the Details tab."),
        Check("Has its dates", collection.starts_at is not None, False,
              "Add its dates on the Details tab."),
    ]
    return event + [
        Check("Has a teacher", f.teacher_id is not None, True,
              "Add the teacher on the Details tab."),
        Check("Has at least one live video", f.live_videos > 0, True,
              "Add a video on the Videos tab, and make sure it is live."),
        Check("Has a price", f.has_price, True,
              "Set the price on the Pricing tab."),
        Check("Has a description", f.has_description, False,
              "Write a short description, so visitors know what the class is about."),
        Check("Has a YouTube trailer", f.trailers > 0, False,
              "Add the class's trailer, a YouTube video, on the Videos tab. A class can have several."),
        Check("Has a dollar price", f.has_usd, False,
              "Without a dollar price, customers abroad can't buy this class. Add it on the Pricing tab."),
        Check("Has a class thumbnail", f.has_cover, False,
              "Add the class thumbnail, its picture on cards, on the Images tab."),
    ]


# ---------- publish checklist ----------

def checklist(db: Session, item_id: int) -> list[Check]:
    return checks_from(class_facts(db, [item_id])[item_id], _collection(db, item_id))


def missing_for_publish(checks: list[Check]) -> list[str]:
    return [c.label for c in checks if c.blocking and not c.ok]


# ---------- lists ----------

@dataclass
class ClassRow:
    item: Item
    teacher: str | None
    price: str
    video_count: int
    ready: bool
    missing: list[str]
    category: str | None = None
    collection: Collection | None = None
    area: str | None = None
    free: bool = False
    bundle: bool = False  # a priced collection of classes, listed with the classes it sells

    @property
    def link(self) -> str:
        return f"/collections/{self.item.id}" if self.bundle else f"/classes/{self.item.id}"


def _list_order(item: Item) -> tuple:
    """The class list's order: newest published first, then the rest (not live, or no known date),
    most recently edited first."""
    dated = item.status == "published" and item.published_from is not None
    return (not dated, -(item.published_from.timestamp() if dated else 0),
            -((item.updated_at or datetime(1970, 1, 2)).timestamp()), -item.id)


def list_classes(db: Session, q: str = "", status: str = "", attention_only: bool = False,
                 limit: int | None = None, category_id: int | None = None, teacher_id: int | None = None,
                 free_only: bool = False, area_id: int | None = None, formats: tuple[str, ...] | None = None,
                 mode: str = "", when: str = "", latest_only: bool = False,
                 with_bundles: bool = False, paid_only: bool = False) -> list[ClassRow]:
    """Classes for a list. area_id: one section (0 means classes in no section). formats: class,
    workshop, webinar. mode: online, in_person, hybrid. when: upcoming, past, undated.
    with_bundles: also the bundles (priced collections of classes) whose classes are in the section,
    marked as bundles (review, 2026-12-12: no separate Bundles page). paid_only: not the free ones, which
    are listed under Free (a section's list, review 2026-12-12)."""
    deleted = status == "deleted"  # the Deleted tab: kept with their sales, opened read-only (review, 2026-12-13)
    stmt = (select(Item).join(Collection, Collection.item_id == Item.id)
            .where(Item.kind == "collection", Collection.kind == "programme",
                   Item.deleted_at.is_not(None) if deleted else Item.deleted_at.is_(None)))
    if area_id == 0:
        stmt = stmt.where(Collection.area_id.is_(None))
    elif area_id:
        stmt = stmt.where(Collection.area_id == area_id)
    if formats:
        stmt = stmt.where(Collection.format.in_(formats))
    if mode in MODE_LABELS:
        stmt = stmt.where(Collection.delivery_mode == mode)
    now = datetime.utcnow()
    if when == "upcoming":
        stmt = stmt.where(func.coalesce(Collection.ends_at, Collection.starts_at) >= now)
    elif when == "past":
        stmt = stmt.where(func.coalesce(Collection.ends_at, Collection.starts_at) < now)
    elif when == "undated":
        stmt = stmt.where(Collection.starts_at.is_(None), Collection.ends_at.is_(None))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if deleted:
        pass
    elif status in STATUS_LABELS:
        stmt = stmt.where(Item.status == status)
    else:  # removed classes show only when asked for
        stmt = stmt.where(Item.status != "archived")
    if category_id:
        stmt = stmt.where(Item.id.in_(select(ItemCategory.item_id).where(ItemCategory.category_id == category_id)))
    if teacher_id:
        stmt = stmt.where(Item.id.in_(select(ItemContributor.item_id)
                                      .where(ItemContributor.contributor_id == teacher_id)))
    if free_only:
        stmt = stmt.where(Item.id.in_(free_items()))
    if paid_only:
        stmt = stmt.where(Item.id.not_in(free_items()))
    if latest_only:  # the dance classes Latest shows on the site now (the newest few)
        from app import latest
        stmt = stmt.where(Item.id.in_(latest.on_site_ids(db) or [0]))
    if deleted:  # the most recently deleted first
        stmt = stmt.order_by(Item.deleted_at.desc(), Item.title)
    elif formats and set(formats) <= set(EVENT_FORMATS):  # workshops: the next one first, then the latest past
        stmt = stmt.order_by(Collection.starts_at.is_(None), Collection.starts_at.desc(), Item.id.desc())
    else:
        # newest published first (review 2026-12-12); classes not live, or live with no known date, after
        # them, most recently edited first
        live_date = case((Item.status == "published", Item.published_from), else_=None)
        stmt = stmt.order_by(live_date.is_(None), live_date.desc(), Item.updated_at.desc(), Item.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    items = list(db.execute(stmt).scalars())
    bundle_set: set[int] = set()
    if with_bundles and area_id != 0 and not free_only and not latest_only and not mode and not when and not deleted:
        bundle_items = _bundles_for_list(db, area_id, q, status, category_id, teacher_id)
        bundle_set = {b.id for b in bundle_items}
        if bundle_items:
            items = sorted(items + bundle_items, key=_list_order)
            if limit:
                items = items[:limit]
    facts = class_facts(db, [i.id for i in items])
    categories = dict(db.execute(
        select(ItemCategory.item_id, DimCategory.label).join(DimCategory, DimCategory.id == ItemCategory.category_id)
        .where(ItemCategory.item_id.in_([i.id for i in items] or [0]), ItemCategory.is_primary.is_(True))).all())
    ids = [i.id for i in items] or [0]
    collections = {c.item_id: c for c in db.execute(select(Collection).where(Collection.item_id.in_(ids))).scalars()}
    area_labels = {a.id: a.short_label for a in areas(db, active_only=False)}
    free = set(db.execute(free_items().where(Price.item_id.in_(ids))).scalars())
    rows = []
    for item in items:
        if item.id in bundle_set:
            row = _bundle_row(db, item, f=facts[item.id])
            if attention_only and (row.ready or item.status == "archived"):
                continue
            rows.append(row)
            continue
        f = facts[item.id]
        collection = collections.get(item.id)
        missing = missing_for_publish(checks_from(f, collection))
        row = ClassRow(item=item, teacher=f.teacher, price=f.price, video_count=f.lessons,
                       ready=not missing, missing=missing, category=categories.get(item.id),
                       collection=collection, area=area_labels.get(collection.area_id) if collection else None,
                       free=item.id in free)
        if attention_only and (row.ready or item.status == "archived"):
            continue
        rows.append(row)
    return rows


def bundle_ids(db: Session, area_id: int | None = None) -> list[int]:
    """The bundles a class list shows: collections of classes with a price, in the section when one is
    given (a bundle is in the sections its classes are in)."""
    stmt = (select(Item.id).join(Collection, Collection.item_id == Item.id)
            .where(Item.kind == "collection", Collection.kind == "collection", Item.deleted_at.is_(None),
                   Item.id.in_(select(Price.item_id).where(Price.price_kind == "fresh", Price.is_active.is_(True)))))
    if area_id:
        member_class = select(Membership.collection_item_id).join(
            Collection, Collection.item_id == Membership.item_id).where(Collection.area_id == area_id)
        stmt = stmt.where(Item.id.in_(member_class))
    return list(db.execute(stmt).scalars())


def _bundles_for_list(db: Session, area_id, q, status, category_id, teacher_id) -> list[Item]:
    ids = bundle_ids(db, area_id)
    if not ids:
        return []
    stmt = select(Item).where(Item.id.in_(ids))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    stmt = stmt.where(Item.status == status) if status in STATUS_LABELS else stmt.where(Item.status != "archived")
    members = select(Membership.collection_item_id)
    if category_id:  # a bundle's art form and teacher are its classes'
        stmt = stmt.where(Item.id.in_(members.where(Membership.item_id.in_(
            select(ItemCategory.item_id).where(ItemCategory.category_id == category_id)))))
    if teacher_id:
        stmt = stmt.where(Item.id.in_(members.where(Membership.item_id.in_(
            select(ItemContributor.item_id).where(ItemContributor.contributor_id == teacher_id)))))
    return list(db.execute(stmt).scalars())


def _bundle_row(db: Session, item: Item, f: Facts) -> ClassRow:
    """A bundle in a class list: its classes' teachers and art forms, how many classes, and whether it
    can be sold."""
    from app import bundles
    sold = [c for _, c in bundles.sold_classes(db, item.id)]
    ids = [c.id for c in sold] or [0]
    teachers = list(dict.fromkeys(db.execute(
        select(Contributor.display_name).join(ItemContributor, ItemContributor.contributor_id == Contributor.id)
        .join(DimRole, DimRole.id == ItemContributor.role_id)
        .where(ItemContributor.item_id.in_(ids), DimRole.code == "primary")).scalars()))
    forms = list(dict.fromkeys(db.execute(
        select(DimCategory.label).join(ItemCategory, ItemCategory.category_id == DimCategory.id)
        .where(ItemCategory.item_id.in_(ids), ItemCategory.is_primary.is_(True))).scalars()))
    missing = bundles.problems(db, item.id)
    return ClassRow(item=item, teacher=", ".join(teachers) or None, price=f.price, video_count=len(sold),
                    ready=not missing, missing=missing, category=", ".join(forms) or None, bundle=True)


def count_attention(db: Session, area_id: int | None = None, formats: tuple[str, ...] | None = None,
                    with_bundles: bool = False, paid_only: bool = False) -> int:
    return len(list_classes(db, attention_only=True, area_id=area_id, formats=formats, with_bundles=with_bundles,
                            paid_only=paid_only))


def count_by_status(db: Session, area_id: int | None = None,
                    formats: tuple[str, ...] | None = None, with_bundles: bool = False,
                    paid_only: bool = False) -> dict[str, int]:
    """How many classes a list holds: 'all' (not removed), 'removed' and 'deleted', before any filter."""
    every = (select(Item.id).join(Collection, Collection.item_id == Item.id)
             .where(Item.kind == "collection", Collection.kind == "programme"))
    if area_id == 0:
        every = every.where(Collection.area_id.is_(None))
    elif area_id:
        every = every.where(Collection.area_id == area_id)
    if formats:
        every = every.where(Collection.format.in_(formats))
    if paid_only:
        every = every.where(Item.id.not_in(free_items()))
    deleted_count = db.execute(select(func.count()).select_from(Item).where(
        Item.id.in_(every), Item.deleted_at.is_not(None))).scalar_one()
    stmt = select(Item.status == "archived", func.count()).where(Item.id.in_(every), Item.deleted_at.is_(None))
    counts = {bool(removed): n for removed, n in db.execute(stmt.group_by(Item.status == "archived")).all()}
    if with_bundles and area_id != 0:
        for removed, n in db.execute(select(Item.status == "archived", func.count())
                                     .where(Item.id.in_(bundle_ids(db, area_id) or [0]))
                                     .group_by(Item.status == "archived")).all():
            counts[bool(removed)] = counts.get(bool(removed), 0) + n
    return {"all": counts.get(False, 0), "removed": counts.get(True, 0), "deleted": deleted_count}


def class_categories(db: Session) -> list[tuple[DimClassArea, list[DimCategory]]]:
    """The categories a class can have, grouped by section: dance forms, music styles, topics."""
    sections = areas(db)
    by_domain: dict[str, list[DimCategory]] = {}
    for c in db.execute(select(DimCategory).where(
            DimCategory.domain.in_([a.category_domain for a in sections] or [""]), DimCategory.is_active.is_(True),
            (DimCategory.domain != "dance") | DimCategory.parent_id.is_not(None))  # not the 'Dance' heading
            .order_by(DimCategory.sort_order, DimCategory.label)).scalars():
        by_domain.setdefault(c.domain, []).append(c)
    return [(a, by_domain.get(a.category_domain, [])) for a in sections]


def class_options(db: Session, keep_area_id: int | None = None) -> dict:
    """keep_area_id: the class's own section, offered even if it is switched off, so saving keeps it."""
    from app import people  # people imports app.web, which imports this module
    sections = areas(db)
    if keep_area_id and all(a.id != keep_area_id for a in sections):
        own = db.get(DimClassArea, keep_area_id)
        sections = sections + ([own] if own else [])
    return {
        "areas": sections,
        "grouped_categories": class_categories(db),
        "teachers": people.teachers(db, keep_area_id),  # artists of the class's section who can be chosen
        "levels": list(db.execute(select(DimLevel).where(DimLevel.is_active.is_(True))
                                  .order_by(DimLevel.sort_order, DimLevel.label)).scalars()),
        "categories": list(db.execute(select(DimCategory).where(
            DimCategory.domain == "dance", DimCategory.is_active.is_(True))
            .order_by(DimCategory.label)).scalars()),
    }


def class_detail(db: Session, item_id: int) -> dict:
    item = get_class(db, item_id)
    collection = _collection(db, item_id)
    memberships = {m.item_id: m for m in db.execute(
        select(Membership).where(Membership.collection_item_id == item_id)).scalars()}
    videos = []
    sources = dict(db.execute(select(Media.item_id, Media.source).join(
        Membership, Membership.item_id == Media.item_id).where(Membership.collection_item_id == item_id)).all())
    for video in live_videos(db, item_id):
        membership = memberships[video.id]
        videos.append({
            "item": video,
            "is_trailer": bool(membership.is_preview),
            "source": sources.get(video.id),
            "order": membership.display_order,
        })
    return {
        "item": item,
        "collection": collection,
        "checks": checklist(db, item_id),
        "teacher": _teacher(db, item_id),
        "category": _primary_category(db, item_id),
        "level": db.get(DimLevel, collection.level_id) if collection.level_id else None,
        "description": description_text(db, item_id),
        "videos": videos,
        "audio": class_audio(db, item_id),
        "prices": active_prices(db, item_id),
        "price_summary": price_summary(db, item_id),
        "options": class_options(db, collection.area_id),
        "area": db.get(DimClassArea, collection.area_id) if collection.area_id else None,
        "is_free": db.execute(free_items().where(Price.item_id == item_id)).first() is not None,
        "format_labels": FORMAT_LABELS,
        "mode_labels": MODE_LABELS,
        "status_labels": STATUS_LABELS,
        "visibility_labels": VISIBILITY_LABELS,
    }


# ---------- create and details ----------

def create_class(db: Session, actor: Account, title: str, area_id: int | None = None,
                 format: str = "class", category_id: int | None = None) -> Item:
    """category_id: its art form (or style or topic), when it is started from one."""
    title = require_text(title, "Class title", 255)
    format = require_choice(format or "class", FORMAT_LABELS, "class, workshop or webinar")
    area = db.get(DimClassArea, area_id) if area_id is not None else None
    if area_id is not None and area is None:
        raise ValidationError("Please choose a section from the list.")
    category = db.get(DimCategory, category_id) if category_id else None
    if category_id and (category is None or (area and category.domain != area.category_domain)):
        raise ValidationError("That art form is not in this section. Choose the section again, or add the "
                              "art form later on the class's Categories tab.")
    item = create_item(db, actor, "collection", title, slug=unique_slug(db, "collection", title, empty="class"))
    db.add(Collection(item_id=item.id, kind="programme", area_id=area_id, format=format))
    if category is not None:
        _set_primary_category(db, item.id, category.id)
    log_change(db, item, actor, {"title": (None, title)} | ({"category": (None, category.id)} if category else {}),
               action="create")
    db.commit()
    return item


def _set_primary_teacher(db: Session, item_id: int, contributor_id: int | None) -> None:
    role_id = db.execute(select(DimRole.id).where(DimRole.code == "primary")).scalar_one()
    db.execute(ItemContributor.__table__.delete().where(
        ItemContributor.item_id == item_id, ItemContributor.role_id == role_id))
    if contributor_id:
        db.add(ItemContributor(item_id=item_id, contributor_id=contributor_id, role_id=role_id, display_order=0))


def _set_primary_category(db: Session, item_id: int, category_id: int | None) -> None:
    db.execute(ItemCategory.__table__.delete().where(
        ItemCategory.item_id == item_id, ItemCategory.is_primary.is_(True)))
    if category_id:
        db.add(ItemCategory(item_id=item_id, category_id=category_id, is_primary=True))


def update_details(db: Session, item: Item, actor: Account, form: dict[str, str]) -> dict:
    """Validate, apply and log the details tab. Raises ValidationError with a readable message.
    The art form and programme are on the Categories tab (update_categories)."""
    collection = _collection(db, item.id)
    title = require_text(form.get("title"), "Class title", 255)
    short = require_text(form.get("short_description"), "Short description", 500, required=False)
    description = richtext.clean(require_text(form.get("description"), "Description", 40000, required=False))
    visibility = require_choice(form.get("visibility"), VISIBILITY_LABELS, "who can see it")
    teacher_id = _optional_int(form.get("teacher_id"), "teacher")
    area_id = _optional_int(form.get("area_id"), "section")
    area = db.get(DimClassArea, area_id) if area_id else None
    if area_id and area is None:
        raise ValidationError("Please choose a section from the list.")
    category = _primary_category(db, item.id)
    # a new section has its own art forms (or styles, or topics): one from the old section no longer fits
    category_id = category.id if category and not (area and category.domain != area.category_domain) else None
    format = require_choice(form.get("format") or collection.format or "class", FORMAT_LABELS,
                            "class, workshop or webinar")
    mode = form.get("delivery_mode") or None
    if mode is not None:
        mode = require_choice(mode, MODE_LABELS, "how people attend")
    venue = require_text(form.get("venue"), "Venue", 255, required=False) or None
    if format not in EVENT_FORMATS:  # a class is recorded: no way of attending, no venue (review, 2026-12-08)
        mode = venue = None

    before = {
        "title": item.title,
        "short_description": item.short_description or "",
        "visibility": item.visibility,
        "section": collection.area_id,
        "format": collection.format,
        "attend": collection.delivery_mode,
        "venue": collection.venue,
        "category": _primary_category(db, item.id).id if _primary_category(db, item.id) else None,
        "teacher": _teacher(db, item.id).id if _teacher(db, item.id) else None,
        "description": description_text(db, item.id),
    }
    item.title = title
    item.short_description = short or None
    item.visibility = visibility
    collection.area_id, collection.format, collection.delivery_mode, collection.venue = area_id, format, mode, venue
    _set_primary_category(db, item.id, category_id)
    _set_primary_teacher(db, item.id, teacher_id)
    set_description(db, item.id, description)
    db.flush()

    after = {
        "title": title,
        "short_description": short,
        "visibility": visibility,
        "section": area_id,
        "format": format,
        "attend": mode,
        "venue": venue,
        "category": category_id,
        "teacher": teacher_id,
        "description": description,
    }
    changed = {k: (before[k], after[k]) for k in after if (before[k] or None) != (after[k] or None)}
    if "description" in changed:  # the history shows the words, not the formatting
        changed["description"] = tuple(richtext.plain(v) for v in changed["description"])
    log_change(db, item, actor, changed)
    db.commit()
    return changed


def update_categories(db: Session, item: Item, actor: Account, form: dict[str, str]) -> dict:
    """The Categories tab: a class's two categories, its art form (or music category, or topic: what its
    section calls it) and its programme."""
    collection = _collection(db, item.id)
    area = db.get(DimClassArea, collection.area_id) if collection.area_id else None
    noun = area.category_label.lower() if area else "art form"
    category_id = _optional_int(form.get("category_id"), noun)
    category = db.get(DimCategory, category_id) if category_id else None
    if category_id and (category is None or (area and category.domain != area.category_domain)):
        raise ValidationError(f"Please choose a {noun} from {area.label if area else 'the list'}, or leave it empty.")
    level_id = _optional_int(form.get("level_id"), "programme")
    if level_id and db.get(DimLevel, level_id) is None:
        raise ValidationError("Please choose a programme from the list.")
    current = _primary_category(db, item.id)
    changed = {k: v for k, v in {"category": (current.id if current else None, category_id),
                                 "level": (collection.level_id, level_id)}.items() if v[0] != v[1]}
    if "category" in changed:
        _set_primary_category(db, item.id, category_id)
    collection.level_id = level_id
    db.flush()
    log_change(db, item, actor, changed)
    db.commit()
    return changed


def _optional_int(value: str | None, label: str) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    if not value.isdigit():
        raise ValidationError(f"Please choose a {label} from the list.")
    return int(value)


# ---------- videos ----------

def new_video(db: Session, class_item: Item, actor: Account, title: str | None, url: str | None) -> Item:
    """A new video made for this class: a Vimeo link is a paid lesson, a YouTube link a free trailer.
    Each class has its own videos."""
    from app.catalogue import VIMEO, YOUTUBE
    url = (url or "").strip()
    source = "vimeo" if VIMEO.match(url) else "youtube" if YOUTUBE.match(url) else None
    if source is None:
        raise ValidationError("Give a Vimeo link for a lesson (https://vimeo.com/...) or a YouTube link for a "
                              "trailer (https://www.youtube.com/...).")
    video = new_media_for(db, class_item, actor, title, "video", source, url)
    add_video(db, class_item, video.id, actor)
    return video


def other_classes(db: Session, class_id: int) -> list[Item]:
    """Classes, workshops and webinars with videos, to copy a video from."""
    with_videos = select(Membership.collection_item_id).join(Media, Media.item_id == Membership.item_id).where(
        Media.media_type == "video")
    return list(db.execute(
        select(Item).join(Collection, Collection.item_id == Item.id)
        .where(Collection.kind == "programme", Item.deleted_at.is_(None), Item.id != class_id,
               Item.id.in_(with_videos))
        .order_by(Item.title)).scalars())


def copy_video(db: Session, class_item: Item, actor: Account, video_id: int) -> Item:
    """Copy a video from another class: a new video for this class with the same title and link, so
    editing one never changes the other."""
    original, media = db.get(Item, video_id), db.get(Media, video_id)
    in_a_class = db.execute(select(Membership.collection_item_id).join(
        Collection, Collection.item_id == Membership.collection_item_id)
        .where(Membership.item_id == video_id, Collection.kind == "programme")).first()
    if original is None or media is None or media.media_type != "video" or original.deleted_at is not None \
            or in_a_class is None:
        raise ValidationError("Please choose a video from the other class's list.")
    if in_a_class[0] == class_item.id:
        raise ValidationError("That video is already in this class.")
    status, since = status_following(class_item)
    video = create_item(db, actor, "media", original.title, status=status)
    video.published_from = since
    video.short_description = original.short_description
    db.add(Media(item_id=video.id, **{c: getattr(media, c) for c in (
        "media_type", "source", "external_ref", "storage_key", "mime_type", "width", "height", "duration_s",
        "alt_text", "track_type_id")}))
    db.flush()
    log_change(db, video, actor, {"copied from": (None, f"video {original.id}")}, action="create")
    add_video(db, class_item, video.id, actor)
    return video


def _video_in_class(db: Session, class_id: int, video_id: int) -> Membership:
    membership = db.get(Membership, (class_id, video_id))
    if membership is None:
        raise ValidationError("That video is not in this class.")
    return membership


def add_video(db: Session, class_item: Item, video_id: int, actor: Account) -> None:
    video = db.get(Item, video_id)
    media = db.get(Media, video_id)
    if video is None or media is None or media.media_type != "video" or video.deleted_at is not None:
        raise ValidationError("Please choose a video from the list.")
    if db.get(Membership, (class_item.id, video_id)) is not None:
        raise ValidationError("That video is already in this class.")
    db.add(Membership(collection_item_id=class_item.id, item_id=video_id, is_preview=is_trailer(media),
                      display_order=next_member_position(db, class_item.id)))
    db.flush()
    log_change(db, class_item, actor, {"videos": (None, video.title)})
    db.commit()


def move_video(db: Session, class_item: Item, video_id: int, direction: str, actor: Account) -> None:
    """Lessons and trailers are two lists, each in its own order: a video moves among the videos of its
    own list (direction 'up', 'down' or its place in that list), and the other list stays put."""
    links = renumber(db, class_item.id, shown_only=True)
    moving = next((link for link in links if link.item_id == video_id), None)
    if moving is None:
        raise ValidationError("That video is not in this class.")
    group = [link for link in links if bool(link.is_preview) == bool(moving.is_preview)]
    slots = [link.display_order for link in group]
    index = group.index(moving)
    target = move_in(group, index, direction, "That video is not in this class.")
    if target is not None:
        for slot, link in zip(slots, group):
            link.display_order = slot
        log_change(db, class_item, actor, {"trailer order" if moving.is_preview else "lesson order": (index + 1, target + 1)})
    db.commit()


def is_trailer(media: Media) -> bool:
    """In a class, a YouTube video is a trailer (free, for anyone); every other video is a paid lesson."""
    return media.source == "youtube"


def sync_trailers(db: Session, video_id: int) -> None:
    """Keep the trailer mark on every class this video is in in step with where the video is."""
    media = db.get(Media, video_id)
    if media is None:
        return
    for membership in db.execute(select(Membership).join(Collection, Collection.item_id == Membership.collection_item_id)
                                 .where(Membership.item_id == video_id, Collection.kind == "programme")).scalars():
        membership.is_preview = is_trailer(media)


def remove_video(db: Session, class_item: Item, video_id: int, actor: Account) -> None:
    unlink_member(db, class_item, actor, video_id, "That video is not in this class.", "videos")


def rename_video(db: Session, class_item: Item, video_id: int, title: str, actor: Account) -> None:
    _video_in_class(db, class_item.id, video_id)
    title = require_text(title, "Video title", 255)
    video = db.get(Item, video_id)
    before = video.title
    if before != title:
        video.title = title
        log_change(db, video, actor, {"title": (before, title)})
    db.commit()


# ---------- prices ----------

def set_price(db: Session, class_item: Item, actor: Account, form: dict[str, str]) -> None:
    pricing.set_price(db, class_item, actor, form)


# ---------- practice audio ----------
# A class's practice audio: media rows (type audio) linked to the class with role 'audio', in order.
# Buyers can listen at once; they can download only from N days after buying. N is the section's
# default (Settings > Lists > Class sections, 14 days) unless the class has its own.

def class_audio(db: Session, item_id: int) -> list[tuple[ItemMedia, Item, Media]]:
    return linked_media(db, item_id, "audio")


def audio_wait_days(db: Session, collection: Collection) -> tuple[int, bool]:
    """(days, is_the_class_own_rule). Without a section, the usual 14 days."""
    if collection.audio_download_after_days is not None:
        return collection.audio_download_after_days, True
    area = db.get(DimClassArea, collection.area_id) if collection.area_id else None
    return (area.audio_download_after_days if area else 14), False


def addable_audio(db: Session, item_id: int, q: str = "", limit: int = 50) -> list[Item]:
    linked = select(ItemMedia.media_id).where(ItemMedia.item_id == item_id, ItemMedia.role == "audio")
    stmt = (select(Item).join(Media, Media.item_id == Item.id)
            .where(Media.media_type == "audio", Item.deleted_at.is_(None), Item.id.not_in(linked)))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    return list(db.execute(stmt.order_by(Item.title).limit(limit)).scalars())


def add_audio(db: Session, class_item: Item, audio_id: int, actor: Account) -> None:
    audio, media = db.get(Item, audio_id), db.get(Media, audio_id)
    if audio is None or media is None or media.media_type != "audio" or audio.deleted_at is not None:
        raise ValidationError("Please choose an audio file from the list.")
    if db.get(ItemMedia, (class_item.id, audio_id, "audio")) is not None:
        raise ValidationError("That audio is already in this class.")
    link_media(db, class_item, audio_id, "audio")
    log_change(db, class_item, actor, {"audio": (None, audio.title)})
    db.commit()


def new_audio(db: Session, class_item: Item, actor: Account, title: str | None, url: str | None) -> Item:
    """New practice audio made right here, from its title and the link to the file (no separate library).
    Live with the class when the class is live."""
    title = require_text(title, "Title", 255)
    url = (url or "").strip()
    if not url.startswith("https://"):
        raise ValidationError("Give the link to the audio file. It must start with https://.")
    audio = new_media_for(db, class_item, actor, title, "audio", "external", url)
    add_audio(db, class_item, audio.id, actor)
    return audio


def remove_audio(db: Session, class_item: Item, audio_id: int, actor: Account) -> None:
    unlink_media(db, class_item, actor, audio_id, "audio", "That audio is not in this class.", "audio")


def move_audio(db: Session, class_item: Item, audio_id: int, direction: str, actor: Account) -> None:
    move_media(db, class_item, actor, audio_id, "audio", direction, "That audio is not in this class.", "audio order")


def set_audio_wait(db: Session, class_item: Item, actor: Account, value: str | None) -> None:
    """The class's own wait before buyers can download its audio. Empty: the section's default."""
    collection = _collection(db, class_item.id)
    raw = (value or "").strip()
    if raw and (not raw.isdigit() or int(raw) > 3650):
        raise ValidationError("Please give the number of days as a whole number, such as 14, or leave it empty.")
    days = int(raw) if raw else None
    if collection.audio_download_after_days != days:
        log_change(db, class_item, actor, {"audio download after days": (collection.audio_download_after_days, days)})
        collection.audio_download_after_days = days
    db.commit()
