"""The deterministic page composer (PDF section 9.1, with ADR-009: compositions are data).

``compose`` builds one page:

1. **Route.** The path is a fixed page (cnt_site_page.path) or a subject page (a template's route prefix and one
   more segment, the subject's slug). An exact fixed page wins, so /music is the Music page and /music/x an album.
   A subject that is missing or not live is not found.
2. **Intent.** The IntentProvider says how much is known about the visitor. With depth ``none`` (``NoIntent``, until
   the intent engine exists) only baseline placements are used: no replacements, no promotion.
3. **Placements.** The template's active baseline placements whose block is in use and whose time window holds
   now, in zone order and then their own order.
4. **Slots.** Each slot of each block takes its fill: the editor's words (``text``), a field of the page's subject
   (``entity``), a rule (``query``; ``recommend`` runs its query until the engine exists) or a hand-picked list
   (``picked``). Everything to show is loaded at once for the whole page (content.Hydrator).
5. **Fallbacks.** An empty slot takes the slot's fallback value. A block whose required slot is still empty is
   left out, and the rest of the page stands (the Fallback Principle).

The fill rules (app.fill_rules) are the admin's: a fill the rules refuse is skipped here, never shown half-made.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import fill_rules as rules
from app.models import (CmsBlock, CmsBlockSlot, CmsBlockVariant, CmsLayout, CmsPageTemplate, CmsPlacement,
                        CmsSlotFill, CmsSlotPick, CmsZone, SitePage)
from site_api import content
from site_api.content import Ctx, Entity, Ref
from site_api.contract import (Block, Card, ComposeResponse, Cta, Facet, FacetOption, Intent, Listing, Media,
                               PageInfo, PageSubject)
from site_api.intent import IntentProvider

log = logging.getLogger("site_api.composer")

MAX_PAGE = 1000          # the furthest page of a listing a visitor can ask for
DEFAULT_CTA = {"cta": "primary", "cta_primary": "primary"}   # other buttons are "inline" unless the fill says


class NotFound(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------
# 1. Route
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Route:
    template: CmsPageTemplate
    site_page: SitePage | None = None
    entity: Entity | None = None


def clean_path(path: str) -> str:
    path = "/" + (path or "").split("?", 1)[0].split("#", 1)[0].strip().strip("/")
    return path


def resolve(ctx: Ctx, path: str) -> Route:
    db = ctx.db
    row = db.execute(select(CmsPageTemplate, SitePage).join(SitePage, SitePage.id == CmsPageTemplate.site_page_id)
                     .where(SitePage.path == path)).first()
    if row is not None:
        template, page = row
        if not template.is_active and not content.is_previewing():
            raise NotFound(path)
        return Route(template, site_page=page)
    prefix, _, slug = path.rpartition("/")
    if not prefix or not slug:
        raise NotFound(path)
    template = db.execute(select(CmsPageTemplate).where(CmsPageTemplate.route_prefix == prefix,
                                                        CmsPageTemplate.subject.is_not(None))).scalar()
    if template is None or (not template.is_active and not content.is_previewing()):
        raise NotFound(path)
    entity = content.load_entity(ctx, template.subject, slug)
    if entity is None:
        raise NotFound(path)
    return Route(template, entity=entity)


# ---------------------------------------------------------------------------------------------------------------
# 2-3. Placements
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Parts:
    """The composer's reference rows for the placements of one page."""
    placements: list[CmsPlacement]
    zones: dict[int, CmsZone]
    blocks: dict[int, CmsBlock]
    layouts: dict[int, CmsLayout]
    variants: dict[int, CmsBlockVariant]
    slots: dict[int, list[CmsBlockSlot]]                 # block id -> slots in order
    fills: dict[tuple[int, int], CmsSlotFill]            # (placement id, slot id) -> fill
    picks: dict[int, list[CmsSlotPick]] = field(default_factory=dict)


def choose_placements(baseline: list[CmsPlacement], replacements: list[CmsPlacement],
                      intent: Intent) -> list[CmsPlacement]:
    """Which placements the visitor sees. With no personalisation, the baseline. Step 6 of the composer work
    lets a matching replacement take its baseline placement's place here, and promotes the decision zone."""
    return baseline


def load_parts(db: Session, template: CmsPageTemplate, intent: Intent, now: datetime) -> Parts:
    in_window = [or_(CmsPlacement.starts_at.is_(None), CmsPlacement.starts_at <= now),
                 or_(CmsPlacement.ends_at.is_(None), CmsPlacement.ends_at > now)]
    rows = db.execute(select(CmsPlacement).join(CmsBlock, CmsBlock.id == CmsPlacement.block_id)
                      .where(CmsPlacement.template_id == template.id, CmsPlacement.is_active.is_(True),
                             CmsBlock.is_active.is_(True), *in_window)).scalars().all()
    baseline = [p for p in rows if p.replaces_placement_id is None]
    replacements = [p for p in rows if p.replaces_placement_id is not None]
    placements = choose_placements(baseline, replacements, intent)

    zones = {z.id: z for z in db.execute(select(CmsZone)).scalars()}
    placements.sort(key=lambda p: (zones[p.zone_id].sort_order if p.zone_id in zones else 99, p.sort_order, p.id))
    block_ids = {p.block_id for p in placements}
    blocks = {b.id: b for b in db.execute(select(CmsBlock).where(CmsBlock.id.in_(block_ids or [0]))).scalars()}
    layouts = {l.id: l for l in db.execute(select(CmsLayout)).scalars()}
    variant_ids = {p.variant_id for p in placements if p.variant_id is not None}
    variants = {v.id: v for v in db.execute(select(CmsBlockVariant).where(
        CmsBlockVariant.id.in_(variant_ids or [0]))).scalars()}
    slots: dict[int, list[CmsBlockSlot]] = {}
    for s in db.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id.in_(block_ids or [0]))
                        .order_by(CmsBlockSlot.sort_order, CmsBlockSlot.id)).scalars():
        slots.setdefault(s.block_id, []).append(s)
    placement_ids = [p.id for p in placements]
    fills = {(f.placement_id, f.slot_id): f for f in db.execute(select(CmsSlotFill).where(
        CmsSlotFill.placement_id.in_(placement_ids or [0]))).scalars()}
    picks: dict[int, list[CmsSlotPick]] = {}
    picked = [f.id for f in fills.values() if f.source == "picked"]
    for k in db.execute(select(CmsSlotPick).where(CmsSlotPick.fill_id.in_(picked or [0]))
                        .order_by(CmsSlotPick.position)).scalars():
        picks.setdefault(k.fill_id, []).append(k)
    return Parts(placements, zones, blocks, layouts, variants, slots, fills, picks)


# ---------------------------------------------------------------------------------------------------------------
# 4. Slots
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Pending:
    """A slot value that still holds references, before the page's content is loaded."""
    refs: list[Ref]
    one: bool                       # a content_ref slot: the first that loads


@dataclass
class Request:
    """What the visitor asked for beyond the path: search words, a listing's page and filters."""
    search: str | None = None
    page: int = 1
    filters: Mapping[str, str] = field(default_factory=dict)


def _media(ctx: Ctx, value: Any) -> Media | None:
    value = rules._config(value)
    if not isinstance(value, dict):
        return None
    try:
        cfg = rules.MediaConfig.model_validate(value)
    except Exception:
        return None
    if cfg.video_url:
        return Media(type="video", url=cfg.video_url)
    return ctx.picture(cfg.image_key)


def _cta(slot: CmsBlockSlot, value: Any) -> Cta | None:
    value = rules._config(value)
    if not isinstance(value, dict):
        return None
    try:
        cfg = rules.CtaConfig.model_validate(value)
    except Exception:
        return None
    return Cta(label=cfg.label, url=cfg.url, style=cfg.style or DEFAULT_CTA.get(slot.slug, "inline"))


def fallback(ctx: Ctx, slot: CmsBlockSlot) -> Any:
    value = rules._config(slot.fallback_value)
    if value is None:
        return None
    if slot.slot_type == "media":
        return _media(ctx, value)
    if slot.slot_type == "cta":
        return _cta(slot, value)
    if slot.slot_type == "text":
        return value.get("text") if isinstance(value, dict) else value if isinstance(value, str) else None
    return None


def _pick_ref(pick: CmsSlotPick) -> Ref | None:
    if pick.item_id is not None:
        return Ref("item", pick.item_id)
    if pick.contributor_id is not None:
        return Ref("guru", pick.contributor_id)
    if pick.review_id is not None:
        return Ref("review", pick.review_id)
    return None


class SlotFiller:
    def __init__(self, ctx: Ctx, parts: Parts, route: Route, request: Request):
        self.ctx, self.parts, self.route, self.request = ctx, parts, route, request
        self.page_subject = route.template.subject
        self.listings: dict[int, Listing] = {}    # placement id -> its listing
        self.listing_taken = False                # only the first listing on a page reads the visitor's filters

    def fill(self, placement: CmsPlacement, slot: CmsBlockSlot) -> Any:
        f = self.parts.fills.get((placement.id, slot.id))
        if f is None:
            return None
        picks = self.parts.picks.get(f.id, [])
        problems = rules.check_fill(slot, f.source, f.config, self.page_subject,
                                    [rules.pick_target(k) for k in picks])
        if problems:
            log.warning("placement %s slot %s skipped: %s", placement.id, slot.slug, "; ".join(problems))
            return None
        config = rules._config(f.config)
        one = slot.slot_type == "content_ref"
        if f.source == "text":
            if slot.slot_type == "text":
                return config["text"]
            return _media(self.ctx, config) if slot.slot_type == "media" else _cta(slot, config)
        if f.source == "entity":
            return self._entity(slot, config["field"], one)
        if f.source == "picked":
            return Pending([r for r in map(_pick_ref, picks) if r is not None], one)
        cfg = rules.QueryConfig.model_validate(config)   # query, and recommend until the engine exists
        return self._query(placement, slot, cfg, one)

    def _entity(self, slot: CmsBlockSlot, name: str, one: bool) -> Any:
        entity = self.route.entity
        value = entity.fields.get(name) if entity else None
        if isinstance(value, Ref):
            return Pending([value], one)
        if isinstance(value, list) and value and isinstance(value[0], Ref):
            return Pending(value, one)
        return value

    def _query(self, placement: CmsPlacement, slot: CmsBlockSlot, cfg: rules.QueryConfig, one: bool) -> Pending:
        is_listing = (bool(cfg.facets) or cfg.search) and not one and not self.listing_taken
        if not is_listing:
            found = content.run_query(self.ctx, cfg, self.route.entity)
            return Pending(found.refs, one)
        self.listing_taken = True
        chosen: dict[str, str] = {}
        for facet in cfg.facets:
            value = (self.request.filters.get(facet) or "").strip()
            if value:
                chosen[facet] = value[:60]
        facets = self._facets(cfg)
        for facet in facets:
            facet.selected = chosen.get(facet.name)
        asked = cfg.model_copy(update=chosen)
        page = max(1, min(self.request.page, MAX_PAGE))
        found = content.run_query(self.ctx, asked, self.route.entity, search=self.request.search, page=page,
                                  count=True)
        self.listings[placement.id] = Listing(slot=slot.slug, total=found.total or 0, page=page,
                                              page_size=cfg.limit, facets=facets,
                                              search=(self.request.search or "").strip() or None
                                              if cfg.search else None)
        return Pending(found.refs, one)

    def _facets(self, cfg: rules.QueryConfig) -> list[Facet]:
        if not cfg.facets:
            return []
        filters = content.resolve_filters(self.ctx, cfg, self.route.entity)
        if filters is None:
            return []
        _, base = content.subject_select(self.ctx, cfg.subject, filters, None)
        out = []
        for name in cfg.facets:
            options = content.facet_options(self.ctx, cfg.subject, name, base)
            out.append(Facet(name=name, label=content.FACET_LABELS.get(name, name.replace("_", " ").capitalize()),
                             options=[FacetOption(value=v, label=l) for v, l in options]))
        return out


# ---------------------------------------------------------------------------------------------------------------
# 5. Assemble
# ---------------------------------------------------------------------------------------------------------------

def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def _suits(slot: CmsBlockSlot, value: Any) -> bool:
    """A loaded object fits the slot's content type (a hand-picked guru can't stand in an event slot)."""
    if isinstance(value, Card):
        return value.subject in rules.subjects_for(slot.content_type) or (
            slot.content_type in ("programme", "event") and value.subject == "class")
    return True


def _finish(hydrator: content.Hydrator, slot: CmsBlockSlot, value: Any) -> Any:
    if not isinstance(value, Pending):
        return value
    loaded = [v for v in (hydrator.get(r) for r in value.refs) if v is not None and _suits(slot, v)]
    if slot.content_type == "event":
        loaded = [v for v in loaded if v.format in ("workshop", "webinar")]
    if value.one:
        return loaded[0] if loaded else None
    return loaded[: slot.max_length] if slot.max_length else loaded


def page_info(ctx: Ctx, route: Route, path: str) -> PageInfo:
    t = route.template
    if route.entity is not None:
        e = route.entity
        return PageInfo(template=t.code, path=path, canonical_path=e.path or path, title=e.title,
                        meta_title=e.meta_title or e.title, meta_description=e.meta_description,
                        share_image=e.share_image, subject=PageSubject(type=e.subject, id=e.id, title=e.title))
    page = route.site_page
    return PageInfo(template=t.code, path=path, canonical_path=page.path, title=page.name,
                    meta_title=page.meta_title or page.name, meta_description=page.meta_description,
                    share_image=ctx.picture(page.share_image_key))


def compose(db: Session, path: str, *, intent_provider: IntentProvider, now: datetime, media_base_url: str,
            visit_id: str | None = None, request: Request | None = None, preview: bool = False) -> ComposeResponse:
    """The page at ``path`` for this visit. Raises NotFound. preview: drafts count as live (a signed link from
    the admin, checked by the caller)."""
    with content.previewing(preview):
        return _compose(db, path, intent_provider=intent_provider, now=now, media_base_url=media_base_url,
                        visit_id=visit_id, request=request)


def _compose(db: Session, path: str, *, intent_provider: IntentProvider, now: datetime, media_base_url: str,
             visit_id: str | None, request: Request | None) -> ComposeResponse:
    request = request or Request()
    ctx = Ctx.open(db, now, media_base_url)
    path = clean_path(path)
    route = resolve(ctx, path)
    intent = intent_provider.intent_for(visit_id)
    parts = load_parts(db, route.template, intent, now)
    filler = SlotFiller(ctx, parts, route, request)

    raw: list[tuple[CmsPlacement, list[tuple[CmsBlockSlot, Any]]]] = []
    refs: list[Ref] = []
    for placement in parts.placements:
        block = parts.blocks.get(placement.block_id)
        if block is None:
            continue
        values = []
        for slot in parts.slots.get(block.id, []):
            value = filler.fill(placement, slot)
            if isinstance(value, Pending):
                refs.extend(value.refs)
            values.append((slot, value))
        raw.append((placement, values))

    hydrator = content.Hydrator(ctx)
    hydrator.load(refs)

    blocks: list[Block] = []
    for placement, values in raw:
        block = parts.blocks[placement.block_id]
        listing = filler.listings.get(placement.id)
        slots: dict[str, Any] = {}
        missing = None
        for slot, value in values:
            value = _finish(hydrator, slot, value)
            if _is_empty(value):
                value = fallback(ctx, slot)
            if _is_empty(value):
                kept_empty = listing is not None and listing.slot == slot.slug   # "no results" is a page too
                if kept_empty:
                    slots[slot.slug] = []
                elif slot.is_required:
                    missing = slot.slug
                    break
                continue
            slots[slot.slug] = value
        if missing:
            log.info("placement %s (%s) left out: %s is empty", placement.id, block.slug, missing)
            continue
        variant = parts.variants.get(placement.variant_id) if placement.variant_id else None
        if variant is not None and not variant.is_active:
            variant = None
        zone = parts.zones[placement.zone_id]
        layout = parts.layouts.get(block.layout_id)
        blocks.append(Block(placement_id=placement.id, block_slug=block.slug, zone=zone.code,
                            layout=layout.code if layout else "", variant=variant.slug if variant else None,
                            variant_config=(rules._config(variant.config) or {}) if variant else {},
                            heading=placement.heading, slots=slots, listing=listing))
    return ComposeResponse(page=page_info(ctx, route, path), intent=intent, blocks=blocks)
