"""Mudras (058): the 52 hand gestures of the Abhinaya Darpana, seeded as drafts. Each is a cnt_item of kind 'mudra'
(name, slug, description, publish state) with its own facts in cnt_mudra (group, meaning, order).

The team checks each mudra's meaning and description and publishes them here, one at a time or every mudra that is
ready at once. A mudra needs a meaning to go live: its page and card show it.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import publishing
from app.content import ValidationError, log_change
from app.models import Account, DimMudraGroup, Item, Mudra


def groups(db: Session, now: datetime | None = None) -> list[tuple[DimMudraGroup, list[dict]]]:
    now = now or publishing.india_now()
    rows = db.execute(select(Item, Mudra).join(Mudra, Mudra.item_id == Item.id)
                      .where(Item.kind == "mudra", Item.deleted_at.is_(None))
                      .order_by(Mudra.display_order, Item.id)).all()
    out = []
    for g in db.execute(select(DimMudraGroup).order_by(DimMudraGroup.sort_order, DimMudraGroup.id)).scalars():
        mine = [{"item": i, "mudra": m, "pub": publishing.of_item(i, now), "missing": missing(i, m)}
                for i, m in rows if m.group_id == g.id]
        out.append((g, mine))
    return out


def counts(db: Session) -> dict[str, int]:
    rows = db.execute(select(Item.status, Mudra.meaning).join(Mudra, Mudra.item_id == Item.id)
                      .where(Item.kind == "mudra", Item.deleted_at.is_(None))).all()
    return {"all": len(rows), "live": sum(1 for s, _ in rows if s == "published"),
            "ready": sum(1 for s, m in rows if s != "published" and m),
            "no_meaning": sum(1 for _, m in rows if not m)}


def get(db: Session, item_id: int) -> tuple[Item, Mudra]:
    item = db.get(Item, item_id)
    mudra = db.get(Mudra, item_id)
    if item is None or mudra is None or item.kind != "mudra" or item.deleted_at is not None:
        raise LookupError("mudra")
    return item, mudra


def missing(item: Item, mudra: Mudra) -> list[str]:
    return [] if (mudra.meaning or "").strip() else ["A meaning"]


def save(db: Session, actor: Account, item: Item, mudra: Mudra, form) -> str:
    meaning = (form.get("meaning") or "").strip()
    description = (form.get("short_description") or "").strip()
    if len(meaning) > 120:
        raise ValidationError("The meaning is too long. Keep it under 120 characters.")
    if len(description) > 500:
        raise ValidationError("The description is too long. Keep it under 500 characters.")
    if not meaning and item.status == "published":
        raise ValidationError("A live mudra needs its meaning. Take it off the site first to leave it empty.")
    changed = {}
    if (mudra.meaning or "") != meaning:
        changed["meaning"] = (mudra.meaning, meaning or None)
        mudra.meaning = meaning or None
    if (item.short_description or "") != description:
        changed["short_description"] = (item.short_description, description or None)
        item.short_description = description or None
    if not changed:
        return "Nothing changed."
    item.updated_at, item.updated_by = datetime.utcnow(), actor.id
    log_change(db, item, actor, changed)
    db.commit()
    return f"{item.title} saved."


def publish(db: Session, actor: Account, item: Item, mudra: Mudra, form) -> str:
    return publishing.publish_item(db, item, actor, form, missing=lambda: missing(item, mudra))


def publish_ready(db: Session, actor: Account) -> str:
    """Publish now every mudra that is not live and has a meaning."""
    now = publishing.india_now()
    done = 0
    for item, mudra in db.execute(select(Item, Mudra).join(Mudra, Mudra.item_id == Item.id).where(
            Item.kind == "mudra", Item.deleted_at.is_(None), Item.status != "published")).all():
        if missing(item, mudra):
            continue
        log_change(db, item, actor, {"status": (item.status, "published"), "published_from": (item.published_from, now)},
                   action="publish")
        item.status, item.published_from, item.published_to = "published", now, None
        done += 1
    if not done:
        raise ValidationError("No mudra is ready: every one is live already, or still needs its meaning.")
    db.commit()
    return f"Published {done} mudra{'s' if done != 1 else ''}. They are live on the site."
