"""The deterministic page composer (PDF section 9.1, with ADR-009: compositions are data).

``compose`` builds one page:

1. **Route.** The path is a fixed page (cnt_site_page.path) or a subject page (a template's route prefix and one
   more segment, the subject's slug). An exact fixed page wins, so /music is the Music page and /music/x an album.
   A subject that is missing or not live is not found.
2. **Intent.** The IntentProvider says how much is known about the visitor (site_api.intent). With depth ``none``
   (``NoIntent``, until the intent engine exists, or signals that contradict each other) the page is the baseline.
3. **Placements.** The template's active baseline placements whose block is in use and whose time window holds
   now, in zone order and then their own order. With intent, personalisation (``Personaliser``) may then:
   - leave out a block whose own conditions (learning states, confidence) don't suit the visitor, in a zone that
     can be skipped;
   - let a matching personalised placement take a baseline placement's place, in its position: hints change at
     most one block, in guidance or continuation; partial one or two; full most, keeping at least 35% of the page
     as it was (PDF 4.3);
   - move the decision zone up, after the first zone, at its promote_confidence (0.65) with full depth;
   - choose a personalised variant of a block by learning state and confidence (PDF 9.1 step 6).
4. **Slots.** Each slot of each block takes its fill: the editor's words (``text``), a field of the page's subject
   (``entity``), a rule (``query``; ``recommend`` runs its query until the engine exists) or a hand-picked list
   (``picked``). Everything to show is loaded at once for the whole page (content.Hydrator).
5. **Fallbacks.** An empty slot takes the slot's fallback value. A block whose required slot is still empty is
   left out, and the rest of the page stands (the Fallback Principle).
6. **Buttons.** Without intent a button has its fill's own style, or else "primary" for a main button (``cta``,
   ``cta_primary``) and "inline" for others. With intent the main buttons take the style of the visitor's
   confidence from cms_cta_style instead (PDF 7.5): sticky and floating only for the first main button of the
   decision zone, at most "primary" elsewhere. Other buttons keep their own style.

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
from app.models import (CmsBlock, CmsBlockSlot, CmsBlockVariant, CmsCtaStyle, CmsLayout, CmsPageTemplate,
                        CmsPlacement, CmsSlotFill, CmsSlotPick, CmsZone, DimExperience, SitePage)
from site_api import content
from site_api.content import Ctx, Entity, Ref
from site_api.contract import (Block, Card, ComposeResponse, Cta, Facet, FacetOption, Intent, Listing, Media,
                               PageInfo, PageSubject)
from site_api.intent import NEUTRAL, IntentProvider, Visit

log = logging.getLogger("site_api.composer")

MAX_PAGE = 1000          # the furthest page of a listing a visitor can ask for
DEFAULT_CTA = {"cta": "primary", "cta_primary": "primary"}   # other buttons are "inline" unless the fill says
MAIN_BUTTONS = frozenset(DEFAULT_CTA)
KEEP_SHARE = 0.35        # full personalisation keeps at least this share of the page's blocks as they were
HINT_ZONES = frozenset({"guidance", "continuation"})   # where hints may change a block
REPLACEMENTS_AT = {"hints": 1, "partial": 2}           # the most blocks changed at each depth; full: see KEEP_SHARE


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
class Spot:
    """Where a chosen placement stands. A personalised placement stands where its baseline placement was."""
    zone_id: int
    sort_order: int
    replaces: int | None = None      # the baseline placement it took the place of
    promoted: bool = False           # its zone was moved up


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
    spots: dict[int, Spot] = field(default_factory=dict)  # placement id -> where it stands
    chosen_variants: dict[int, CmsBlockVariant | None] = field(default_factory=dict)   # placement id -> variant


def _num(value) -> float | None:
    return None if value is None else float(value)


def _in_range(confidence: float, low, high) -> bool:
    low, high = _num(low), _num(high)
    return (low is None or confidence >= low) and (high is None or confidence <= high)


def _suits_state(states, visit: Visit) -> bool:
    states = rules._config(states)
    return not states or visit.learning_state in states


class Personaliser:
    """PDF 9.1 steps 5, 6 and 8 for one visit: which placements, where, which variant, which button style."""

    def __init__(self, visit: Visit, zones: dict[int, CmsZone], experiences: dict[int, str],
                 styles: list[CmsCtaStyle]):
        self.visit, self.zones, self.experiences = visit, zones, experiences
        self.styles = sorted(styles, key=lambda st: st.aggressiveness)
        self.strong_given = False      # sticky or floating: once a page

    # -- placements (step 5) ------------------------------------------------------------------------------------

    def block_suits(self, block: CmsBlock) -> bool:
        return (_suits_state(block.suited_learning_states, self.visit)
                and _in_range(self.visit.confidence, block.confidence_min, block.confidence_max))

    def matches(self, p: CmsPlacement) -> bool:
        if p.experience_id is not None and self.experiences.get(p.experience_id) != self.visit.top("experience"):
            return False
        return _suits_state(p.learning_states, self.visit) and _in_range(self.visit.confidence, p.confidence_min,
                                                                         p.confidence_max)

    def choose(self, baseline: list[CmsPlacement], replacements: list[CmsPlacement],
               blocks: dict[int, CmsBlock]) -> list[tuple[CmsPlacement, Spot]]:
        chosen = [(p, Spot(p.zone_id, p.sort_order)) for p in baseline]
        if not self.visit.personalised:
            return chosen
        zone_code = lambda zone_id: self.zones[zone_id].code if zone_id in self.zones else ""  # noqa: E731
        chosen = [(p, spot) for p, spot in chosen
                  if not (self.zones.get(p.zone_id) is not None and self.zones[p.zone_id].can_skip
                          and p.block_id in blocks and not self.block_suits(blocks[p.block_id]))]
        best: dict[int, CmsPlacement] = {}
        for r in replacements:
            if self.matches(r) and (r.replaces_placement_id not in best
                                    or (r.priority, -r.id) > (best[r.replaces_placement_id].priority,
                                                              -best[r.replaces_placement_id].id)):
                best[r.replaces_placement_id] = r
        depth = self.visit.depth
        order = {p.id: i for i, (p, _) in enumerate(chosen)}
        wanted = sorted((b for b, _ in chosen if b.id in best),
                        key=lambda b: (-best[b.id].priority, self.zones[b.zone_id].sort_order
                                       if b.zone_id in self.zones else 99, b.sort_order, order[b.id]))
        if depth == "hints":
            wanted = [b for b in wanted if zone_code(b.zone_id) in HINT_ZONES]
        limit = REPLACEMENTS_AT.get(depth, int(len(baseline) * (1 - KEEP_SHARE)))
        swap = {b.id: best[b.id] for b in wanted[:limit]}
        return [(swap[p.id], Spot(spot.zone_id, spot.sort_order, replaces=p.id)) if p.id in swap else (p, spot)
                for p, spot in chosen]

    def promote(self, chosen: list[tuple[CmsPlacement, Spot]]) -> None:
        """PDF 7.4: the decision zone moves up when confidence is high (full depth, at its promote_confidence)."""
        if self.visit.depth != "full":
            return
        for _, spot in chosen:
            zone = self.zones.get(spot.zone_id)
            if zone is not None and zone.can_promote and zone.promote_confidence is not None \
                    and self.visit.confidence >= float(zone.promote_confidence):
                spot.promoted = True

    def sort_key(self, p: CmsPlacement, spot: Spot):
        zone = self.zones.get(spot.zone_id)
        order = zone.sort_order if zone else 99
        if spot.promoted:
            first = min((z.sort_order for z in self.zones.values()), default=1)
            order = first + 0.5      # straight after the first zone (orientation): "the Zone 2 position"
        return (order, spot.sort_order, p.id)

    # -- variants (step 6) --------------------------------------------------------------------------------------

    def variant(self, placement: CmsPlacement, own: CmsBlockVariant | None,
                others: list[CmsBlockVariant]) -> CmsBlockVariant | None:
        """The placement's own variant, unless the visitor matches a personalised variant of the block (one with
        learning states or a confidence range): then the highest priority of those."""
        if own is not None and not own.is_active:
            own = None
        if not self.visit.personalised:
            return own
        fitting = [v for v in others if v.is_active and v.block_id == placement.block_id
                   and (rules._config(v.suited_learning_states) or v.confidence_min is not None
                        or v.confidence_max is not None)
                   and _suits_state(v.suited_learning_states, self.visit)
                   and _in_range(self.visit.confidence, v.confidence_min, v.confidence_max)]
        return max(fitting, key=lambda v: (v.priority, -v.id)) if fitting else own

    # -- buttons (step 8) ---------------------------------------------------------------------------------------

    def button_style(self, slot: CmsBlockSlot, zone: str) -> str | None:
        """The style of a main button for this visit, or None to keep the button's own."""
        if not self.visit.personalised or slot.slug not in MAIN_BUTTONS or not self.styles:
            return None
        c = self.visit.confidence
        fitting = [st for st in self.styles if _in_range(c, st.confidence_min, st.confidence_max)]
        if not fitting:
            return None
        style = fitting[-1]                                  # the boldest the confidence allows
        if style.aggressiveness > 3:                         # sticky, floating: one, in the decision zone
            if zone == "decision" and not self.strong_given:
                self.strong_given = True
                return style.code
            style = max((st for st in fitting if st.aggressiveness <= 3), key=lambda st: st.aggressiveness,
                        default=None) or next(st for st in self.styles if st.aggressiveness == 3)
        return style.code


def load_parts(db: Session, template: CmsPageTemplate, visit: Visit, now: datetime) -> tuple[Parts, Personaliser]:
    in_window = [or_(CmsPlacement.starts_at.is_(None), CmsPlacement.starts_at <= now),
                 or_(CmsPlacement.ends_at.is_(None), CmsPlacement.ends_at > now)]
    rows = db.execute(select(CmsPlacement).join(CmsBlock, CmsBlock.id == CmsPlacement.block_id)
                      .where(CmsPlacement.template_id == template.id, CmsPlacement.is_active.is_(True),
                             CmsBlock.is_active.is_(True), *in_window)).scalars().all()
    baseline = [p for p in rows if p.replaces_placement_id is None]
    live = {p.id for p in baseline}
    # A replacement stands in for a baseline placement that is shown; one whose baseline is off or ended is not.
    replacements = [p for p in rows if p.replaces_placement_id in live]

    zones = {z.id: z for z in db.execute(select(CmsZone)).scalars()}
    personaliser = Personaliser(visit, zones, {}, [])
    if visit.personalised:
        personaliser.experiences = {e.id: e.code for e in db.execute(select(DimExperience)).scalars()}
        personaliser.styles = sorted(db.execute(select(CmsCtaStyle)).scalars(), key=lambda st: st.aggressiveness)
    all_blocks = {b.id: b for b in db.execute(select(CmsBlock).where(
        CmsBlock.id.in_({p.block_id for p in rows} or {0}))).scalars()}
    chosen = personaliser.choose(baseline, replacements, all_blocks)
    personaliser.promote(chosen)
    chosen.sort(key=lambda pair: personaliser.sort_key(*pair))
    placements = [p for p, _ in chosen]
    spots = {p.id: spot for p, spot in chosen}

    block_ids = {p.block_id for p in placements}
    blocks = {i: b for i, b in all_blocks.items() if i in block_ids}
    layouts = {l.id: l for l in db.execute(select(CmsLayout)).scalars()}
    variant_rows = list(db.execute(select(CmsBlockVariant).where(or_(
        CmsBlockVariant.id.in_({p.variant_id for p in placements if p.variant_id is not None} or {0}),
        CmsBlockVariant.block_id.in_(block_ids or {0}) if visit.personalised else False))).scalars())
    variants = {v.id: v for v in variant_rows}
    chosen_variants = {p.id: personaliser.variant(p, variants.get(p.variant_id) if p.variant_id else None,
                                                  variant_rows) for p in placements}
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
    return Parts(placements, zones, blocks, layouts, variants, slots, fills, picks, spots,
                 chosen_variants), personaliser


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
    """A button: the fill's own style, or the slot's default. (_compose then applies the visit's style.)"""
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
    def __init__(self, ctx: Ctx, parts: Parts, route: Route, request: Request,
                 personaliser: Personaliser | None = None):
        self.ctx, self.parts, self.route, self.request = ctx, parts, route, request
        self.personaliser = personaliser or Personaliser(NEUTRAL, parts.zones, {}, [])
        self.styles: dict[tuple[int, int], str | None] = {}
        self.page_subject = route.template.subject
        self.listings: dict[int, Listing] = {}    # placement id -> its listing
        self.listing_taken = False                # only the first listing on a page reads the visitor's filters

    def style(self, placement: CmsPlacement, slot: CmsBlockSlot) -> str | None:
        """The visit's style for a button, or None; decided once per slot, in page order."""
        key = (placement.id, slot.id)
        if key not in self.styles:
            spot = self.parts.spots.get(placement.id)
            zone = self.parts.zones.get(spot.zone_id if spot else placement.zone_id)
            self.styles[key] = self.personaliser.button_style(slot, zone.code if zone else "")
        return self.styles[key]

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
    visit = intent_provider.visit_for(visit_id)
    parts, personaliser = load_parts(db, route.template, visit, now)
    filler = SlotFiller(ctx, parts, route, request, personaliser)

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
            if isinstance(value, Cta) and (style := filler.style(placement, slot)) is not None:
                value = value.model_copy(update={"style": style})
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
        variant = parts.chosen_variants.get(placement.id)
        zone = parts.zones[parts.spots[placement.id].zone_id]
        layout = parts.layouts.get(block.layout_id)
        blocks.append(Block(placement_id=placement.id, block_slug=block.slug, zone=zone.code,
                            layout=layout.code if layout else "", variant=variant.slug if variant else None,
                            variant_config=(rules._config(variant.config) or {}) if variant else {},
                            heading=placement.heading, slots=slots, listing=listing))
    return ComposeResponse(page=page_info(ctx, route, path), intent=visit.intent, blocks=blocks)
