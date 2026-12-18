"""Page layouts: what each page of the public site shows (058: cms_page_template, cms_placement, cms_slot_fill and
cms_slot_pick). The site API (src/api) builds every page from these rows; this module is how the team edits them.

- A *template* is one fixed page (Home, Gurus ...) or the layout every page of one subject shares (every class,
  every guru ...).
- A *placement* puts a block (cms_block) in a zone of a template, in order, with an optional heading, version
  (variant) and dates.
- A *fill* says where one slot of a placement gets its content: the team's own words, a field of the page's
  subject, a rule ("6 most popular classes in this dance form"), a hand-picked list, or recommendations.

Every change is checked with the same rules the site API uses (app.fill_rules.check_template). A change that would
add a problem to the page is refused, with the problem in words, so the site never gets a page it cannot build.
Problems already there (from before) are shown on the page and do not block other edits.

Personalised placements (that replace a baseline placement for some visitors) are shown, but not edited here:
there is no intent engine to choose them yet (step 6).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import fill_rules as rules
from app import uploads
from app.content import ValidationError
from app.forms import Field, parse
from app.models import (Account, CmsBlock, CmsBlockSlot, CmsBlockVariant, CmsPageTemplate, CmsPlacement,
                        CmsSlotFill, CmsSlotPick, CmsZone, Collection, Contributor, DimMudraGroup, Item, Media,
                        RatingReview, SitePage)
from app.web import audit

SOURCE_LABELS = {
    "text": "Our own words",
    "entity": "From the page's subject",
    "query": "A rule (newest, most popular ...)",
    "picked": "Hand-picked",
    "recommend": "Recommended for the visitor",
}
SOURCE_HELP = {
    "text": "Words, a button or a picture you write here. The same on every page that uses this layout.",
    "entity": "A field of what the page is about, such as the class's title or the guru's photo.",
    "query": "The site picks the content by a rule, so it stays up to date by itself.",
    "picked": "The exact items you choose, in your order.",
    "recommend": "Chosen for each visitor once the recommendation engine exists. Until then the rule is used.",
}
SORT_LABELS = {"newest": "Newest first", "title": "By name", "popular": "Most popular", "rating": "Best rated",
               "display_order": "The team's order", "starts_soon": "Starting soonest", "relevance": "Relevance"}
FILTER_LABELS = {"category": "Dance form or style (category code)", "contributor": "Guru (number)",
                 "contributor_type": "Kind of person", "level": "Level (code)", "area": "Section",
                 "format": "Format", "cost": "Free or paid", "mudra_group": "Mudra group (code)",
                 "article_type": "Kind of article", "gallery_kind": "Kind of gallery",
                 "item": "Reviews of", "parent": "Pages under"}
FILTER_NAMES = tuple(FILTER_LABELS)
PICK_COLUMNS = {"item": "item_id", "contributor": "contributor_id", "review": "review_id"}


# ---------------------------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------------------------

def get_template(db: Session, template_id: int) -> CmsPageTemplate:
    t = db.get(CmsPageTemplate, template_id)
    if t is None:
        raise LookupError("template")
    return t


def get_placement(db: Session, t: CmsPageTemplate, placement_id: int) -> CmsPlacement:
    p = db.get(CmsPlacement, placement_id)
    if p is None or p.template_id != t.id:
        raise LookupError("placement")
    return p


def get_slot(db: Session, p: CmsPlacement, slot_id: int) -> CmsBlockSlot:
    s = db.get(CmsBlockSlot, slot_id)
    if s is None or s.block_id != p.block_id:
        raise LookupError("slot")
    return s


def address(db: Session, t: CmsPageTemplate) -> str:
    """Where the template's pages are: a fixed page's path, or the subject route with {slug} in it."""
    if t.site_page_id is not None:
        page = db.get(SitePage, t.site_page_id)
        return page.path if page else "?"
    return f"{t.route_prefix}/{{{'id-name' if t.subject == 'guru' else 'slug'}}}"


def fixed_path(db: Session, t: CmsPageTemplate) -> str | None:
    if t.site_page_id is None:
        return None
    page = db.get(SitePage, t.site_page_id)
    return page.path if page else None


def draft_example(db: Session, t: CmsPageTemplate) -> str | None:
    """A page of a subject layout from the admin's own data, drafts included (for a preview with drafts, when the
    site's sitemap, which lists live pages only, has none): the most recently changed one."""
    if not t.subject or not t.route_prefix:
        return None
    if t.subject == "guru":
        cid = db.execute(select(Contributor.id).where(
            Contributor.deleted_at.is_(None), Contributor.merged_into_id.is_(None),
            Contributor.is_in_house.is_(False)).order_by(Contributor.id.desc())).scalars().first()
        return f"{t.route_prefix}/{cid}" if cid else None
    if t.subject == "mudra_group":
        code = db.execute(select(DimMudraGroup.code).order_by(DimMudraGroup.sort_order, DimMudraGroup.id)).scalar()
        return f"{t.route_prefix}/{code}" if code else None
    rows = db.execute(select(Item).where(Item.deleted_at.is_(None), Item.status != "archived",
                                         Item.visibility == "public")
                      .order_by(Item.updated_at.desc(), Item.id.desc()).limit(500)).scalars()
    for item in rows:
        if item.slug and _item_subject(db, item) == t.subject:
            return f"{t.route_prefix}/{item.slug}"
    return None


def composition(db: Session, t: CmsPageTemplate) -> rules.Composition:
    placements = list(db.execute(select(CmsPlacement).where(CmsPlacement.template_id == t.id)).scalars())
    ids = [p.id for p in placements]
    fills = list(db.execute(select(CmsSlotFill).where(CmsSlotFill.placement_id.in_(ids))).scalars()) if ids else []
    picks: dict[int, list] = {}
    if fills:
        for k in db.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id.in_([f.id for f in fills]))
                            .order_by(CmsSlotPick.position)).scalars():
            picks.setdefault(k.fill_id, []).append(k)
    slots: dict[int, list] = {}
    for s in db.execute(select(CmsBlockSlot).order_by(CmsBlockSlot.sort_order, CmsBlockSlot.id)).scalars():
        slots.setdefault(s.block_id, []).append(s)
    return rules.Composition(
        template=t, placements=placements, fills=fills, picks=picks,
        blocks={b.id: b for b in db.execute(select(CmsBlock)).scalars()}, slots=slots,
        zones={z.id: z for z in db.execute(select(CmsZone)).scalars()},
        variants={v.id: v for v in db.execute(select(CmsBlockVariant)).scalars()})


def problems(db: Session, t: CmsPageTemplate) -> list[str]:
    return rules.check_template(composition(db, t))


def templates(db: Session) -> dict[str, list[dict]]:
    """Every template, fixed pages first (in the site's page order), then subject layouts by name."""
    counts = dict(db.execute(select(CmsPlacement.template_id, func.count())
                             .where(CmsPlacement.is_active.is_(True), CmsPlacement.replaces_placement_id.is_(None))
                             .group_by(CmsPlacement.template_id)).all())
    pages = {p.id: p for p in db.execute(select(SitePage)).scalars()}
    fixed, subject = [], []
    for t in db.execute(select(CmsPageTemplate).order_by(CmsPageTemplate.name)).scalars():
        row = {"t": t, "address": address(db, t), "blocks": counts.get(t.id, 0), "problems": len(problems(db, t))}
        if t.site_page_id is not None:
            page = pages.get(t.site_page_id)
            row["order"] = (page.sort_order if page else 9999, t.name)
            fixed.append(row)
        else:
            subject.append(row)
    fixed.sort(key=lambda r: r["order"])
    return {"fixed": fixed, "subject": subject}


@dataclass
class FillView:
    slot: CmsBlockSlot
    fill: CmsSlotFill | None
    summary: str
    picks: list[tuple[CmsSlotPick, str]] = field(default_factory=list)


@dataclass
class PlacementView:
    p: CmsPlacement
    block: CmsBlock
    variant: CmsBlockVariant | None
    fills: list[FillView]
    replacements: list[CmsPlacement] = field(default_factory=list)
    state: str = "on"         # on, off, scheduled, ended


def pick_name(db: Session, pick: CmsSlotPick) -> str:
    if pick.item_id is not None:
        item = db.get(Item, pick.item_id)
        if item is None:
            return f"Item {pick.item_id} (gone)"
        return f"{item.title}{'' if item.status == 'published' else ' (not live)'}"
    if pick.contributor_id is not None:
        person = db.get(Contributor, pick.contributor_id)
        return person.display_name if person else f"Person {pick.contributor_id} (gone)"
    if pick.review_id is not None:
        review = db.get(RatingReview, pick.review_id)
        return f"Review {pick.review_id}: {review.rating}★" if review else f"Review {pick.review_id} (gone)"
    return "?"


def fill_summary(fill: CmsSlotFill | None, slot: CmsBlockSlot, n_picks: int = 0) -> str:
    if fill is None:
        if rules._config(slot.fallback_value) is not None:
            return "Not set: the block's default is used"
        return "Not set" + (" (must be filled)" if slot.is_required else ": left out")
    cfg = rules._config(fill.config) or {}
    if fill.source == "text":
        if "text" in cfg:
            text = " ".join(str(cfg["text"]).split())
            return f"“{text[:80]}{'…' if len(text) > 80 else ''}”"
        if "label" in cfg:
            return f"Button “{cfg['label']}” → {cfg.get('url')}"
        return f"Picture {cfg['image_key']}" if cfg.get("image_key") else f"Video {cfg.get('video_url')}"
    if fill.source == "entity":
        return f"The page's {str(cfg.get('field', '')).replace('_', ' ')}"
    if fill.source in ("query", "recommend"):
        subject = rules.SUBJECTS.get(cfg.get("subject"))
        what = subject.label if subject else cfg.get("subject")
        bits = [f"{k} {v}" for k, v in cfg.items() if k in FILTER_NAMES]
        if cfg.get("exclude_subject"):
            bits.append("not this one")
        sort = SORT_LABELS.get(cfg.get("sort"), "usual order")
        head = "Recommended, until then: " if fill.source == "recommend" else ""
        return f"{head}{what}{' (' + ', '.join(bits) + ')' if bits else ''}, {sort.lower()}, up to {cfg.get('limit', 6)}"
    return f"{n_picks} hand-picked"


def _state(p: CmsPlacement, now: datetime) -> str:
    if not p.is_active:
        return "off"
    if p.starts_at is not None and p.starts_at > now:
        return "scheduled"
    if p.ends_at is not None and p.ends_at <= now:
        return "ended"
    return "on"


def template_view(db: Session, t: CmsPageTemplate, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    c = composition(db, t)
    fills = {(f.placement_id, f.slot_id): f for f in c.fills}
    zones = sorted(c.zones.values(), key=lambda z: z.sort_order)
    baseline = sorted((p for p in c.placements if p.replaces_placement_id is None),
                      key=lambda p: (p.sort_order, p.id))
    by_zone: dict[int, list[PlacementView]] = {z.id: [] for z in zones}
    for p in baseline:
        block = c.blocks[p.block_id]
        views = []
        for s in c.slots.get(p.block_id, []):
            f = fills.get((p.id, s.id))
            picks = c.picks.get(f.id, []) if f else []
            views.append(FillView(s, f, fill_summary(f, s, len(picks)), [(k, pick_name(db, k)) for k in picks]))
        by_zone[p.zone_id].append(PlacementView(
            p, block, c.variants.get(p.variant_id) if p.variant_id else None, views,
            [r for r in c.placements if r.replaces_placement_id == p.id], _state(p, now)))
    suited = {z.id: [b for b in sorted(c.blocks.values(), key=lambda b: b.name)
                     if b.is_active and z.code in (rules._config(b.suited_zones) or [])] for z in zones}
    return {"zones": [(z, by_zone[z.id], suited[z.id]) for z in zones], "problems": rules.check_template(c)}


def placement_view(db: Session, t: CmsPageTemplate, p: CmsPlacement) -> PlacementView:
    for _, placements, _ in template_view(db, t)["zones"]:
        for v in placements:
            if v.p.id == p.id:
                return v
    raise LookupError("placement")


# ---------------------------------------------------------------------------------------------------------------
# Changing, always checked against the fill rules
# ---------------------------------------------------------------------------------------------------------------

def _checked(db: Session, t: CmsPageTemplate, before: list[str]) -> None:
    """Refuse the change (the caller rolls back) if it adds a problem the page did not have."""
    db.flush()
    new = [x for x in problems(db, t) if x not in before]
    if new:
        raise ValidationError("That would break the page, so it was not saved: " + "; ".join(new[:3])
                              + ("" if len(new) <= 3 else f" (and {len(new) - 3} more)"))


def _touch(t: CmsPageTemplate, actor: Account) -> None:
    t.updated_at, t.updated_by = datetime.utcnow(), actor.id


def toggle_template(db: Session, actor: Account, t: CmsPageTemplate) -> str:
    t.is_active = not t.is_active
    _touch(t, actor)
    audit(db, actor, "layout.template", "cms_page_template", t.id, after={"is_active": t.is_active})
    db.commit()
    return ("Switched on: the site builds this page from its layout again." if t.is_active else
            "Switched off: the site answers 'page not found' for it.")


def placement_fields(db: Session, block_id: int) -> list[Field]:
    variants = {str(v.id): v.label or v.slug for v in db.execute(
        select(CmsBlockVariant).where(CmsBlockVariant.block_id == block_id)
        .order_by(CmsBlockVariant.priority.desc(), CmsBlockVariant.id)).scalars()}
    return [Field("heading", "Heading above the block", max=160,
                  help="Leave empty to use the block's own words."),
            Field("variant_id", "Version", "choice", choices=variants,
                  help="Empty: the site chooses (the first version in use)."),
            Field("starts_at", "Show from", "datetime", help="India time. Empty: straight away."),
            Field("ends_at", "Show until", "datetime", help="India time. Empty: no end."),
            Field("is_active", "Shown on the page", "bool")]


def _next_order(db: Session, t: CmsPageTemplate, zone_id: int) -> int:
    top = db.execute(select(func.max(CmsPlacement.sort_order)).where(
        CmsPlacement.template_id == t.id, CmsPlacement.zone_id == zone_id)).scalar()
    return (top or 0) + 10


def add_placement(db: Session, actor: Account, t: CmsPageTemplate, form) -> CmsPlacement:
    zone = db.get(CmsZone, int(form.get("zone_id") or 0))
    block = db.get(CmsBlock, int(form.get("block_id") or 0))
    if zone is None or block is None:
        raise ValidationError("Choose a zone and a block.")
    if zone.code not in (rules._config(block.suited_zones) or []) or not block.is_active:
        raise ValidationError(f"{block.name} can't go in {zone.name}.")
    heading = (form.get("heading") or "").strip()[:160] or None
    before = problems(db, t)
    p = CmsPlacement(template_id=t.id, zone_id=zone.id, block_id=block.id, sort_order=_next_order(db, t, zone.id),
                     heading=heading, is_active=True, priority=100, updated_by=actor.id)
    db.add(p)
    db.flush()
    _touch(t, actor)
    _checked(db, t, before + _required_unfilled(db, t, block, p))
    audit(db, actor, "layout.placement.add", "cms_placement", p.id,
          after={"template": t.code, "zone": zone.code, "block": block.slug})
    db.commit()
    return p


def _required_unfilled(db: Session, t: CmsPageTemplate, block: CmsBlock, p: CmsPlacement) -> list[str]:
    """A new placement starts empty. Its unfilled slots are filled next, so they don't stop it being added; they
    show as problems on the page until then."""
    return [f"{t.code} placement {p.id}: {block.slug}.{s.slug} must be filled"
            for s in db.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id == block.id)).scalars()]


def save_placement(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, form) -> None:
    data = parse(placement_fields(db, p.block_id), form)
    data["variant_id"] = int(data["variant_id"]) if data.get("variant_id") else None
    if data.get("starts_at") and data.get("ends_at") and data["ends_at"] <= data["starts_at"]:
        raise ValidationError("'Show until' must be after 'Show from'.")
    before = problems(db, t)
    changed = {}
    for k, v in data.items():
        if getattr(p, k) != v:
            changed[k] = (getattr(p, k), v)
            setattr(p, k, v)
    if not changed:
        return
    p.updated_at, p.updated_by = datetime.utcnow(), actor.id
    _touch(t, actor)
    _checked(db, t, before)
    audit(db, actor, "layout.placement", "cms_placement", p.id,
          before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()


def move_placement(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, direction: str) -> None:
    if direction not in ("up", "down"):
        raise ValidationError("Move up or down.")
    zone = list(db.execute(select(CmsPlacement).where(
        CmsPlacement.template_id == t.id, CmsPlacement.zone_id == p.zone_id,
        CmsPlacement.replaces_placement_id.is_(None)).order_by(CmsPlacement.sort_order, CmsPlacement.id)).scalars())
    i = zone.index(p)
    j = i - 1 if direction == "up" else i + 1
    if not 0 <= j < len(zone):
        return
    zone[i], zone[j] = zone[j], zone[i]
    for n, row in enumerate(zone, start=1):
        row.sort_order = n * 10
    _touch(t, actor)
    audit(db, actor, "layout.placement.move", "cms_placement", p.id, after={"direction": direction})
    db.commit()


# ---------------------------------------------------------------------------------------------------------------
# Slot fills
# ---------------------------------------------------------------------------------------------------------------

def sources_for(slot: CmsBlockSlot, subject: str | None) -> list[str]:
    allowed = rules.SLOT_SOURCES.get(slot.slot_type, set())
    return [s for s in rules.SOURCES if s in allowed and not (s == "entity" and subject is None)]


def entity_fields_for(slot: CmsBlockSlot, subject: str | None) -> list[str]:
    """The fields of the page's subject that suit the slot (for an entity fill)."""
    out = []
    for name, f in rules.ENTITY_FIELDS.get(subject or "", {}).items():
        if f.slot_type != slot.slot_type:
            continue
        if f.content_type and not rules.subjects_for(f.content_type) <= rules.subjects_for(slot.content_type):
            continue
        out.append(name)
    return out


def query_subjects_for(slot: CmsBlockSlot) -> list[str]:
    return [s for s in rules.SUBJECTS if s in rules.subjects_for(slot.content_type)]


def _text(form, name: str) -> str:
    raw = form.get(name)
    return raw.strip() if isinstance(raw, str) else ""


def picture_from_form(db: Session | None, form, current: str | None) -> str | None:
    """A media slot's picture: one chosen from the site's pictures (pick_key, already checked when it was added to
    the media library), or the picture field, which holds the picture now, a picture just uploaded from the admin's
    computer (checked here and given its web sizes), or a stored file's name typed in."""
    picked, typed = _text(form, "pick_key"), _text(form, "image_key")
    if picked:
        if typed.startswith(uploads.UPLOADED) and typed not in (picked, current):
            raise ValidationError("Choose one picture: upload one, or pick one already on the site, not both.")
        if picked != current and (db is None or not _in_library(db, picked)):
            raise ValidationError("That picture is not in the site's media library. Choose another.")
        return picked
    if not typed:
        return None
    if typed.startswith(uploads.UPLOADED) and typed != current:
        return uploads.claim(typed).key
    return typed


PICTURES_SHOWN = 24


def _photos():
    return (select(Media.storage_key).join(Item, Item.id == Media.item_id)
            .where(Media.media_type == "photo", Media.storage_key.is_not(None), Item.deleted_at.is_(None),
                   Item.status != "archived"))


def _in_library(db: Session, key: str) -> bool:
    return db.execute(_photos().where(Media.storage_key == key).limit(1)).first() is not None


def site_pictures(db: Session, q: str = "", limit: int = PICTURES_SHOWN) -> list[dict]:
    """Pictures already in the site's storage (photos in the media library), newest first, for a media slot.
    q matches the title, the alt text or the file name."""
    stmt = (_photos().add_columns(Item.title, Media.alt_text, Media.width, Media.height)
            .order_by(Item.updated_at.desc(), Item.id.desc()).limit(limit))
    q = q.strip()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Item.title.ilike(like, escape="\\") | Media.alt_text.ilike(like, escape="\\")
                          | Media.storage_key.ilike(like, escape="\\"))
    return [{"key": key, "title": title, "alt": alt or title, "size": f"{w} × {h}" if w and h else ""}
            for key, title, alt, w, h in db.execute(stmt).all() if rules.KEY.match(key or "")]


def config_from_form(slot: CmsBlockSlot, source: str, form, current: dict | None = None,
                     db: Session | None = None) -> dict | None:
    """The fill's config from the form of its source. Checked afterwards by the fill rules.
    current: the fill's config now, so an unchanged picture isn't checked again."""
    if source == "text":
        if slot.slot_type == "text":
            return {"text": _text(form, "text")}
        if slot.slot_type == "cta":
            cfg = {"label": _text(form, "label"), "url": _text(form, "url")}
            if _text(form, "style"):
                cfg["style"] = _text(form, "style")
            return cfg
        if slot.slot_type == "media":
            image = picture_from_form(db, form, (current or {}).get("image_key"))
            if image and _text(form, "video_url"):
                raise ValidationError("Give a picture or a video link, not both.")
            if image:
                return {"image_key": image}
            if _text(form, "video_url"):
                return {"video_url": _text(form, "video_url")}
            raise ValidationError("Give a picture or a video link.")
    if source == "entity":
        return {"field": _text(form, "field")}
    if source in ("query", "recommend"):
        cfg: dict[str, Any] = {"subject": _text(form, "subject")}
        for name in FILTER_NAMES:
            if _text(form, name):
                cfg[name] = _text(form, name)
        if _text(form, "sort"):
            cfg["sort"] = _text(form, "sort")
        limit = _text(form, "limit") or "6"
        if not limit.isdigit():
            raise ValidationError("'How many' must be a whole number.")
        cfg["limit"] = int(limit)
        if form.get("exclude_subject") in ("1", "on"):
            cfg["exclude_subject"] = True
        if form.get("search") in ("1", "on"):
            cfg["search"] = True
        facets = form.getlist("facets") if hasattr(form, "getlist") else []
        if facets:
            cfg["facets"] = [f for f in facets if f in FILTER_NAMES]
        return cfg
    if source == "picked":
        return None
    raise ValidationError("Choose where the content comes from.")


def _fill(db: Session, p: CmsPlacement, slot: CmsBlockSlot) -> CmsSlotFill | None:
    return db.execute(select(CmsSlotFill).where(CmsSlotFill.placement_id == p.id,
                                                CmsSlotFill.slot_id == slot.id)).scalar_one_or_none()


def _picks(db: Session, fill: CmsSlotFill | None) -> list[CmsSlotPick]:
    if fill is None:
        return []
    return list(db.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id == fill.id)
                           .order_by(CmsSlotPick.position)).scalars())


def _fill_problems(slot: CmsBlockSlot, source: str, config, subject: str | None, picks) -> None:
    issues = rules.check_fill(slot, source, config, subject, [rules.pick_target(k) for k in picks])
    if issues:
        raise ValidationError("Not saved: " + "; ".join(issues))


def save_fill(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, slot: CmsBlockSlot, form) -> str:
    source = _text(form, "source")
    if source not in sources_for(slot, t.subject):
        raise ValidationError("That kind of content can't fill this slot.")
    if source == "picked":
        raise ValidationError("Add the first item below to hand-pick this slot.")
    fill = _fill(db, p, slot)
    config = config_from_form(slot, source, form, fill.config if fill and fill.source == source else None, db)
    _fill_problems(slot, source, config, t.subject, [])
    before = problems(db, t)
    old = (fill.source, fill.config) if fill else None
    if fill is None:
        fill = CmsSlotFill(placement_id=p.id, slot_id=slot.id, source=source, config=config)
        db.add(fill)
    else:
        for k in _picks(db, fill):
            db.delete(k)
        fill.source, fill.config, fill.updated_at = source, config, datetime.utcnow()
    _touch(t, actor)
    _checked(db, t, before)
    audit(db, actor, "layout.fill", "cms_slot_fill", fill.id,
          before={"source": old[0], "config": old[1]} if old else None, after={"source": source, "config": config})
    db.commit()
    return f"{slot.label or slot.slug} saved."


def clear_fill(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, slot: CmsBlockSlot) -> str:
    fill = _fill(db, p, slot)
    if fill is None:
        return "It was not set."
    before = problems(db, t)
    old = {"source": fill.source, "config": fill.config, "picks": [rules.pick_target(k) for k in _picks(db, fill)]}
    for k in _picks(db, fill):
        db.delete(k)
    db.flush()
    db.delete(fill)
    _touch(t, actor)
    _checked(db, t, before)
    audit(db, actor, "layout.fill.clear", "cms_slot_fill", fill.id, before=old)
    db.commit()
    return f"{slot.label or slot.slug} cleared: the block's default is used, or it is left out."


# -- hand-picked lists --------------------------------------------------------------------------------------------

def pick_kinds(slot: CmsBlockSlot) -> list[str]:
    """What a pick in this slot can point at: item, contributor, review."""
    kinds = {rules.SUBJECTS[s].pick for s in rules.subjects_for(slot.content_type)} - {""}
    return [k for k in ("item", "contributor", "review") if k in kinds]


def _item_subject(db: Session, item: Item) -> str | None:
    ckind = mtype = None
    if item.kind == "collection":
        c = db.get(Collection, item.id)
        ckind = c.kind if c else None
        if ckind == "programme" and c is not None:
            return "class"
    if item.kind == "media":
        media = db.get(Media, item.id)
        mtype = media.media_type if media else None
    return rules.subject_of_item(item.kind, ckind, mtype)


def candidates(db: Session, slot: CmsBlockSlot, q: str, limit: int = 20) -> list[dict]:
    """Things that may be picked for the slot, matching the words: items of a suitable subject, people, reviews
    (by number). Drafts are listed too, marked, because a draft shows once it goes live."""
    q = (q or "").strip()
    allowed = rules.subjects_for(slot.content_type)
    out: list[dict] = []
    kinds = pick_kinds(slot)
    if "item" in kinds and q:
        stmt = (select(Item).where(Item.deleted_at.is_(None), Item.title.ilike(f"%{q}%"),
                                   Item.kind.in_(("collection", "media", "article", "product", "page", "mudra")))
                .order_by(Item.title, Item.id).limit(limit * 3))
        for item in db.execute(stmt).scalars():
            subject = _item_subject(db, item)
            if subject in allowed:
                out.append({"kind": "item", "id": item.id, "name": item.title, "what": rules.SUBJECTS[subject].label,
                            "live": item.status == "published"})
            if len(out) >= limit:
                break
    if "contributor" in kinds and q:
        stmt = (select(Contributor).where(Contributor.display_name.ilike(f"%{q}%"), Contributor.deleted_at.is_(None))
                .order_by(Contributor.display_name, Contributor.id).limit(limit))
        for person in db.execute(stmt).scalars():
            out.append({"kind": "contributor", "id": person.id, "name": person.display_name, "what": "Guru or artist",
                        "live": person.profile_status == "published"})
    if "review" in kinds and q.isdigit():
        review = db.get(RatingReview, int(q))
        if review is not None:
            out.append({"kind": "review", "id": review.id, "name": f"Review {review.id}: {review.rating}★",
                        "what": "Review", "live": review.status == "approved"})
    return out


def _check_target(db: Session, slot: CmsBlockSlot, kind: str, target_id: int) -> None:
    if kind not in pick_kinds(slot):
        raise ValidationError("That can't be picked for this slot.")
    if kind == "item":
        item = db.get(Item, target_id)
        if item is None or item.deleted_at is not None:
            raise ValidationError("That item was not found.")
        subject = _item_subject(db, item)
        if subject not in rules.subjects_for(slot.content_type):
            raise ValidationError(f"“{item.title}” is not something this slot shows.")
    elif kind == "contributor":
        person = db.get(Contributor, target_id)
        if person is None or person.deleted_at is not None:
            raise ValidationError("That person was not found.")
    else:
        review = db.get(RatingReview, target_id)
        if review is None:
            raise ValidationError("That review was not found.")
        if review.status != "approved":
            raise ValidationError("Only an approved review can be shown on the site.")


def add_pick(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, slot: CmsBlockSlot, form) -> str:
    kind = _text(form, "kind")
    raw = _text(form, "target_id")
    if kind not in PICK_COLUMNS or not raw.isdigit():
        raise ValidationError("Choose what to add.")
    target_id = int(raw)
    _check_target(db, slot, kind, target_id)
    if "picked" not in sources_for(slot, t.subject):
        raise ValidationError("This slot can't be hand-picked.")
    fill = _fill(db, p, slot)
    picks = _picks(db, fill) if fill is not None and fill.source == "picked" else []
    if any(getattr(k, PICK_COLUMNS[kind]) == target_id for k in picks):
        raise ValidationError("It is already in the list.")
    new = CmsSlotPick(position=len(picks) + 1, **{PICK_COLUMNS[kind]: target_id})
    _fill_problems(slot, "picked", None, t.subject, picks + [new])
    before = problems(db, t)
    if fill is None:
        fill = CmsSlotFill(placement_id=p.id, slot_id=slot.id, source="picked", config=None)
        db.add(fill)
        db.flush()
    elif fill.source != "picked":
        audit(db, actor, "layout.fill", "cms_slot_fill", fill.id, before={"source": fill.source, "config": fill.config},
              after={"source": "picked"})
        fill.source, fill.config = "picked", None
    fill.updated_at = datetime.utcnow()
    new.fill_id = fill.id
    db.add(new)
    _touch(t, actor)
    _checked(db, t, before)
    audit(db, actor, "layout.pick.add", "cms_slot_pick", fill.id, after={kind: target_id, "position": new.position})
    db.commit()
    return "Added to the list."


def _renumber(db: Session, picks: list[CmsSlotPick]) -> None:
    """Positions are unique per fill, so they move out of the way first."""
    for k in picks:
        k.position = k.position + 1000
    db.flush()
    for n, k in enumerate(picks, start=1):
        k.position = n
    db.flush()


def remove_pick(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, slot: CmsBlockSlot,
                pick_id: int) -> str:
    fill = _fill(db, p, slot)
    picks = _picks(db, fill)
    pick = next((k for k in picks if k.id == pick_id), None)
    if pick is None:
        raise ValidationError("That is not in the list.")
    if len(picks) == 1:
        raise ValidationError("It is the last one. Clear the slot, or choose another kind of content, instead.")
    before = problems(db, t)
    target = rules.pick_target(pick)
    db.delete(pick)
    db.flush()
    _renumber(db, [k for k in picks if k.id != pick_id])
    _touch(t, actor)
    _checked(db, t, before)
    audit(db, actor, "layout.pick.remove", "cms_slot_pick", fill.id,
          before={target: getattr(pick, PICK_COLUMNS[target])})
    db.commit()
    return "Taken out of the list."


def move_pick(db: Session, actor: Account, t: CmsPageTemplate, p: CmsPlacement, slot: CmsBlockSlot, pick_id: int,
              direction: str) -> None:
    picks = _picks(db, _fill(db, p, slot))
    i = next((n for n, k in enumerate(picks) if k.id == pick_id), None)
    if i is None or direction not in ("up", "down"):
        raise ValidationError("That is not in the list.")
    j = i - 1 if direction == "up" else i + 1
    if not 0 <= j < len(picks):
        return
    picks[i], picks[j] = picks[j], picks[i]
    _renumber(db, picks)
    _touch(t, actor)
    audit(db, actor, "layout.pick.move", "cms_slot_pick", picks[j].fill_id, after={"pick": pick_id, "direction": direction})
    db.commit()
