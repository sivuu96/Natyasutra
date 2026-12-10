"""Publishing: the only way anything goes live on the site.

Saving details never publishes. Everything on the site (classes, workshops, videos, playlists,
articles, pages, albums, galleries, collections, products, and teacher and artist pages) has a
Publish card: Publish now, Schedule for a date and time, or Unpublish.

What the site shows, for a catalogue item (cnt_item):
    status = 'published' AND (published_from IS NULL OR published_from <= now)
                         AND (published_to IS NULL OR published_to > now)
published_from is the date it went live, or will go live: a future date is a scheduled item, and
it goes live by itself then, because the site compares the date (no background job). Empty on a
live item means the old site kept no date ("Live, date not known"). Times are India time
(Asia/Kolkata), like workshop dates and the old site's dates.

Unpublish takes it off the site and makes it Not live again (status 'draft'). Remove (archive) is
separate: it also hides it from the admin lists. Both keep its history and sales.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.content import ValidationError, log_change
from app.models import Account, Contributor, Item

INDIA = timezone(timedelta(hours=5, minutes=30))

STATE_LABELS = {
    "draft": "Not live",
    "review": "Not live",
    "scheduled": "Scheduled",
    "live": "Live",
    "ended": "Finished showing",
    "archived": "Removed",
}


def india_now() -> datetime:
    """Now in India time, without a zone, the way publish dates are stored."""
    return datetime.now(INDIA).replace(tzinfo=None, second=0, microsecond=0)


def state(status: str, published_from: datetime | None = None, published_to: datetime | None = None,
          now: datetime | None = None) -> str:
    if status != "published":
        return status if status in ("archived", "review") else "draft"
    now = now or india_now()
    if published_from is not None and published_from > now:
        return "scheduled"
    if published_to is not None and published_to <= now:
        return "ended"
    return "live"


def live_where(now: datetime | None = None):
    """The rule above as a query condition on cnt_item: what the site shows now."""
    now = now or india_now()
    return and_(Item.status == "published", Item.deleted_at.is_(None),
                or_(Item.published_from.is_(None), Item.published_from <= now),
                or_(Item.published_to.is_(None), Item.published_to > now))


@dataclass
class Publishing:
    """What the Publish card shows."""
    state: str
    label: str
    since: datetime | None
    until: datetime | None

    @property
    def is_on(self) -> bool:
        return self.state in ("live", "scheduled", "ended")


def of_item(item: Item, now: datetime | None = None) -> Publishing:
    s = state(item.status, item.published_from, item.published_to, now)
    return Publishing(s, STATE_LABELS[s], item.published_from, item.published_to)


def of_person(person: Contributor, now: datetime | None = None) -> Publishing:
    s = state(person.profile_status, person.published_from, None, now)
    return Publishing(s, STATE_LABELS[s], person.published_from, None)


def _when(form, name: str, label: str) -> datetime | None:
    raw = (form.get(name) or "").strip()
    if not raw:
        return None
    for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(raw, pattern)
        except ValueError:
            continue
    raise ValidationError(f"Please give {label} as a date and a time.")


def read_form(form, now: datetime | None = None) -> tuple[str, datetime | None, datetime | None]:
    """(action, go_live, take_off) from the Publish card. action: now, schedule or unpublish."""
    action = form.get("action") or ""
    if action not in ("now", "schedule", "unpublish"):
        raise ValidationError("Choose Publish now, Schedule or Unpublish.")
    now = now or india_now()
    go_live = now if action == "now" else _when(form, "when", "the date and time it goes live")
    if action == "schedule":
        if go_live is None:
            raise ValidationError("Please choose the date and time it should go live.")
        if go_live <= now:
            raise ValidationError("That time has passed. Choose a time in the future, or use Publish now.")
    take_off = _when(form, "until", "the date it comes off the site")
    if take_off is not None and go_live is not None and take_off <= go_live:
        raise ValidationError("'Take it off the site on' must be after it goes live.")
    return action, go_live, take_off


def publish_item(db: Session, item: Item, actor: Account, form, missing=None, also: list[Item] | None = None,
                 now: datetime | None = None) -> str:
    """Apply the Publish card to a catalogue item. missing: a function giving what still blocks going
    live, asked after `also` (items to publish with it, such as a class's videos) are live.
    Returns a message for the editor."""
    action, go_live, take_off = read_form(form, now)
    if action != "unpublish":
        for other in also or []:
            if other.status != "published":
                log_change(db, other, actor, {"status": (other.status, "published"),
                                              "published_from": (other.published_from, go_live)}, action="publish")
                other.status, other.published_from = "published", go_live
        db.flush()
        missing = missing() if callable(missing) else missing
    if action == "unpublish":
        if item.status != "published":
            raise ValidationError("It is not live or scheduled.")
        log_change(db, item, actor, {"status": (item.status, "draft"),
                                     "published_from": (item.published_from, None)}, action="unpublish")
        item.status, item.published_from, item.published_to = "draft", None, None
        db.commit()
        return "Taken off the site. It is Not live now."
    if missing:
        raise ValidationError("It can't go live yet. Still missing: " + ", ".join(m.lower() for m in missing) + ".")
    changed = {"status": (item.status, "published"), "published_from": (item.published_from, go_live),
               "published_to": (item.published_to, take_off)}
    changed = {k: v for k, v in changed.items() if v[0] != v[1]}
    item.status, item.published_from, item.published_to = "published", go_live, take_off
    log_change(db, item, actor, changed, action="schedule" if action == "schedule" else "publish")
    db.commit()
    with_others = f" with {len(also)} video{'s' if len(also) != 1 else ''}" if also else ""
    if action == "schedule":
        return f"Scheduled{with_others}. It goes live on {go_live.strftime('%d %b %Y at %H:%M')} (India time)."
    return f"Published{with_others}. It is live on the site."


def publish_person(db: Session, person: Contributor, form, now: datetime | None = None) -> str:
    action, go_live, _ = read_form(form, now)
    if action == "unpublish":
        if person.profile_status != "published":
            raise ValidationError("Their page is not live or scheduled.")
        person.profile_status, person.published_from = "draft", None
        db.commit()
        return "Their page is taken off the site."
    if person.is_in_house:
        raise ValidationError("This is the platform's own production credit (in-house), so it has no page on the site.")
    person.profile_status, person.published_from = "published", go_live
    db.commit()
    if action == "schedule":
        return f"Scheduled. Their page goes live on {go_live.strftime('%d %b %Y at %H:%M')} (India time)."
    return "Published. Their page is live on the site."
