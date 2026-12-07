"""Latest: the classes, workshops, webinars and music albums ticked "Show in Latest" (cnt_latest).

"Show in Latest" is a tick box on each one (2026-12-07; it replaced a hand-ordered Latest page). A new
class, workshop or album starts ticked. The site lists the ticked ones newest first: by when each was
ticked, and one ticked before it is published moves to the top the first time it is published, so
Latest shows the newest without anyone arranging it. Untick to keep one out.

Each can have a "show until" date (India time), as the old site did for webinars; after it, the box
stays ticked but the site no longer shows it. The site shows one only while it is live
(app/publishing.py), so it can be ticked ahead of time.

The old site's What's new list (tb_whatsnew_home) was copied in, in its order (db/catalogue_review.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import publishing
from app.content import ValidationError, log_change
from app.models import Account, Collection, ContentChange, Item, Latest

KINDS = ("programme", "album")  # classes, workshops and webinars; music albums


@dataclass
class Entry:
    latest: Latest
    item: Item
    collection: Collection
    on_site: bool          # the website shows it now
    why_not: str | None    # why not, in plain words


def can_be_in(db: Session, item: Item) -> bool:
    collection = db.get(Collection, item.id)
    return collection is not None and collection.kind in KINDS and item.deleted_at is None


def _why_not(item: Item, row: Latest, now: datetime) -> str | None:
    state = publishing.of_item(item, now).state
    if item.deleted_at is not None:
        return "Deleted"
    if state != "live":
        return {"scheduled": "Not live yet: it is scheduled", "ended": "Finished showing"}.get(state, "It is not live")
    if row.show_until is not None and row.show_until <= now:
        return "Its show-until date has passed"
    return None


def entries(db: Session, now: datetime | None = None) -> list[Entry]:
    """Everything ticked, newest first (the site's order)."""
    now = now or publishing.india_now()
    result = []
    for row, item, collection in db.execute(
            select(Latest, Item, Collection).join(Item, Item.id == Latest.item_id)
            .join(Collection, Collection.item_id == Item.id)
            .order_by(Latest.added_at.desc(), Latest.item_id.desc())).all():
        why = _why_not(item, row, now)
        result.append(Entry(row, item, collection, why is None, why))
    return result


def state(db: Session, item: Item) -> dict:
    """What the "Show in Latest" box on an item's page needs."""
    row = db.get(Latest, item.id)
    if row is None:
        return {"ticked": False, "until": None, "position": None, "why_not": None}
    shown = [e.item.id for e in entries(db) if e.on_site]
    return {"ticked": True, "until": row.show_until,
            "position": shown.index(item.id) + 1 if item.id in shown else None,
            "why_not": _why_not(item, row, publishing.india_now())}


def ids(db: Session) -> set[int]:
    return set(db.execute(select(Latest.item_id)).scalars())


def never_published(db: Session, item: Item) -> bool:
    """Never published, scheduled or unpublished before."""
    if item.status == "published":
        return False
    return not db.execute(select(ContentChange.id).where(
        ContentChange.item_id == item.id,
        ContentChange.action.in_(("publish", "schedule", "unpublish"))).limit(1)).first()


def to_top(db: Session, item: Item) -> bool:
    """On its first publish: a ticked item moves to the top of Latest. True if it did."""
    row = db.get(Latest, item.id)
    if row is None:
        return False
    newest = db.execute(select(func.max(Latest.added_at))).scalar()
    now = datetime.utcnow()
    row.added_at = max(now, newest + timedelta(microseconds=1)) if newest else now  # strictly the newest
    db.commit()
    return True


def _until(raw: str | None, now: datetime) -> datetime | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            until = datetime.strptime(raw, pattern)
            break
        except ValueError:
            continue
    else:
        raise ValidationError("Please give the show-until date as a date and a time.")
    if until <= now:
        raise ValidationError("That time has passed. Choose a time in the future, or leave it empty.")
    return until


def set_shown(db: Session, actor: Account, item: Item, show: bool, until_raw: str | None = None,
              now: datetime | None = None) -> bool:
    """Tick or untick "Show in Latest", with its optional show-until date. True if anything changed."""
    if not can_be_in(db, item):
        raise ValidationError("Only a class, workshop, webinar or music album can be in Latest.")
    row = db.get(Latest, item.id)
    if not show:
        until = None
    elif row is not None and until_raw and row.show_until == _parse_same(until_raw):
        until = row.show_until  # unchanged, even if it has passed since
    else:
        until = _until(until_raw, now or publishing.india_now())
    changed: dict = {}
    if show and row is None:
        row = Latest(item_id=item.id, added_by=actor.id, added_at=datetime.utcnow(), show_until=until)
        db.add(row)
        changed["Latest"] = (None, "shown")
    elif not show and row is not None:
        db.delete(row)
        changed["Latest"] = ("shown", None)
    elif show and row.show_until != until:
        changed["Latest until"] = (row.show_until, until)
        row.show_until = until
    if changed:
        db.flush()
        log_change(db, item, actor, changed)
    db.commit()
    return bool(changed)


def _parse_same(raw: str) -> datetime | None:
    for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw.strip(), pattern)
        except ValueError:
            continue
    return None


def count_on_site(db: Session) -> int:
    return sum(1 for e in entries(db) if e.on_site)
