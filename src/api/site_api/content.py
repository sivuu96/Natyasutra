"""Read services: what the public site may show, as cards, testimonials, parts and entity fields.

Everything here reads; nothing writes. What is live is the admin's own rule (app.publishing.live_where) plus
public visibility, so the site and the admin's "Live" label always agree. A guru is live when their profile is
published, from its date, and they are not deleted, merged into another record, or the platform itself.

Two phases keep the number of queries small whatever the page holds:

1. The composer asks for *references*: ``run_query`` and the entity's fields give ``Ref`` rows (what and which
   id), not finished cards.
2. ``Hydrator.load`` turns every reference of the page into its card or testimonial at once: one set of queries
   per table, not one per slot.
"""

from __future__ import annotations

import re
from urllib.parse import quote
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, exists, false, func, or_, select
from sqlalchemy.orm import Session, aliased

from app import fill_rules as rules
from app.models import (
    Account, Article, ArtFormQuote, CmsPageTemplate, Collection, ContentSection, Contributor, ContributorCategory,
    ContributorProfile, DimArticleType, DimCategory, DimClassArea, DimLevel, DimMudraGroup, DimRole,
    DimSectionType, Item, ItemCategory, ItemContributor, ItemMedia, ItemStats, Media, Membership, Mudra, Page,
    Price, Profile, RatingReview, SitePage,
)
from app.publishing import live_where
from site_api.contract import Card, Cta, GalleryMedia, Media as MediaOut, Part, Price as PriceOut, Rating, Testimonial

# The cnt_item kind, and for collections their own kinds, of each item subject.
ITEM_SUBJECTS: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "class": ("collection", ("programme",)),
    "album": ("collection", ("album", "playlist")),
    "collection": ("collection", ("collection", "project")),
    "playlist": ("collection", ("video_playlist",)),
    "gallery": ("collection", ("photo_gallery", "video_gallery")),
    "dance_form": ("collection", ("category",)),
    "video": ("media", None),
    "article": ("article", None),
    "product": ("product", None),
    "page": ("page", None),
    "mudra": ("mudra", None),
}

# Which credit counts as "the guru" of an item on its card, best first.
GURU_ROLES = ("primary", "artist", "co_teacher", "producer", "credit")

YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_slug_re = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    return _slug_re.sub("-", (text or "").lower()).strip("-")


@dataclass(frozen=True)
class Ref:
    """A thing to show, before it is loaded: an item, a guru, a review or a mudra group, by id."""
    table: str      # item, guru, review, mudra_group
    id: int | str


@dataclass
class Ctx:
    """One request: the database, the time the page is built for, and how to make links."""
    db: Session
    now: datetime
    media_base_url: str
    routes: dict[str, str] = field(default_factory=dict)   # subject -> route prefix (cms_page_template)

    @classmethod
    def open(cls, db: Session, now: datetime, media_base_url: str) -> "Ctx":
        on = [] if _PREVIEW.get() else [CmsPageTemplate.is_active.is_(True)]
        routes = dict(db.execute(select(CmsPageTemplate.subject, CmsPageTemplate.route_prefix).where(
            CmsPageTemplate.subject.is_not(None), *on)).all())
        return cls(db, now, media_base_url.rstrip("/"), routes)

    def url(self, subject: str, slug: str | int) -> str | None:
        prefix = self.routes.get(subject)
        return f"{prefix}/{slug}" if prefix else None

    def guru_url(self, contributor_id: int, name: str) -> str | None:
        return self.url("guru", f"{contributor_id}-{slugify(name)}" if slugify(name) else contributor_id)

    # -- pictures and videos -----------------------------------------------------------------------------------

    def picture(self, key: str | None, alt: str | None = None) -> MediaOut | None:
        """A stored picture (its key) or a picture link (https://) as a slot value."""
        if not key:
            return None
        if key.startswith("https://"):
            return MediaOut(type="image", url=key, alt=alt)
        if key.startswith("http://") or not rules.KEY.match(key):
            return None
        return MediaOut(type="image", url=f"{self.media_base_url}/{quote(key)}", key=key, alt=alt)

    def media(self, m: Media | None, alt: str | None = None) -> MediaOut | None:
        """A cnt_media row as a slot value: a video by its link, anything else as a picture."""
        if m is None:
            return None
        alt = m.alt_text or alt
        if m.media_type == "video":
            url = video_url(m)
            return MediaOut(type="video", url=url, alt=alt) if url else None
        return self.picture(m.storage_key or m.external_ref, alt)


def video_url(m: Media) -> str | None:
    ref = (m.external_ref or "").strip()
    if ref.startswith("https://"):
        return ref
    if m.source == "youtube" and YOUTUBE_ID.match(ref):
        return f"https://www.youtube.com/watch?v={ref}"
    if m.source == "vimeo" and ref.isdigit():
        return f"https://vimeo.com/{ref}"
    return None


# ---------------------------------------------------------------------------------------------------------------
# What is live
# ---------------------------------------------------------------------------------------------------------------

_PREVIEW: ContextVar[bool] = ContextVar("site_api_preview", default=False)


@contextmanager
def previewing(on: bool):
    """While composing a preview (a signed link from the admin, app/preview_token.py), drafts count as live:
    items in draft or review and ones not yet (or no longer) in their publish dates, gurus whose profile is a
    draft, and pages that are switched off. Deleted and archived content and private items stay hidden."""
    token = _PREVIEW.set(on)
    try:
        yield
    finally:
        _PREVIEW.reset(token)


def is_previewing() -> bool:
    return _PREVIEW.get()


def live_item(now: datetime):
    if _PREVIEW.get():
        return and_(Item.deleted_at.is_(None), Item.status != "archived", Item.visibility == "public")
    return and_(live_where(now), Item.visibility == "public")


def live_guru(now: datetime):
    if _PREVIEW.get():
        return and_(Contributor.deleted_at.is_(None), Contributor.merged_into_id.is_(None),
                    Contributor.is_in_house.is_(False))
    return and_(Contributor.profile_status == "published", Contributor.deleted_at.is_(None),
                Contributor.merged_into_id.is_(None), Contributor.is_in_house.is_(False),
                or_(Contributor.published_from.is_(None), Contributor.published_from <= now))


def _art_form():
    """A dance form's page: a category collection of a category inside the dance tree (app/artforms.py)."""
    form = aliased(DimCategory)   # aliased: a dance-form listing also joins DimCategory to sort
    return exists().where(form.id == Collection.category_id, form.domain == "dance", form.parent_id.is_not(None))


def item_subject_where(subject: str):
    """The condition that an Item (joined to its Collection or Media where needed) is of ``subject``."""
    kind, ckinds = ITEM_SUBJECTS[subject]
    if kind == "collection":
        cond = and_(Item.kind == "collection", Collection.kind.in_(ckinds))
        return and_(cond, _art_form()) if subject == "dance_form" else cond
    if kind == "media":
        return and_(Item.kind == "media", Media.media_type == "video")
    return Item.kind == kind


def item_base(subject: str, now: datetime):
    """Live items of ``subject``: a select of Item.id with the joins its filters and sorts need."""
    kind, _ = ITEM_SUBJECTS[subject]
    stmt = select(Item.id)
    if kind == "collection":
        stmt = stmt.join(Collection, Collection.item_id == Item.id)
    elif kind == "media":
        stmt = stmt.join(Media, Media.item_id == Item.id)
    elif kind == "article":
        stmt = stmt.outerjoin(Article, Article.item_id == Item.id)
    elif kind == "page":
        stmt = stmt.outerjoin(Page, Page.item_id == Item.id)
    elif kind == "mudra":
        stmt = stmt.join(Mudra, Mudra.item_id == Item.id)
    return stmt.where(live_item(now), item_subject_where(subject))


# ---------------------------------------------------------------------------------------------------------------
# Queries (a slot filled by "query" or, until the engine exists, "recommend")
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class QueryResult:
    refs: list[Ref]
    total: int | None = None        # counted only for listings


def _free_price(now: datetime, item_id_col):
    return exists().where(Price.item_id == item_id_col, Price.is_active.is_(True), Price.price_kind == "fresh",
                          Price.valid_from <= now, or_(Price.valid_to.is_(None), Price.valid_to > now),
                          or_(Price.access_model == "free", Price.price_inr == 0))


def _any_price(now: datetime, item_id_col):
    return exists().where(Price.item_id == item_id_col, Price.is_active.is_(True), Price.price_kind == "fresh",
                          Price.valid_from <= now, or_(Price.valid_to.is_(None), Price.valid_to > now))


def resolve_filters(ctx: Ctx, cfg: rules.QueryConfig, entity: "Entity | None") -> dict[str, Any] | None:
    """The query's filters as ids and values the database holds. ``{subject}`` takes the page's own value. None
    when a filter can't be met (an unknown code, or a page that has no value for it): the query is then empty."""
    out: dict[str, Any] = {}
    db = ctx.db
    for name, value in cfg.filters().items():
        if value == rules.SUBJECT:
            found = entity.refs.get(name) if entity else None
            if found is None:
                return None
            out[name] = found
            continue
        if name == "category":
            found = db.execute(select(DimCategory.id).where(DimCategory.code == value)).scalar()
        elif name == "level":
            found = db.execute(select(DimLevel.id).where(DimLevel.code == value)).scalar()
        elif name == "mudra_group":
            found = db.execute(select(DimMudraGroup.id).where(DimMudraGroup.code == value)).scalar()
        elif name == "article_type":
            found = db.execute(select(DimArticleType.id).where(DimArticleType.code == value)).scalar()
        elif name == "area":
            found = db.execute(select(DimClassArea).where(DimClassArea.code == value)).scalar()
        elif name == "contributor":
            found = int(value) if str(value).isdigit() else None
        else:
            found = value
        if found is None:
            return None
        out[name] = found
    return out


def _item_filters(stmt, subject: str, filters: dict[str, Any], now: datetime):
    for name, value in filters.items():
        if name == "category":
            if subject == "dance_form":
                stmt = stmt.where(Collection.category_id == value)
            else:
                stmt = stmt.where(exists().where(ItemCategory.item_id == Item.id, ItemCategory.category_id == value))
        elif name == "contributor":
            stmt = stmt.where(exists().where(ItemContributor.item_id == Item.id,
                                             ItemContributor.contributor_id == value))
        elif name == "level":
            stmt = stmt.where(Collection.level_id == value)
        elif name == "area":
            if subject == "dance_form":
                form = aliased(DimCategory)   # the display_order sort joins DimCategory itself
                stmt = stmt.where(exists().where(form.id == Collection.category_id,
                                                 form.domain == value.category_domain))
            else:
                stmt = stmt.where(Collection.area_id == value.id)
        elif name == "format":
            stmt = stmt.where(Collection.format == value)
        elif name == "cost":
            free = _free_price(now, Item.id)
            stmt = stmt.where(free if value == "free" else and_(~free, _any_price(now, Item.id)))
        elif name == "mudra_group":
            stmt = stmt.where(Mudra.group_id == value)
        elif name == "article_type":
            stmt = stmt.where(Article.article_type_id == value)
        elif name == "gallery_kind":
            stmt = stmt.where(Collection.kind == f"{value}_gallery")
        elif name == "parent":
            stmt = stmt.where(Page.parent_item_id == value)
        else:
            raise ValueError(f"{subject} has no filter {name}")
    return stmt


def _newest():
    return [func.coalesce(Item.published_from, Item.created_at).desc(), Item.id.desc()]


def _item_order(stmt, subject: str, sort: str | None, now: datetime):
    kind, _ = ITEM_SUBJECTS[subject]
    sort = sort or ("display_order" if subject in ("gallery", "page", "mudra", "dance_form") else "newest")
    if sort == "newest":
        if subject == "article":
            return stmt.order_by(Article.published_on.is_(None), Article.published_on.desc(), *_newest())
        return stmt.order_by(*_newest())
    if sort == "title":
        return stmt.order_by(Item.title, Item.id)
    if sort in ("popular", "rating"):
        stmt = stmt.outerjoin(ItemStats, ItemStats.item_id == Item.id)
        if sort == "popular":
            return stmt.order_by(func.coalesce(ItemStats.views_30d, 0).desc(), *_newest())
        return stmt.order_by(ItemStats.avg_rating.is_(None), ItemStats.avg_rating.desc(), *_newest())
    if sort == "starts_soon":
        return stmt.where(Collection.starts_at >= now).order_by(Collection.starts_at, Item.id)
    if sort == "display_order":
        if subject == "mudra":
            return stmt.order_by(Mudra.display_order, Item.title, Item.id)
        if subject == "page":
            return stmt.order_by(Page.display_order, Item.title, Item.id)
        if subject == "gallery":
            return stmt.order_by(Collection.sort_order.is_(None), Collection.sort_order, Item.id.desc())
        if subject == "dance_form":
            stmt = stmt.join(DimCategory, DimCategory.id == Collection.category_id)
            return stmt.order_by(DimCategory.sort_order, DimCategory.label, Item.id)
        return stmt.order_by(Item.title, Item.id)
    raise ValueError(f"{subject} cannot be sorted by {sort}")


def guru_base(now: datetime):
    return select(Contributor.id).where(live_guru(now))


def _guru_filters(stmt, filters: dict[str, Any]):
    for name, value in filters.items():
        if name == "category":
            stmt = stmt.where(exists().where(ContributorCategory.contributor_id == Contributor.id,
                                             ContributorCategory.category_id == value,
                                             ContributorCategory.is_active.is_(True)))
        elif name == "contributor_type":
            stmt = stmt.where(Contributor.contributor_type == value)
        else:
            raise ValueError(f"guru has no filter {name}")
    return stmt


def _guru_order(stmt, sort: str | None, now: datetime):
    if sort == "popular":
        live_classes = (select(func.count()).select_from(ItemContributor).join(Item, Item.id == ItemContributor.item_id)
                        .where(ItemContributor.contributor_id == Contributor.id, live_item(now))
                        .correlate(Contributor).scalar_subquery())
        return stmt.order_by(live_classes.desc(), Contributor.display_name, Contributor.id)
    if sort == "newest":
        return stmt.order_by(Contributor.published_from.desc(), Contributor.id.desc())
    return stmt.order_by(Contributor.display_name, Contributor.id)


def review_base(now: datetime):
    """Approved reviews with words, of live items."""
    return (select(RatingReview.id).join(Item, Item.id == RatingReview.item_id)
            .where(RatingReview.moderation_status == "approved", RatingReview.deleted_at.is_(None),
                   RatingReview.review_text.is_not(None), func.length(func.trim(RatingReview.review_text)) > 0,
                   live_item(now)))


def _review_filters(stmt, filters: dict[str, Any]):
    for name, value in filters.items():
        if name == "item":
            stmt = stmt.where(RatingReview.item_id == value)
        elif name == "contributor":
            stmt = stmt.where(exists().where(ItemContributor.item_id == RatingReview.item_id,
                                             ItemContributor.contributor_id == value))
        elif name == "category":
            stmt = stmt.where(exists().where(ItemCategory.item_id == RatingReview.item_id,
                                             ItemCategory.category_id == value))
        else:
            raise ValueError(f"review has no filter {name}")
    return stmt


def subject_select(ctx: Ctx, subject: str, filters: dict[str, Any], sort: str | None,
                   exclude: int | str | None = None):
    """The ids of what a query shows, in order, as a select. ``exclude`` leaves out the page's own subject."""
    now = ctx.now
    if subject in ITEM_SUBJECTS:
        stmt = _item_filters(item_base(subject, now), subject, filters, now)
        if exclude is not None:
            stmt = stmt.where(Item.id != exclude)
        return "item", _item_order(stmt, subject, sort, now)
    if subject == "guru":
        stmt = _guru_filters(guru_base(now), filters)
        if exclude is not None:
            stmt = stmt.where(Contributor.id != exclude)
        return "guru", _guru_order(stmt, sort, now)
    if subject == "review":
        stmt = _review_filters(review_base(now), filters)
        if sort == "rating":
            return "review", stmt.order_by(RatingReview.rating.desc(), RatingReview.created_at.desc(),
                                           RatingReview.id.desc())
        return "review", stmt.order_by(RatingReview.created_at.desc(), RatingReview.id.desc())
    if subject == "mudra_group":
        stmt = select(DimMudraGroup.code).where(DimMudraGroup.is_active.is_(True))
        if exclude is not None:
            stmt = stmt.where(DimMudraGroup.code != exclude)
        return "mudra_group", stmt.order_by(DimMudraGroup.sort_order, DimMudraGroup.label, DimMudraGroup.id)
    raise ValueError(f"no query for {subject}")


def run_query(ctx: Ctx, cfg: rules.QueryConfig, entity: "Entity | None", *, search: str | None = None,
              page: int = 1, count: bool = False) -> QueryResult:
    """What a query fill shows: references in order, ``cfg.limit`` of them from page ``page``."""
    if cfg.subject == rules.ANY:
        return search_all(ctx, search or "", cfg.limit, page)
    filters = resolve_filters(ctx, cfg, entity)
    if filters is None:
        return QueryResult([], 0 if count else None)
    exclude = entity.id if cfg.exclude_subject and entity is not None else None
    table, stmt = subject_select(ctx, cfg.subject, filters, cfg.sort, exclude)
    if cfg.search:
        stmt = _search_where(stmt, cfg.subject, search or "")
    total = None
    if count:
        total = ctx.db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    ids = ctx.db.execute(stmt.limit(cfg.limit).offset((page - 1) * cfg.limit)).scalars().all()
    return QueryResult([Ref(table, i) for i in ids], total)


def _like(words: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", words.strip()) + "%"


def _search_where(stmt, subject: str, words: str):
    if not words.strip():
        return stmt.where(false())
    if subject == "guru":
        return stmt.where(Contributor.display_name.ilike(_like(words), escape="\\"))
    if subject in ITEM_SUBJECTS:
        return stmt.where(or_(Item.title.ilike(_like(words), escape="\\"),
                              Item.short_description.ilike(_like(words), escape="\\")))
    return stmt.where(false())


SEARCH_CAP = 500   # the most matches of each kind a search considers


def search_all(ctx: Ctx, words: str, limit: int, page: int) -> QueryResult:
    """The search page: every card subject whose title (or a guru's name) holds the words. Titles that start
    with the words come first, then the rest by title."""
    words = " ".join(words.split())[:100]
    if not words:
        return QueryResult([], 0)
    now, like = ctx.now, _like(words)
    card_items = or_(*[item_subject_where(s) for s in ITEM_SUBJECTS if s in rules.CARD_SUBJECTS])
    items = ctx.db.execute(
        select(Item.id, Item.title).outerjoin(Collection, Collection.item_id == Item.id)
        .outerjoin(Media, Media.item_id == Item.id)
        .where(live_item(now), card_items,
               or_(Item.title.ilike(like, escape="\\"), Item.short_description.ilike(like, escape="\\")))
        .order_by(Item.title, Item.id).limit(SEARCH_CAP)).all()
    gurus = ctx.db.execute(select(Contributor.id, Contributor.display_name).where(
        live_guru(now), Contributor.display_name.ilike(like, escape="\\"))
        .order_by(Contributor.display_name, Contributor.id).limit(SEARCH_CAP)).all()
    found = [(Ref("item", i), t) for i, t in items] + [(Ref("guru", i), t) for i, t in gurus]
    low = words.lower()
    found.sort(key=lambda r: (not (r[1] or "").lower().startswith(low), (r[1] or "").lower()))
    start = (page - 1) * limit
    return QueryResult([r for r, _ in found[start:start + limit]], len(found))


# ---------------------------------------------------------------------------------------------------------------
# Facets: the filters a listing lets the visitor change
# ---------------------------------------------------------------------------------------------------------------

FACET_LABELS = {"category": "Category", "contributor": "Guru", "level": "Programme", "area": "Section",
                "format": "Type", "cost": "Price", "article_type": "Kind", "gallery_kind": "Gallery",
                "mudra_group": "Group", "contributor_type": "Kind"}
FIXED_OPTIONS = {
    "cost": [("free", "Free"), ("paid", "Paid")],
    "format": [("class", "Classes"), ("workshop", "Workshops"), ("webinar", "Webinars")],
    "gallery_kind": [("photo", "Photos"), ("video", "Videos")],
    "contributor_type": [("guru", "Gurus"), ("artist", "Artists"), ("producer", "Producers")],
}


def facet_options(ctx: Ctx, subject: str, facet: str, base_ids) -> list[tuple[str, str]]:
    """(value, label) of each choice of ``facet``, from what the listing could show (``base_ids``, a select of
    the ids its fixed filters allow), so no choice leads to an empty page."""
    db, ids = ctx.db, base_ids.order_by(None).subquery()
    if facet in FIXED_OPTIONS:
        return FIXED_OPTIONS[facet]
    if facet == "category":
        if subject == "guru":
            link = (select(ContributorCategory.category_id).where(
                ContributorCategory.contributor_id.in_(select(ids)), ContributorCategory.is_active.is_(True)))
        else:
            link = select(ItemCategory.category_id).where(ItemCategory.item_id.in_(select(ids)))
        rows = db.execute(select(DimCategory.code, DimCategory.label).where(
            DimCategory.id.in_(link), DimCategory.is_active.is_(True))
            .order_by(DimCategory.sort_order, DimCategory.label)).all()
    elif facet == "contributor":
        link = select(ItemContributor.contributor_id).where(ItemContributor.item_id.in_(select(ids)))
        rows = db.execute(select(Contributor.id, Contributor.display_name).where(
            Contributor.id.in_(link), live_guru(ctx.now)).order_by(Contributor.display_name)).all()
    elif facet == "level":
        link = select(Collection.level_id).where(Collection.item_id.in_(select(ids)))
        rows = db.execute(select(DimLevel.code, DimLevel.label).where(
            DimLevel.id.in_(link), DimLevel.is_active.is_(True)).order_by(DimLevel.sort_order, DimLevel.label)).all()
    elif facet == "area":
        rows = db.execute(select(DimClassArea.code, DimClassArea.label).where(DimClassArea.is_active.is_(True))
                          .order_by(DimClassArea.sort_order)).all()
    elif facet == "article_type":
        rows = db.execute(select(DimArticleType.code, DimArticleType.label).where(DimArticleType.is_active.is_(True))
                          .order_by(DimArticleType.sort_order)).all()
    elif facet == "mudra_group":
        rows = db.execute(select(DimMudraGroup.code, DimMudraGroup.label).where(DimMudraGroup.is_active.is_(True))
                          .order_by(DimMudraGroup.sort_order)).all()
    else:
        return []
    return [(str(v), str(label)) for v, label in rows]


# ---------------------------------------------------------------------------------------------------------------
# Cards and testimonials: turning references into what the website shows
# ---------------------------------------------------------------------------------------------------------------

class Hydrator:
    """Loads every reference of one page in a few queries per table."""

    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        self.items: dict[int, Card] = {}
        self.gurus: dict[int, Card] = {}
        self.reviews: dict[int, Testimonial] = {}
        self.groups: dict[str, Card] = {}

    def load(self, refs) -> None:
        by_table: dict[str, set] = defaultdict(set)
        for r in refs:
            by_table[r.table].add(r.id)
        if by_table["item"]:
            self.items.update(item_cards(self.ctx, sorted(by_table["item"] - set(self.items))))
        if by_table["guru"]:
            self.gurus.update(guru_cards(self.ctx, sorted(by_table["guru"] - set(self.gurus))))
        if by_table["review"]:
            self.reviews.update(testimonials(self.ctx, sorted(by_table["review"] - set(self.reviews))))
        if by_table["mudra_group"]:
            self.groups.update(group_cards(self.ctx, sorted(by_table["mudra_group"] - set(self.groups))))

    def get(self, ref: Ref):
        """The loaded object, or None if it isn't live (a hand-picked item that was unpublished since)."""
        return {"item": self.items, "guru": self.gurus, "review": self.reviews,
                "mudra_group": self.groups}[ref.table].get(ref.id)


def _covers(db: Session, ids: list[int]) -> dict[int, Media]:
    """Each item's card picture: its first cover, else its first thumbnail."""
    out: dict[int, Media] = {}
    rows = db.execute(select(ItemMedia.item_id, ItemMedia.role, Media).join(Media, Media.item_id == ItemMedia.media_id)
                      .join(Item, Item.id == ItemMedia.media_id)
                      .where(ItemMedia.item_id.in_(ids), ItemMedia.role.in_(("cover", "thumbnail")),
                             Item.deleted_at.is_(None))
                      .order_by(ItemMedia.role, ItemMedia.display_order)).all()   # 'cover' sorts first
    for item_id, _, media in rows:
        out.setdefault(item_id, media)
    return out


def _gurus_of(db: Session, ids: list[int]) -> dict[int, tuple[int, str]]:
    """Each item's main guru or artist: (id, name)."""
    rank = {code: n for n, code in enumerate(GURU_ROLES)}
    best: dict[int, tuple] = {}
    for item_id, cid, name, role, order in db.execute(
            select(ItemContributor.item_id, Contributor.id, Contributor.display_name, DimRole.code,
                   ItemContributor.display_order)
            .join(Contributor, Contributor.id == ItemContributor.contributor_id)
            .join(DimRole, DimRole.id == ItemContributor.role_id)
            .where(ItemContributor.item_id.in_(ids), Contributor.deleted_at.is_(None),
                   Contributor.is_in_house.is_(False))).all():
        key = (rank.get(role, 99), order, cid)
        if item_id not in best or key < best[item_id][0]:
            best[item_id] = (key, cid, name)
    return {i: (cid, name) for i, (_, cid, name) in best.items()}


def _prices(ctx: Ctx, ids: list[int]) -> dict[int, PriceOut]:
    rows = ctx.db.execute(select(Price.item_id, Price.access_model, Price.price_inr, Price.price_usd).where(
        Price.item_id.in_(ids), Price.is_active.is_(True), Price.price_kind == "fresh", Price.valid_from <= ctx.now,
        or_(Price.valid_to.is_(None), Price.valid_to > ctx.now))).all()
    out: dict[int, PriceOut] = {}
    for item_id, access, inr, usd in rows:
        free = access == "free" or not inr
        cur = out.get(item_id)
        if free:
            out[item_id] = PriceOut(is_free=True)
        elif cur is None or (not cur.is_free and float(inr) < (cur.inr or 0)):
            out[item_id] = PriceOut(is_free=False, inr=float(inr), usd=float(usd) if usd is not None else None)
    return out


def item_subject(kind: str, ckind: str | None, media_type: str | None, category_domain: str | None,
                 category_parent: int | None) -> str | None:
    subject = rules.subject_of_item(kind, ckind, media_type)
    if subject == "dance_form" and not (category_domain == "dance" and category_parent is not None):
        return None   # a programme's page or another category page: not a dance form
    return subject


def item_cards(ctx: Ctx, ids: list[int]) -> dict[int, Card]:
    """Cards of the live items among ``ids``, whatever their subject."""
    if not ids:
        return {}
    db = ctx.db
    rows = db.execute(
        select(Item, Collection, Media, DimCategory.domain, DimCategory.parent_id, DimCategory.label)
        .outerjoin(Collection, Collection.item_id == Item.id).outerjoin(Media, Media.item_id == Item.id)
        .outerjoin(DimCategory, DimCategory.id == Collection.category_id)
        .where(Item.id.in_(ids), live_item(ctx.now))).all()
    if not rows:
        return {}
    live = [r[0].id for r in rows]
    covers, gurus, prices = _covers(db, live), _gurus_of(db, live), _prices(ctx, live)
    stats = {s.item_id: s for s in db.execute(select(ItemStats).where(ItemStats.item_id.in_(live))).scalars()}
    forms = dict(db.execute(select(ItemCategory.item_id, DimCategory.label).join(
        DimCategory, DimCategory.id == ItemCategory.category_id).where(
        ItemCategory.item_id.in_(live), ItemCategory.is_primary.is_(True))).all())
    levels = dict(db.execute(select(DimLevel.id, DimLevel.label)).all())
    mudras = {m.item_id: m for m in db.execute(select(Mudra).where(Mudra.item_id.in_(live))).scalars()}
    articles = dict(db.execute(select(Article.item_id, Article.published_on).where(Article.item_id.in_(live))).all())

    out: dict[int, Card] = {}
    for item, coll, media, domain, parent, category_label in rows:
        subject = item_subject(item.kind, coll.kind if coll else None, media.media_type if media else None,
                               domain, parent)
        if subject is None or subject not in rules.CARD_SUBJECTS:
            continue
        cover = ctx.media(covers.get(item.id), item.title)
        stat = stats.get(item.id)
        card = Card(subject=subject, id=item.id, title=item.title, url=ctx.url(subject, item.slug) or "",
                    image=cover, summary=item.short_description)
        if item.id in gurus:
            card.guru = gurus[item.id][1]
        if subject == "dance_form":
            card.title = category_label or item.title
        else:
            card.dance_form = forms.get(item.id)
        if coll is not None and subject == "class":
            card.level = levels.get(coll.level_id)
            card.format = coll.format
            card.starts_at = coll.starts_at
            card.venue = coll.venue
        if subject in ("class", "album", "collection", "video", "product"):
            card.price = prices.get(item.id)
        if stat is not None and stat.ratings_count and stat.avg_rating is not None:
            card.rating = Rating(average=float(stat.avg_rating), count=stat.ratings_count)
        if subject == "video" and media is not None:
            card.video = ctx.media(media, item.title)
            card.duration_s = media.duration_s
        if subject == "mudra" and item.id in mudras:
            card.summary = mudras[item.id].meaning or item.short_description
            card.meaning = mudras[item.id].meaning
        if subject == "article":
            card.published_on = articles.get(item.id)
        out[item.id] = card
    return out


def guru_cards(ctx: Ctx, ids: list[int]) -> dict[int, Card]:
    if not ids:
        return {}
    rows = ctx.db.execute(select(Contributor, ContributorProfile).outerjoin(
        ContributorProfile, ContributorProfile.contributor_id == Contributor.id)
        .where(Contributor.id.in_(ids), live_guru(ctx.now))).all()
    forms = dance_forms_of(ctx.db, [c.id for c, _ in rows])
    return {c.id: Card(subject="guru", id=c.id, title=c.display_name, url=ctx.guru_url(c.id, c.display_name) or "",
                       image=ctx.picture(p.profile_image_key if p else None, c.display_name),
                       summary=p.short_bio if p else None, dance_form=", ".join(forms.get(c.id, [])) or None)
            for c, p in rows}


def dance_forms_of(db: Session, contributor_ids: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = defaultdict(list)
    for cid, label in db.execute(select(ContributorCategory.contributor_id, DimCategory.label).join(
            DimCategory, DimCategory.id == ContributorCategory.category_id).where(
            ContributorCategory.contributor_id.in_(contributor_ids or [0]), ContributorCategory.is_active.is_(True))
            .order_by(DimCategory.sort_order, DimCategory.label)).all():
        out[cid].append(label)
    return out


def group_cards(ctx: Ctx, codes: list[str]) -> dict[str, Card]:
    if not codes:
        return {}
    counts = dict(ctx.db.execute(select(Mudra.group_id, func.count()).join(Item, Item.id == Mudra.item_id)
                                 .where(live_item(ctx.now)).group_by(Mudra.group_id)).all())
    return {g.code: Card(subject="mudra_group", id=g.code, title=g.label, url=ctx.url("mudra_group", g.code) or "",
                         image=ctx.picture(g.image_key, g.label), summary=g.description, count=counts.get(g.id, 0))
            for g in ctx.db.execute(select(DimMudraGroup).where(DimMudraGroup.code.in_(codes),
                                                                DimMudraGroup.is_active.is_(True))).scalars()}


def author_name(full_name: str | None) -> str:
    """A reviewer as the site shows them: first name and the initial of the last, or "A learner"."""
    parts = (full_name or "").split()
    if not parts:
        return "A learner"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


def testimonials(ctx: Ctx, ids: list[int]) -> dict[int, Testimonial]:
    if not ids:
        return {}
    rows = ctx.db.execute(
        select(RatingReview, Profile.full_name, Item).join(Item, Item.id == RatingReview.item_id)
        .join(Account, Account.id == RatingReview.account_id)
        .outerjoin(Profile, Profile.account_id == RatingReview.account_id)
        .where(RatingReview.id.in_(review_base(ctx.now).where(RatingReview.id.in_(ids))))).all()
    cards = item_cards(ctx, list({item.id for _, _, item in rows}))
    out = {}
    for review, name, item in rows:
        card = cards.get(item.id)
        out[review.id] = Testimonial(id=review.id, rating=review.rating, text=review.review_text.strip(),
                                     author=author_name(name), about=item.title,
                                     about_url=card.url if card else None, written_on=review.created_at.date())
    return out


# ---------------------------------------------------------------------------------------------------------------
# Entity pages: the page's own subject and the fields an "entity" fill reads (fill_rules.ENTITY_FIELDS)
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Entity:
    subject: str
    id: int | str
    title: str
    path: str                                  # its canonical address
    meta_title: str | None = None
    meta_description: str | None = None
    share_image: MediaOut | None = None
    refs: dict[str, Any] = field(default_factory=dict)      # what {subject} means for each query filter
    fields: dict[str, Any] = field(default_factory=dict)    # entity fields: str, Media, Cta, Ref, list


def _sections(db: Session, item_id: int) -> dict[str, str]:
    """An item's text sections by type, joined in order (rich text, made safe by the admin when saved)."""
    out: dict[str, list[str]] = defaultdict(list)
    for code, title, html in db.execute(
            select(DimSectionType.code, ContentSection.title, ContentSection.html_text)
            .join(DimSectionType, DimSectionType.id == ContentSection.section_type_id)
            .where(ContentSection.item_id == item_id)
            .order_by(ContentSection.display_order, ContentSection.id)).all():
        if html and html.strip():
            out[code].append(html)
    return {k: "\n".join(v) for k, v in out.items()}


def _item_media(ctx: Ctx, item_id: int, role: str) -> MediaOut | None:
    m = ctx.db.execute(select(Media).join(ItemMedia, ItemMedia.media_id == Media.item_id)
                       .join(Item, Item.id == Media.item_id)
                       .where(ItemMedia.item_id == item_id, ItemMedia.role == role, Item.deleted_at.is_(None))
                       .order_by(ItemMedia.display_order, ItemMedia.media_id)).scalars().first()
    return ctx.media(m)


def _members(ctx: Ctx, collection_id: int, live_only: bool):
    stmt = (select(Item, Membership, Media).join(Membership, Membership.item_id == Item.id)
            .outerjoin(Media, Media.item_id == Item.id)
            .where(Membership.collection_item_id == collection_id, Item.deleted_at.is_(None))
            .order_by(Membership.display_order, Item.id))
    if live_only:
        stmt = stmt.where(live_item(ctx.now))
    return ctx.db.execute(stmt).all()


BUY_LABELS = {"class": "Enrol", "album": "Buy the album", "collection": "Buy", "product": "Add to cart"}
LINK_LABELS = {"class": "View class", "album": "Listen", "video": "Watch", "article": "Read", "product": "View",
               "dance_form": "Explore", "mudra": "Learn this mudra", "mudra_group": "See the mudras"}


def _guru_fields(ctx: Ctx, cid: int, name: str) -> dict[str, Any]:
    profile = ctx.db.get(ContributorProfile, cid)
    url = ctx.guru_url(cid, name)
    forms = dance_forms_of(ctx.db, [cid]).get(cid, [])
    out: dict[str, Any] = {"guru": Ref("guru", cid), "guru_name": name, "guru_dance_forms": ", ".join(forms) or None,
                           "guru_photo": ctx.picture(profile.profile_image_key if profile else None, name),
                           "guru_bio_short": profile.short_bio if profile else None}
    if url:
        out["guru_link"] = Cta(label=f"About {name}", url=url, style="inline")
    return out


def load_item_entity(ctx: Ctx, subject: str, slug: str) -> Entity | None:
    db = ctx.db
    stmt = item_base(subject, ctx.now).where(Item.slug == slug)
    item_id = db.execute(stmt).scalar()
    if item_id is None:
        return None
    item = db.get(Item, item_id)
    coll = db.get(Collection, item_id)
    path = ctx.url(subject, item.slug) or ""
    sections = _sections(db, item_id)
    e = Entity(subject=subject, id=item_id, title=item.title, path=path, meta_title=item.meta_title,
               meta_description=item.meta_description or item.short_description,
               share_image=_item_media(ctx, item_id, "share"))
    f = e.fields
    f.update(title=item.title, short_description=item.short_description, body=sections.get("description"),
             cover=ctx.media(_covers(db, [item_id]).get(item_id), item.title),
             banner=_item_media(ctx, item_id, "banner"), self=Ref("item", item_id),
             link=Cta(label=LINK_LABELS.get(subject, "Find out more"), url=path, style="inline"))
    e.refs["item"] = item_id

    primary_category = db.execute(select(ItemCategory.category_id).where(
        ItemCategory.item_id == item_id, ItemCategory.is_primary.is_(True))).scalar()
    if coll is not None and coll.category_id and subject != "dance_form":
        primary_category = primary_category or coll.category_id
    if primary_category:
        e.refs["category"] = primary_category
    guru = _gurus_of(db, [item_id]).get(item_id)
    if guru:
        e.refs["contributor"] = guru[0]
        if subject in ("class", "video"):
            f.update(_guru_fields(ctx, *guru))
        if subject == "album":
            f["artist"] = Ref("guru", guru[0])

    if subject in BUY_LABELS:
        price = _prices(ctx, [item_id]).get(item_id)
        label = "Join free" if price and price.is_free and subject == "class" else BUY_LABELS[subject]
        f["buy_link"] = Cta(label=label, url=f"/cart?add={item_id}", style="primary")

    if subject == "class":
        f.update(what_you_learn=sections.get("what_you_learn"), who_its_for=sections.get("requirements"),
                 includes=sections.get("includes"), trailer=_item_media(ctx, item_id, "trailer"))
        if coll and coll.level_id:
            e.refs["level"] = coll.level_id
            f["level"] = db.execute(select(DimLevel.label).where(DimLevel.id == coll.level_id)).scalar()
        if primary_category:
            f["dance_form"] = db.execute(select(DimCategory.label).where(DimCategory.id == primary_category)).scalar()
    if subject in ("class", "album", "collection"):
        f["parts"] = [Part(id=m.id, position=n, title=m.title, summary=m.short_description,
                           duration_s=media.duration_s if media else None, is_preview=bool(member.is_preview))
                      for n, (m, member, media) in enumerate(_members(ctx, item_id, live_only=False), start=1)]
    if subject == "playlist":
        f["videos"] = [Ref("item", m.id) for m, _, media in _members(ctx, item_id, live_only=True)
                       if media is not None and media.media_type == "video"]
    if subject == "gallery":
        shown = []
        for m, _, media in _members(ctx, item_id, live_only=True):
            out = ctx.media(media, m.title)
            if out is not None:
                shown.append(GalleryMedia(id=m.id, title=m.title, caption=m.short_description, media=out))
        f["media"] = shown
    if subject == "video":
        f["video"] = ctx.media(db.get(Media, item_id), item.title)
    if subject == "article":
        published = db.execute(select(Article.published_on).where(Article.item_id == item_id)).scalar()
        f["published_on"] = _day(published) if published else None
    if subject == "page":
        e.refs["parent"] = item_id
        f["children"] = [Ref("item", i) for i in db.execute(
            item_base("page", ctx.now).where(Page.parent_item_id == item_id)
            .order_by(Page.display_order, Item.title, Item.id)).scalars()]
    if subject == "mudra":
        mudra = db.get(Mudra, item_id)
        group = db.get(DimMudraGroup, mudra.group_id)
        e.refs["mudra_group"] = mudra.group_id
        f.update(meaning=mudra.meaning, group=group.label)
        group_url = ctx.url("mudra_group", group.code)
        if group_url:
            f["group_link"] = Cta(label=f"All {group.label}", url=group_url, style="inline")
    if subject == "dance_form":
        e.refs["category"] = coll.category_id
        category = db.get(DimCategory, coll.category_id)
        e.title = f["title"] = category.label if not item.title else item.title
        f["quote"] = db.execute(select(ArtFormQuote.quote_text).where(ArtFormQuote.category_id == coll.category_id)
                                .order_by(ArtFormQuote.display_order, ArtFormQuote.contributor_id)).scalars().first()
    return e


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


GURU_PATH = re.compile(r"^(\d+)(?:-[a-z0-9-]*)?$")


def load_guru_entity(ctx: Ctx, slug: str) -> Entity | None:
    match = GURU_PATH.match(slug)
    if not match:
        return None
    cid = int(match.group(1))
    row = ctx.db.execute(select(Contributor, ContributorProfile).outerjoin(
        ContributorProfile, ContributorProfile.contributor_id == Contributor.id)
        .where(Contributor.id == cid, live_guru(ctx.now))).first()
    if row is None:
        return None
    c, p = row
    name = c.display_name
    path = ctx.guru_url(cid, name) or ""
    forms = ", ".join(dance_forms_of(ctx.db, [cid]).get(cid, [])) or None
    e = Entity(subject="guru", id=cid, title=name, path=path, meta_title=p.meta_title if p else None,
               meta_description=(p.meta_description or p.short_bio) if p else None,
               share_image=ctx.picture(p.share_image_key if p else None))
    e.refs["contributor"] = cid
    e.fields.update(title=name, name=name, short_description=p.short_bio if p else None,
                    body=p.biography if p else None, cover=ctx.picture(p.banner_image_key if p else None, name),
                    photo=ctx.picture(p.profile_image_key if p else None, name), dance_forms=forms,
                    link=Cta(label=f"About {name}", url=path, style="inline"), self=Ref("guru", cid))
    classes = _fixed_path(ctx, "dance_classes")   # its listing, filtered to this guru
    if classes:
        e.fields["classes_link"] = Cta(label=f"Classes with {name}", url=f"{classes}?contributor={cid}",
                                       style="inline")
    return e


def _fixed_path(ctx: Ctx, template_code: str) -> str | None:
    return ctx.db.execute(select(SitePage.path).join(CmsPageTemplate, CmsPageTemplate.site_page_id == SitePage.id)
                          .where(CmsPageTemplate.code == template_code)).scalar()


def load_group_entity(ctx: Ctx, code: str) -> Entity | None:
    g = ctx.db.execute(select(DimMudraGroup).where(DimMudraGroup.code == code,
                                                   DimMudraGroup.is_active.is_(True))).scalar()
    if g is None:
        return None
    path = ctx.url("mudra_group", g.code) or ""
    e = Entity(subject="mudra_group", id=g.code, title=g.label, path=path, meta_description=g.description,
               share_image=ctx.picture(g.image_key))
    e.refs["mudra_group"] = g.id
    e.fields.update(title=g.label, short_description=g.description, cover=ctx.picture(g.image_key, g.label),
                    link=Cta(label=LINK_LABELS["mudra_group"], url=path, style="inline"))
    return e


def load_entity(ctx: Ctx, subject: str, slug: str) -> Entity | None:
    """The live subject a page is about, or None (the page is then not found). Slugs are stored in lower case, so
    an address typed in capitals finds its subject too (on any database collation); the page's canonical_path
    then differs from the address and the website redirects to it."""
    found = _load_entity(ctx, subject, slug)
    if found is None and slug != slug.lower():
        found = _load_entity(ctx, subject, slug.lower())
    return found


def _load_entity(ctx: Ctx, subject: str, slug: str) -> Entity | None:
    if subject == "guru":
        return load_guru_entity(ctx, slug)
    if subject == "mudra_group":
        return load_group_entity(ctx, slug)
    if subject in ITEM_SUBJECTS:
        return load_item_entity(ctx, subject, slug)
    return None
