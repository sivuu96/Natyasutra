"""A section's class list is in published order, newest first (review 2026-12-12): a pack of parts that
kept an old class's date is not put at the top because it was edited recently."""

from datetime import datetime

from app import classes
from app.models import Item
from tests.conftest import make_class, make_collection
from tests.test_review3 import admin, client  # noqa: F401


def test_classes_are_listed_newest_published_first_then_the_ones_not_live(db, refs, admin, client):
    old, new, draft = (make_class(db, admin, t) for t in ("Old Varnam", "New Tillana", "Draft Padam"))
    for item, when in ((old, datetime(2020, 3, 22)), (new, datetime(2025, 1, 5))):
        item = db.get(Item, item.id)
        item.status, item.published_from = "published", when
    db.commit()
    db.get(Item, old.id).updated_at = datetime(2026, 12, 12)  # edited just now
    db.get(Item, new.id).updated_at = datetime(2025, 1, 5)
    db.commit()

    titles = [r.item.title for r in classes.list_classes(db)]
    assert titles.index("New Tillana") < titles.index("Old Varnam") < titles.index("Draft Padam")
    items = [db.get(Item, i.id) for i in (draft, old, new)]
    assert [i.title for i in sorted(items, key=classes._list_order)] == ["New Tillana", "Old Varnam", "Draft Padam"]


def test_moving_a_part_counts_only_the_parts_shown_not_deleted_ones(db, refs, admin, client):
    """Gita Govinda (review 2026-12-12): links to its deleted classes stayed, hidden, among the shown ones,
    so moving a class to the last place put it among them and it showed in place 4."""
    from app import items
    from app.models import Membership
    bundle = make_collection(db, admin, "collection", "Song Pack")
    parts = [make_class(db, admin, t) for t in ("Song One", "Song Two", "Gone A", "Gone B", "Song Three")]
    for part in parts:
        db.add(Membership(collection_item_id=bundle.id, item_id=part.id, display_order=0))
    for gone in parts[2:4]:
        db.get(Item, gone.id).deleted_at = datetime(2026, 12, 1)
    db.commit()

    def shown():
        return [member.title for _, member, _ in items.members(db, bundle.id)]

    assert shown() == ["Song One", "Song Two", "Song Three"]
    items.move_member(db, db.get(Item, bundle.id), admin, parts[0].id, "3")  # dragged to the last place
    assert shown() == ["Song Two", "Song Three", "Song One"]
    items.move_member(db, db.get(Item, bundle.id), admin, parts[0].id, "down")  # already last: stays
    assert shown() == ["Song Two", "Song Three", "Song One"]
    items.move_member(db, db.get(Item, bundle.id), admin, parts[0].id, "up")
    assert shown() == ["Song Two", "Song One", "Song Three"]
