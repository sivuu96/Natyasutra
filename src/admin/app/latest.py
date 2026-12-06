"""Latest: the hand-picked list of classes, workshops and webinars on the website (cnt_latest).

A class, workshop or webinar goes to the top by itself the first time it is published (now or
scheduled), so Latest shows the newest without anyone adding it. The team can still add, reorder
and take out entries; one taken out, or published before, is never added back by itself. Each entry can have a "show until" date (India
time), as the old site did for webinars; after it, the entry stays in the list but the site no
longer shows it. The site shows an entry only while the class itself is live (app/publishing.py),
so a class that is Not live or scheduled can be put in the list ahead of time.

It replaced the old site's What's new list (tb_whatsnew_home): the entries shown there when the
site moved were copied in, in the same order (db/catalogue_review.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import publishing
from app.content import ValidationError, log_change
from app.models import Account, Collection, ContentChange, Item, Latest


@dataclass
class Entry:
    latest: Latest
    item: Item
    collection: Collection
    on_site: bool          # the website shows it now
    why_not: str | None    # why not, in plain words


def _class(db: Session, item_id: int) -> tuple[Item, Collection]:
    item = db.get(Item, item_id)
    collection = db.get(Collection, item_id)
    if item is None or collection is None or collection.kind != "programme" or item.deleted_at is not None:
        raise ValidationError("Only a class, workshop or webinar can go in Latest.")
    return item, collection


def entries(db: Session, now: datetime | None = None) -> list[Entry]:
    now = now or publishing.india_now()
    result = []
    for latest, item, collection in db.execute(
            select(Latest, Item, Collection).join(Item, Item.id == Latest.item_id)
            .join(Collection, Collection.item_id == Item.id)
            .order_by(Latest.display_order, Latest.added_at)).all():
        state = publishing.of_item(item, now).state
        why = None
        if item.deleted_at is not None:
            why = "Deleted"
        elif state != "live":
            why = {"scheduled": "Not live yet: it is scheduled", "ended": "Finished showing"}.get(state, "The class is not live")
        elif latest.show_until is not None and latest.show_until <= now:
            why = "Its show-until date has passed"
        result.append(Entry(latest, item, collection, why is None, why))
    return result


def entry(db: Session, item_id: int) -> tuple[int, Latest] | None:
    """(position from 1, entry) when the item is in Latest."""
    for position, e in enumerate(entries(db), start=1):
        if e.item.id == item_id:
            return position, e.latest
    return None


def first_publish(db: Session, item: Item) -> bool:
    """Whether publishing this item now should put it in Latest by itself: a class, workshop or
    webinar never published, scheduled or unpublished before, and never in Latest."""
    collection = db.get(Collection, item.id)
    if collection is None or collection.kind != "programme" or item.status == "published":
        return False
    if db.get(Latest, item.id) is not None:
        return False
    history = db.execute(select(ContentChange.action, ContentChange.changed_fields)
                         .where(ContentChange.item_id == item.id)).all()
    return not any(action in ("publish", "schedule", "unpublish") or "Latest" in (fields or {}).get("fields", [])
                   for action, fields in history)


def addable(db: Session, q: str = "", limit: int = 30) -> list[Item]:
    stmt = (select(Item).join(Collection, Collection.item_id == Item.id)
            .where(Collection.kind == "programme", Item.deleted_at.is_(None), Item.status != "archived",
                   Item.id.not_in(select(Latest.item_id))))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    return list(db.execute(stmt.order_by(Item.status != "published", Item.title).limit(limit)).scalars())


def _renumber(db: Session) -> list[Latest]:
    rows = list(db.execute(select(Latest).order_by(Latest.display_order, Latest.added_at)).scalars())
    for position, row in enumerate(rows, start=1):
        row.display_order = position
    return rows


def add(db: Session, actor: Account, item_id: int, first: bool = True) -> None:
    """Put a class in Latest, at the top (the newest first) unless first is False."""
    item, _ = _class(db, item_id)
    if db.get(Latest, item_id) is not None:
        raise ValidationError("It is already in Latest.")
    rows = _renumber(db)
    if first:
        for row in rows:
            row.display_order += 1
    db.add(Latest(item_id=item_id, display_order=1 if first else len(rows) + 1, added_by=actor.id))
    db.flush()
    log_change(db, item, actor, {"Latest": (None, "added")})
    db.commit()


def remove(db: Session, actor: Account, item_id: int) -> None:
    row = db.get(Latest, item_id)
    if row is None:
        raise ValidationError("It is not in Latest.")
    db.delete(row)
    db.flush()
    _renumber(db)
    log_change(db, db.get(Item, item_id), actor, {"Latest": ("in it", None)})
    db.commit()


def move(db: Session, actor: Account, item_id: int, direction: str) -> None:
    if direction not in ("up", "down"):
        raise ValidationError("Unknown move.")
    rows = _renumber(db)
    index = next((i for i, row in enumerate(rows) if row.item_id == item_id), None)
    if index is None:
        raise ValidationError("It is not in Latest.")
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(rows):
        rows[index].display_order, rows[target].display_order = rows[target].display_order, rows[index].display_order
    db.commit()


def set_until(db: Session, actor: Account, item_id: int, raw: str | None, now: datetime | None = None) -> None:
    row = db.get(Latest, item_id)
    if row is None:
        raise ValidationError("It is not in Latest.")
    raw = (raw or "").strip()
    until = None
    if raw:
        for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                until = datetime.strptime(raw, pattern)
                break
            except ValueError:
                continue
        else:
            raise ValidationError("Please give the show-until date as a date and a time.")
        if until <= (now or publishing.india_now()):
            raise ValidationError("That time has passed. Choose a time in the future, or leave it empty.")
    if row.show_until != until:
        log_change(db, db.get(Item, item_id), actor, {"Latest until": (row.show_until, until)})
        row.show_until = until
    db.commit()


def count_on_site(db: Session) -> int:
    return sum(1 for e in entries(db) if e.on_site)


def size(db: Session) -> int:
    return db.execute(select(func.count()).select_from(Latest)).scalar_one()
