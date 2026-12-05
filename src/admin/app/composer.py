"""The page composer's building blocks (cms_ tables): zones, layouts, blocks, slots, variants and
call-to-action styles. The site composer reads these to build pages. Here the team can review them
and adjust the words and numbers. New blocks and slots need code on the site, so they are not
created here."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.content import ValidationError
from app.forms import Field, apply
from app.models import Account, CmsBlock, CmsBlockSlot, CmsBlockVariant, CmsCtaStyle, CmsLayout, CmsZone, DimLearningState
from app.web import audit

CONFIDENCE = {"min": 0, "max": 1}


def zone_fields() -> list[Field]:
    return [Field("name", "Name", required=True, max=80), Field("purpose", "Purpose", "textarea", max=255),
            Field("can_skip", "Can be left out of a page", "bool"),
            Field("can_promote", "Can move higher when confident", "bool"),
            Field("promote_confidence", "Moves up at this confidence (0 to 1)", "decimal", **CONFIDENCE)]


def block_fields(db: Session) -> list[Field]:
    layouts = {l.id: l.name for l in db.execute(select(CmsLayout).order_by(CmsLayout.name)).scalars()}
    zones = {z.code: z.name for z in db.execute(select(CmsZone).order_by(CmsZone.sort_order)).scalars()}
    states = {str(s.state_no): s.name for s in db.execute(select(DimLearningState).order_by(DimLearningState.state_no)).scalars()}
    return [
        Field("name", "Name", required=True, max=120), Field("purpose", "Purpose", "textarea", max=500),
        Field("layout_id", "Layout", "choice", required=True, choices=layouts),
        Field("suited_zones", "Zones it can appear in", "multi", choices=zones,
              help="None ticked means the block is not placed anywhere yet."),
        Field("suited_learning_states", "Learning states it suits", "multi", choices=states,
              help="None ticked means any learning state."),
        Field("confidence_min", "Lowest confidence (0 to 1)", "decimal", **CONFIDENCE),
        Field("confidence_max", "Highest confidence (0 to 1)", "decimal", **CONFIDENCE),
        Field("conversion_weight", "Conversion weight (0 informational, 1 drives purchase)", "decimal",
              required=True, **CONFIDENCE),
        Field("cta_config", "Call to action (text, target and style)", "json",
              help='For example {"text": "Try your first class", "target": "/classes", "style": "primary"}'),
        Field("is_active", "In use", "bool"),
    ]


def slot_fields() -> list[Field]:
    return [Field("label", "Label", max=120), Field("max_length", "Most characters, or items for a list", "int", min=1, max=10000),
            Field("is_required", "Must be filled", "bool")]


def style_fields() -> list[Field]:
    return [Field("label", "Name", required=True, max=80), Field("example_text", "Example", max=160),
            Field("confidence_min", "From confidence", "decimal", **CONFIDENCE),
            Field("confidence_max", "To confidence", "decimal", **CONFIDENCE)]


def overview(db: Session) -> dict:
    blocks = list(db.execute(select(CmsBlock).order_by(CmsBlock.name)).scalars())
    layouts = {l.id: l for l in db.execute(select(CmsLayout)).scalars()}
    return {"zones": list(db.execute(select(CmsZone).order_by(CmsZone.sort_order)).scalars()),
            "blocks": blocks, "layouts": layouts,
            "styles": list(db.execute(select(CmsCtaStyle).order_by(CmsCtaStyle.aggressiveness)).scalars())}


def _check_range(data: dict) -> None:
    low, high = data.get("confidence_min"), data.get("confidence_max")
    if low is not None and high is not None and Decimal(low) > Decimal(high):
        raise ValidationError("The lowest confidence must not be above the highest.")


def save(db: Session, actor: Account, row, data: dict, what: str) -> None:
    if what in ("block", "style"):
        _check_range(data)
    if what == "zone" and data.get("can_promote") and data.get("promote_confidence") is None:
        raise ValidationError("A zone that can move up needs the confidence at which it moves.")
    if what == "block":
        data["suited_learning_states"] = [int(s) for s in data.get("suited_learning_states") or []] or None
        data["suited_zones"] = data.get("suited_zones") or None
    changed = apply(row, data)
    if hasattr(row, "updated_at"):
        row.updated_at = datetime.utcnow()
    if changed:
        audit(db, actor, f"composer.{what}", f"cms_{what}", row.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()


def block_parts(db: Session, block_id: int) -> dict:
    return {"slots": list(db.execute(select(CmsBlockSlot).where(CmsBlockSlot.block_id == block_id)
                                     .order_by(CmsBlockSlot.sort_order, CmsBlockSlot.id)).scalars()),
            "variants": list(db.execute(select(CmsBlockVariant).where(CmsBlockVariant.block_id == block_id)
                                        .order_by(CmsBlockVariant.priority.desc())).scalars())}


def toggle_variant(db: Session, actor: Account, variant_id: int, block_id: int) -> None:
    variant = db.get(CmsBlockVariant, variant_id)
    if variant is None or variant.block_id != block_id:
        raise ValidationError("That variant is not on this block.")
    variant.is_active = not variant.is_active
    audit(db, actor, "composer.variant", "cms_block_variant", variant.id, after={"active": variant.is_active})
    db.commit()
