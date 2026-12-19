"""Fill rules: what may go into each slot of a page composition (058_page_composer.sql).

One module, read by the admin (when the team edits a page) and by the public site API (when it builds a page),
so both agree on what a valid composition is. It has no database access and no presentation code: callers pass
rows (ORM objects, or anything with the same attribute names) and get back a list of problems in plain words.
An empty list means valid.

The words used here:

- A *page subject* is the one thing an entity page is about: a class, a guru, a dance form, a mudra. A fixed page
  (Home, Gurus, Shop) has no subject.
- A slot is filled from one *source*:
  - ``text``: the editor's own words, button or picture, kept in the fill's config
  - ``entity``: a field of the page's subject, such as the guru's name (entity pages only)
  - ``query``: a rule, such as "classes in this dance form, most popular first, 6"
  - ``picked``: a hand-chosen list, in order (cms_slot_pick)
  - ``recommend``: from the recommendation engine. Until it exists the API treats it as its ``query``
- A slot's ``content_type`` (cms_block_slot) says which subjects may appear in it. ``card`` accepts any subject
  that has a card (a class, an album, a video, a guru ...), so the same grid shows classes on one page and videos
  on another (the PDF's content swap test).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SOURCES = ("text", "entity", "query", "picked", "recommend")

# Which sources each slot type accepts.
SLOT_SOURCES: dict[str, set[str]] = {
    "text": {"text", "entity"},
    "media": {"text", "entity"},
    "cta": {"text", "entity"},
    "content_ref": {"entity", "picked", "query", "recommend"},
    "content_array": {"entity", "picked", "query", "recommend"},
}

SUBJECT = "{subject}"   # in a query, stands for the page's own subject
ANY = "any"             # in a search query, every card subject


# ---------------------------------------------------------------------------------------------------------------
# Subjects: the kinds of thing a slot can show, or a page can be about
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Subject:
    code: str
    label: str
    pick: Literal["item", "contributor", "review", ""]   # what a hand-picked row points at; "" cannot be picked
    filters: frozenset[str] = frozenset()                # query filters it accepts
    sorts: frozenset[str] = frozenset({"newest", "title"})
    card: bool = True                                    # appears in "card" slots


_ITEM_SORTS = frozenset({"newest", "title", "popular", "rating", "display_order"})

SUBJECTS: dict[str, Subject] = {s.code: s for s in (
    Subject("class", "Class, workshop or webinar", "item",
            frozenset({"category", "contributor", "level", "area", "format", "cost"}),
            _ITEM_SORTS | {"starts_soon"}),
    Subject("album", "Music album", "item", frozenset({"category", "contributor", "cost"}), _ITEM_SORTS),
    Subject("collection", "Collection or project", "item", frozenset({"category", "contributor"}), _ITEM_SORTS),
    Subject("playlist", "Free video series", "item", frozenset({"category", "contributor"}), _ITEM_SORTS),
    Subject("gallery", "Photo or video gallery section", "item", frozenset({"gallery_kind"}),
            frozenset({"display_order", "newest", "title"})),
    Subject("video", "Video", "item", frozenset({"category", "contributor", "cost"}), _ITEM_SORTS),
    Subject("article", "Article", "item", frozenset({"article_type", "category", "contributor"}),
            frozenset({"newest", "title"})),
    Subject("product", "Product", "item", frozenset({"category"}), _ITEM_SORTS),
    Subject("page", "Page", "item", frozenset({"parent"}), frozenset({"display_order", "title"})),
    Subject("mudra", "Mudra", "item", frozenset({"mudra_group"}), frozenset({"display_order", "title"})),
    Subject("mudra_group", "Mudra group", "", frozenset(), frozenset({"display_order"})),
    Subject("dance_form", "Dance form", "item", frozenset({"area"}), frozenset({"display_order", "title", "popular"})),
    Subject("guru", "Guru or artist", "contributor", frozenset({"category", "contributor_type"}),
            frozenset({"display_order", "title", "popular"})),
    # Not cards: reviews feed testimonials, parts are a class's lessons or an album's tracks, gallery media
    # are the photos and videos inside one gallery section.
    Subject("review", "Review", "review", frozenset({"item", "contributor", "category"}),
            frozenset({"newest", "rating"}), card=False),
    Subject("part", "Lesson or track", "", card=False),
    Subject("gallery_media", "Photo or video in a gallery", "", card=False),
)}

CARD_SUBJECTS = frozenset(code for code, s in SUBJECTS.items() if s.card)

# A slot's content_type, and the subjects it accepts.
CONTENT_TYPES: dict[str, frozenset[str]] = {
    "card": CARD_SUBJECTS,
    "programme": frozenset({"class"}),
    "event": frozenset({"class"}),      # a class whose format is workshop or webinar
    "guru": frozenset({"guru"}),
    "dance_form": frozenset({"dance_form"}),
    "video": frozenset({"video"}),
    "mudra": frozenset({"mudra"}),
    "testimonial": frozenset({"review"}),
    "part": frozenset({"part"}),
    "gallery_media": frozenset({"gallery_media"}),
}

# The subjects a page can be about (cms_page_template.subject).
PAGE_SUBJECTS = ("class", "album", "collection", "playlist", "gallery", "video", "article", "product", "page",
                 "mudra", "mudra_group", "dance_form", "guru")

# Allowed values of the filters that take a fixed list.
FILTER_VALUES: dict[str, frozenset[str]] = {
    "format": frozenset({"class", "workshop", "webinar"}),
    "cost": frozenset({"free", "paid"}),
    "area": frozenset({"dance", "music", "culture"}),
    "gallery_kind": frozenset({"photo", "video"}),
    "contributor_type": frozenset({"guru", "artist", "producer"}),
    "article_type": frozenset({"latest_update", "media"}),
}

# Which page subjects can stand in for "{subject}" in each filter. On a class page, category "{subject}" means
# the class's dance form, and contributor "{subject}" its main guru.
SUBJECT_FILTERS: dict[str, frozenset[str]] = {
    "category": frozenset({"dance_form", "class", "album", "video", "playlist", "collection"}),
    "contributor": frozenset({"guru", "class", "album", "video", "playlist", "collection"}),
    "mudra_group": frozenset({"mudra_group", "mudra"}),
    "level": frozenset({"class"}),
    "item": frozenset({"class", "album", "collection", "playlist", "video", "product"}),
    "parent": frozenset({"page"}),
}


# ---------------------------------------------------------------------------------------------------------------
# Entity fields: what an "entity" fill may read from the page's subject
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class EntityField:
    slot_type: str
    content_type: str | None = None   # for content_ref and content_array fields


def _common(ref: str) -> dict[str, EntityField]:
    return {"title": EntityField("text"), "short_description": EntityField("text"), "body": EntityField("text"),
            "cover": EntityField("media"), "banner": EntityField("media"), "link": EntityField("cta"),
            "self": EntityField("content_ref", ref)}


def _guru() -> dict[str, EntityField]:
    """The main guru of a class or video, for a compact guru profile on its page."""
    return {"guru": EntityField("content_ref", "guru"), "guru_name": EntityField("text"),
            "guru_photo": EntityField("media"), "guru_bio_short": EntityField("text"),
            "guru_dance_forms": EntityField("text"), "guru_link": EntityField("cta")}


BUY = {"buy_link": EntityField("cta")}   # add to cart, or enrol

ENTITY_FIELDS: dict[str, dict[str, EntityField]] = {
    "class": {**_common("programme"), **_guru(), **BUY,
              "what_you_learn": EntityField("text"), "who_its_for": EntityField("text"),
              "includes": EntityField("text"), "level": EntityField("text"), "dance_form": EntityField("text"),
              "trailer": EntityField("media"), "parts": EntityField("content_array", "part")},
    "album": {**_common("card"), **BUY, "parts": EntityField("content_array", "part"),
              "artist": EntityField("content_ref", "guru")},
    "collection": {**_common("card"), **BUY, "parts": EntityField("content_array", "part")},
    "playlist": {**_common("card"), "videos": EntityField("content_array", "video")},
    "gallery": {**_common("card"), "media": EntityField("content_array", "gallery_media")},
    "video": {**_common("video"), **_guru(), "video": EntityField("media")},
    "article": {**_common("card"), "published_on": EntityField("text")},
    "product": {**_common("card"), **BUY},
    "page": {**_common("card"), "children": EntityField("content_array", "card")},
    "mudra": {**_common("mudra"), "meaning": EntityField("text"), "group": EntityField("text"),
              "group_link": EntityField("cta")},
    "mudra_group": {"title": EntityField("text"), "short_description": EntityField("text"),
                    "cover": EntityField("media"), "link": EntityField("cta")},
    "dance_form": {**_common("dance_form"), "quote": EntityField("text")},
    "guru": {"title": EntityField("text"), "name": EntityField("text"), "short_description": EntityField("text"),
             "body": EntityField("text"), "cover": EntityField("media"), "photo": EntityField("media"),
             "dance_forms": EntityField("text"), "link": EntityField("cta"), "classes_link": EntityField("cta"),
             "self": EntityField("content_ref", "guru")},
}


# ---------------------------------------------------------------------------------------------------------------
# The config of each source (cms_slot_fill.config)
# ---------------------------------------------------------------------------------------------------------------

CTA_STYLES = ("ghost", "inline", "primary", "sticky", "floating")
URL = re.compile(r"^(/[^\s]*|#[A-Za-z][\w\-]*|https://[^\s]+|mailto:[^\s]+|tel:[+0-9 ]+)$")
KEY = re.compile(r"^(?![ /])(?!.*//)(?!.*(?:^|/)\.\.(?:/|$))(?!.*[ ]$)[^\x00-\x1f\x7f\\?#]+$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextConfig(_Strict):
    text: str = Field(min_length=1)


class CtaConfig(_Strict):
    label: str = Field(min_length=1, max_length=60)
    url: str
    style: Literal["ghost", "inline", "primary", "sticky", "floating"] | None = None

    @model_validator(mode="after")
    def _url(self):
        if not URL.match(self.url):
            raise ValueError("the link must start with /, #, https://, mailto: or tel:")
        return self


class MediaConfig(_Strict):
    image_key: str | None = None   # a picture uploaded to the site's storage
    video_url: str | None = None   # https link to a hosted video (YouTube, Vimeo)

    @model_validator(mode="after")
    def _one(self):
        if (self.image_key is None) == (self.video_url is None):
            raise ValueError("give a picture or a video link, not both and not neither")
        if self.image_key is not None and not KEY.match(self.image_key):
            raise ValueError("the picture name has characters it cannot have")
        if self.video_url is not None and not self.video_url.startswith("https://"):
            raise ValueError("a video link starts with https://")
        return self


class EntityConfig(_Strict):
    field: str


class QueryConfig(_Strict):
    subject: str
    category: str | None = None        # dim_category code, or {subject}
    contributor: str | None = None     # usr_contributors id, or {subject}
    contributor_type: str | None = None
    level: str | None = None           # dim_level code, or {subject}
    area: str | None = None
    format: str | None = None
    cost: str | None = None
    mudra_group: str | None = None     # dim_mudra_group code, or {subject}
    article_type: str | None = None
    gallery_kind: str | None = None
    item: str | None = None            # reviews of an item: {subject}
    parent: str | None = None          # pages under a page: {subject}
    search: bool = False               # match the visitor's search words (the search page)
    exclude_subject: bool = False      # leave out the page's own subject ("other gurus you might like")
    sort: str | None = None            # None: the subject's usual order (newest first, or the team's order)
    limit: int = Field(default=6, ge=1, le=1000)
    facets: list[str] = Field(default_factory=list)   # filters the visitor can change (listing pages)

    def filters(self) -> dict[str, str]:
        names = ("category", "contributor", "contributor_type", "level", "area", "format", "cost", "mudra_group",
                 "article_type", "gallery_kind", "item", "parent")
        return {n: getattr(self, n) for n in names if getattr(self, n) is not None}


def _config(raw: Any) -> Any:
    """A fill's config as Python: the ORM gives a dict, a parsed SQL seed gives a JSON string."""
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _errors(exc: ValidationError) -> list[str]:
    out = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"])
        message = err["msg"].removeprefix("Value error, ")
        out.append(f"{where}: {message}" if where else message)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Checking one fill
# ---------------------------------------------------------------------------------------------------------------

def subjects_for(content_type: str | None) -> frozenset[str]:
    return CONTENT_TYPES.get(content_type or "", frozenset())


def check_query(cfg: QueryConfig, slot, page_subject: str | None) -> list[str]:
    problems: list[str] = []
    allowed = subjects_for(slot.content_type)
    if cfg.subject == ANY:
        # The search page: any card that matches the words, in any subject.
        if not cfg.search:
            problems.append(f"subject {ANY} is only for search")
        if slot.content_type != "card":
            problems.append(f"subject {ANY} needs a card slot")
        if cfg.filters() or cfg.exclude_subject or cfg.facets or cfg.sort != "relevance":
            problems.append(f"a search across every subject takes no filters and sorts by relevance")
        if slot.max_length and cfg.limit > slot.max_length:
            problems.append(f"limit {cfg.limit} is more than the slot's {slot.max_length}")
        return problems
    subject = SUBJECTS.get(cfg.subject)
    if subject is None:
        return [f"unknown subject {cfg.subject!r}"]
    if cfg.subject not in allowed:
        problems.append(f"a {slot.content_type} slot cannot show {cfg.subject}")
    for name, value in cfg.filters().items():
        if name not in subject.filters:
            problems.append(f"{cfg.subject} cannot be filtered by {name}")
            continue
        if value == SUBJECT:
            if page_subject is None:
                problems.append(f"{name} {SUBJECT} needs an entity page")
            elif page_subject not in SUBJECT_FILTERS.get(name, frozenset()):
                problems.append(f"a {page_subject} page cannot supply {name} {SUBJECT}")
        elif name in FILTER_VALUES and value not in FILTER_VALUES[name]:
            problems.append(f"{name} must be one of {sorted(FILTER_VALUES[name])}")
        elif name in ("item", "parent"):
            problems.append(f"{name} can only be {SUBJECT}")
        elif name == "contributor" and not value.isdigit():
            problems.append(f"contributor must be a number or {SUBJECT}")
    if cfg.sort is not None and cfg.sort not in subject.sorts:
        problems.append(f"{cfg.subject} cannot be sorted by {cfg.sort}")
    if cfg.exclude_subject and page_subject != cfg.subject:
        problems.append(f"leaving out the page's subject needs a {cfg.subject} page")
    for facet in cfg.facets:
        if facet not in subject.filters:
            problems.append(f"{cfg.subject} has no filter {facet!r} to offer visitors")
    if slot.content_type == "event" and cfg.format not in ("workshop", "webinar"):
        problems.append("an event slot needs format workshop or webinar")
    if slot.slot_type == "content_ref" and cfg.limit != 1:
        problems.append("a slot for one item takes limit 1")
    elif slot.max_length and cfg.limit > slot.max_length:
        problems.append(f"limit {cfg.limit} is more than the slot's {slot.max_length}")
    return problems


def check_fill(slot, source: str, config: Any, page_subject: str | None,
               picks: Iterable[str] = ()) -> list[str]:
    """Problems with filling ``slot`` (a cms_block_slot) from ``source`` with ``config``, on a page about
    ``page_subject`` (None on a fixed page). ``picks`` is what each hand-picked row points at: "item",
    "contributor" or "review", in order."""
    config = _config(config)
    picks = list(picks)
    if source not in SOURCES:
        return [f"unknown source {source!r}"]
    if source not in SLOT_SOURCES.get(slot.slot_type, set()):
        return [f"a {slot.slot_type} slot cannot be filled from {source}"]
    if source != "picked" and picks:
        return ["only a hand-picked fill has picked rows"]

    if source == "text":
        model = {"text": TextConfig, "media": MediaConfig, "cta": CtaConfig}[slot.slot_type]
        try:
            parsed = model.model_validate(config or {})
        except ValidationError as exc:
            return _errors(exc)
        if isinstance(parsed, TextConfig) and slot.max_length and len(parsed.text) > slot.max_length:
            return [f"the text is {len(parsed.text)} characters; the most is {slot.max_length}"]
        return []

    if source == "entity":
        try:
            cfg = EntityConfig.model_validate(config or {})
        except ValidationError as exc:
            return _errors(exc)
        if page_subject is None:
            return ["a fixed page has no subject to read from"]
        found = ENTITY_FIELDS.get(page_subject, {}).get(cfg.field)
        if found is None:
            return [f"a {page_subject} has no field {cfg.field!r}"]
        if found.slot_type != slot.slot_type:
            return [f"{page_subject}.{cfg.field} is {found.slot_type}, the slot is {slot.slot_type}"]
        if found.content_type and not subjects_for(found.content_type) <= subjects_for(slot.content_type):
            return [f"{page_subject}.{cfg.field} gives {found.content_type}, the slot takes {slot.content_type}"]
        return []

    if source in ("query", "recommend"):
        try:
            cfg = QueryConfig.model_validate(config or {})
        except ValidationError as exc:
            return _errors(exc)
        return check_query(cfg, slot, page_subject)

    # picked
    if config not in (None, {}):
        return ["a hand-picked fill has no config; its items are its picked rows"]
    if not picks:
        return ["pick at least one"]
    problems = []
    targets = {SUBJECTS[s].pick for s in subjects_for(slot.content_type)} - {""}
    for position, target in enumerate(picks, start=1):
        if target not in targets:
            problems.append(f"pick {position} is a {target}; the slot takes {', '.join(sorted(targets)) or 'none'}")
    limit = 1 if slot.slot_type == "content_ref" else slot.max_length
    if limit and len(picks) > limit:
        problems.append(f"{len(picks)} picked; the most is {limit}")
    return problems


def pick_target(pick) -> str:
    """What a cms_slot_pick row points at."""
    set_ = [name for name, col in (("item", "item_id"), ("contributor", "contributor_id"), ("review", "review_id"))
            if getattr(pick, col, None) is not None]
    return set_[0] if len(set_) == 1 else "nothing" if not set_ else "several"


def subject_of_item(kind: str, collection_kind: str | None = None, media_type: str | None = None) -> str | None:
    """The subject of a cnt_item, from its kind and, for collections and media, their own kind. Lets the admin
    and the API check that a hand-picked item suits its slot."""
    if kind == "collection":
        return {"programme": "class", "album": "album", "collection": "collection", "project": "collection",
                "video_playlist": "playlist", "playlist": "album", "photo_gallery": "gallery",
                "video_gallery": "gallery", "category": "dance_form"}.get(collection_kind or "")
    if kind == "media":
        return "video" if media_type == "video" else None
    return {"article": "article", "product": "product", "page": "page", "mudra": "mudra"}.get(kind)


# ---------------------------------------------------------------------------------------------------------------
# Checking a whole page template
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Composition:
    """Everything needed to check one template. Rows are ORM objects or anything with the same attributes."""
    template: Any
    placements: list[Any]
    fills: list[Any]                                    # the fills of these placements
    picks: dict[int, list[Any]] = field(default_factory=dict)   # fill id -> its picks, in order
    blocks: dict[int, Any] = field(default_factory=dict)        # every block, by id
    slots: dict[int, list[Any]] = field(default_factory=dict)   # block id -> its slots
    zones: dict[int, Any] = field(default_factory=dict)         # every zone, by id
    variants: dict[int, Any] = field(default_factory=dict)      # every variant, by id


def _has_conditions(p) -> bool:
    return any(getattr(p, name, None) is not None
               for name in ("experience_id", "learning_states", "confidence_min", "confidence_max"))


def check_template(c: Composition) -> list[str]:
    t = c.template
    problems: list[str] = []
    name = t.code
    if (t.site_page_id is None) == (t.subject is None):
        problems.append(f"{name}: a template is either for a fixed page or for a subject, not both or neither")
    if t.subject is not None and t.subject not in PAGE_SUBJECTS:
        problems.append(f"{name}: unknown subject {t.subject!r}")
    if t.subject is not None and not (t.route_prefix or "").startswith("/"):
        problems.append(f"{name}: a subject template needs a route prefix starting with /")
    subject = t.subject

    by_id = {p.id: p for p in c.placements}
    for p in c.placements:
        where = f"{name} placement {p.id}"
        block = c.blocks.get(p.block_id)
        zone = c.zones.get(p.zone_id)
        if block is None or zone is None:
            problems.append(f"{where}: unknown block or zone")
            continue
        zones_ok = _config(block.suited_zones) or []
        if zone.code not in zones_ok:
            problems.append(f"{where}: {block.slug} does not suit the {zone.code} zone")
        if not block.is_active and p.is_active:
            problems.append(f"{where}: {block.slug} is not in use")
        if p.variant_id is not None:
            variant = c.variants.get(p.variant_id)
            if variant is None or variant.block_id != p.block_id:
                problems.append(f"{where}: the variant is not one of {block.slug}'s")
        if p.replaces_placement_id is not None:
            target = by_id.get(p.replaces_placement_id)
            if target is None:
                problems.append(f"{where}: replaces a placement that is not on this page")
            elif target.zone_id != p.zone_id:
                problems.append(f"{where}: replaces a placement in another zone")
            elif target.replaces_placement_id is not None:
                problems.append(f"{where}: replaces a placement that is itself a replacement")
            if p.replaces_placement_id == p.id:
                problems.append(f"{where}: replaces itself")
        elif _has_conditions(p):
            problems.append(f"{where}: only a placement that replaces another may have visitor conditions")
        low, high = getattr(p, "confidence_min", None), getattr(p, "confidence_max", None)
        if low is not None and high is not None and float(low) > float(high):
            problems.append(f"{where}: the lowest confidence is above the highest")

        fills = [f for f in c.fills if f.placement_id == p.id]
        slots = {s.id: s for s in c.slots.get(p.block_id, [])}
        filled = set()
        for f in fills:
            slot = slots.get(f.slot_id)
            if slot is None:
                problems.append(f"{where}: fill {f.id} is for a slot {block.slug} does not have")
                continue
            if f.slot_id in filled:
                problems.append(f"{where}: slot {slot.slug} is filled twice")
            filled.add(f.slot_id)
            targets = [pick_target(k) for k in c.picks.get(f.id, [])]
            for issue in check_fill(slot, f.source, f.config, subject, targets):
                problems.append(f"{where} {block.slug}.{slot.slug}: {issue}")
        for slot in slots.values():
            if slot.is_required and slot.id not in filled and _config(slot.fallback_value) is None:
                problems.append(f"{where}: {block.slug}.{slot.slug} must be filled")

    baseline = [p for p in c.placements if p.replaces_placement_id is None and p.is_active]
    for zone in c.zones.values():
        if not zone.can_skip and not any(p.zone_id == zone.id for p in baseline):
            problems.append(f"{name}: the {zone.code} zone cannot be left out and has nothing in it")
    return problems
