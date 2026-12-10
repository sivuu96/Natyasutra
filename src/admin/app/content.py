"""Shared helpers for classes and articles: plain-English labels, validation, the change log.

Classes live in app/classes.py and articles in app/articles.py. Both write through log_change(),
so every change shows up in the same history.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, ContentChange, Item

STATUS_LABELS = {
    "draft": "Not live",
    "review": "Being checked",
    "published": "Live or scheduled",
    "archived": "Removed",
}
KIND_LABELS = {
    "collection": "Class",
    "media": "Video",
    "article": "Article",
    "page": "Page",
    "product": "Product",
}
VISIBILITY_LABELS = {
    "public": "Everyone",
    "members": "Signed-in customers only",
    "hidden": "Only people with the link",
}


class ValidationError(ValueError):
    """Carries a message an editor can read as it is."""


def move_in(rows: list, index: int | None, direction: str | None, missing: str = "That is not in here.") -> int | None:
    """Move rows[index] in place within `rows`, for every list that can be put in order. direction is
    'up', 'down', or the place (1, 2, 3…) it was dragged to. Returns where it went, or None if it
    stayed. The caller then writes the new order."""
    direction = (direction or "").strip()
    if direction not in ("up", "down") and not direction.isdigit():
        raise ValidationError("Unknown move.")
    if index is None:
        raise ValidationError(missing)
    if direction == "up":
        target = index - 1
    elif direction == "down":
        target = index + 1
    else:
        target = min(max(int(direction) - 1, 0), len(rows) - 1)
    if target == index or not 0 <= target < len(rows):
        return None
    rows.insert(target, rows.pop(index))
    return target


def require_text(value: str | None, label: str, limit: int, required: bool = True) -> str:
    text = (value or "").strip()
    if required and not text:
        raise ValidationError(f"Please fill in {label.lower()}.")
    if len(text) > limit:
        raise ValidationError(f"{label} is too long. Keep it under {limit} characters.")
    return text


def require_choice(value: str | None, choices: dict[str, str], label: str) -> str:
    if value not in choices:
        raise ValidationError(f"Please choose {label.lower()} from the list.")
    return value


def log_change(db: Session, item: Item, actor: Account, changed: dict[str, tuple], action: str | None = None) -> None:
    """Record one change. changed maps a field name to (before, after)."""
    if not changed:
        return
    if action is None:
        status_change = changed.get("status")
        if status_change and status_change[1] == "published":
            action = "publish"
        elif status_change and status_change[1] == "archived":
            action = "archive"
        else:
            action = "update"
    now = datetime.utcnow()
    item.updated_at = now
    item.updated_by = actor.id
    db.add(ContentChange(
        item_id=item.id,
        actor_account_id=actor.id,
        action=action,
        changed_fields={"fields": list(changed)},
        before_json={k: _jsonable(v[0]) for k, v in changed.items()},
        after_json={k: _jsonable(v[1]) for k, v in changed.items()},
        created_at=now,
    ))


def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (int, float, str, bool)) or value is None:
        return value
    return str(value)


def counts_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(Item.status, func.count()).where(Item.deleted_at.is_(None))
                      .group_by(Item.status)).all()
    result = {status: 0 for status in STATUS_LABELS}
    result.update({status: total for status, total in rows})
    return result


def recent_changes(db: Session, limit: int = 8, item_id: int | None = None):
    stmt = (select(ContentChange, Item, Account)
            .join(Item, Item.id == ContentChange.item_id)
            .join(Account, Account.id == ContentChange.actor_account_id))
    if item_id is not None:
        stmt = stmt.where(ContentChange.item_id == item_id)
    rows = db.execute(stmt.order_by(ContentChange.created_at.desc(), ContentChange.id.desc()).limit(limit)).all()
    return [(c, i, a) for c, i, a in rows]


def label_for_status(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def label_for_kind(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)
