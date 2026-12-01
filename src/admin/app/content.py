"""Content editing: listing, changing an item, and writing the history.

Every change writes one row to log_content_changes with the fields that changed,
and the values before and after. Publishing and archiving are logged as their own
actions, so the history reads plainly.
"""

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Account, ContentChange, Item

# Plain-English labels, the only words an editor sees.
KIND_LABELS = {
    "collection": "Class or course",
    "media": "Video or track",
    "article": "News or article",
    "product": "Product",
}
STATUS_LABELS = {
    "draft": "Not ready (only admins can see it)",
    "review": "Waiting for review",
    "published": "Live on the site",
    "archived": "Removed (kept for records)",
}
VISIBILITY_LABELS = {
    "public": "Everyone",
    "members": "Signed-in customers only",
    "hidden": "Nobody, except by direct link",
}
EDITABLE_FIELDS = ("title", "short_description", "status", "visibility")


class ValidationError(ValueError):
    """Raised with a message an editor can read."""


def validate(data: dict[str, str]) -> dict[str, str]:
    title = (data.get("title") or "").strip()
    short = (data.get("short_description") or "").strip()
    status = data.get("status") or ""
    visibility = data.get("visibility") or ""
    if not title:
        raise ValidationError("Please give the item a title.")
    if len(title) > 255:
        raise ValidationError("The title is too long. Keep it under 255 characters.")
    if len(short) > 500:
        raise ValidationError("The short description is too long. Keep it under 500 characters.")
    if status not in STATUS_LABELS:
        raise ValidationError("Please choose a status from the list.")
    if visibility not in VISIBILITY_LABELS:
        raise ValidationError("Please choose who can see it from the list.")
    return {"title": title, "short_description": short, "status": status, "visibility": visibility}


def list_items(db: Session, query: str = "", status: str = "", limit: int = 100) -> list[Item]:
    stmt = select(Item).where(Item.deleted_at.is_(None))
    if query:
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(or_(Item.title.like(pattern), Item.slug.like(pattern)))
    if status in STATUS_LABELS:
        stmt = stmt.where(Item.status == status)
    return list(db.execute(stmt.order_by(Item.updated_at.desc(), Item.id.desc()).limit(limit)).scalars())


def counts_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(Item.status, func.count()).where(Item.deleted_at.is_(None))
                      .group_by(Item.status)).all()
    result = {status: 0 for status in STATUS_LABELS}
    result.update({status: total for status, total in rows})
    return result


def recent_changes(db: Session, limit: int = 8) -> list[tuple[ContentChange, Item, Account]]:
    rows = db.execute(
        select(ContentChange, Item, Account)
        .join(Item, Item.id == ContentChange.item_id)
        .join(Account, Account.id == ContentChange.actor_account_id)
        .order_by(ContentChange.created_at.desc(), ContentChange.id.desc()).limit(limit)
    ).all()
    return [(c, i, a) for c, i, a in rows]


def update_item(db: Session, item: Item, actor: Account, data: dict[str, str]) -> list[str]:
    """Apply a validated change and log it. Returns the names of the fields that changed."""
    new = validate(data)
    before = {field: getattr(item, field) for field in EDITABLE_FIELDS}
    changed = [field for field in EDITABLE_FIELDS if (before[field] or "") != (new[field] or "")]
    if not changed:
        return []

    for field in changed:
        setattr(item, field, new[field])
    now = datetime.utcnow()
    item.updated_at = now
    item.updated_by = actor.id

    if "status" in changed:
        action = {"published": "publish", "archived": "archive"}.get(new["status"], "update")
    else:
        action = "update"
    db.add(ContentChange(
        item_id=item.id,
        actor_account_id=actor.id,
        action=action,
        changed_fields={"fields": changed},
        before_json={f: before[f] for f in changed},
        after_json={f: new[f] for f in changed},
        created_at=now,
    ))
    db.commit()
    return changed


def label_for_status(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def label_for_kind(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)
