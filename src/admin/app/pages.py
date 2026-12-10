"""Pages: the site's own long reading, apart from articles (decided 2026-12-10).

Articles are news: Latest updates and Media coverage. Pages are a tree: a page can sit under another page, in an
order, and a top page can belong to a collection or project (the Gita Govinda pages: Epic, the pages under it, and
theirs, four levels deep, each with its own web address on the site). The pages under a top page follow it.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import items
from app.content import STATUS_LABELS, ValidationError, log_change, move_in
from app.models import Account, Collection, Item, Page

MAX_DEPTH = 6  # a top page is depth 0; the old site went to 3


@dataclass
class Row:
    item: Item
    page: Page
    depth: int


def _all(db: Session) -> list[tuple[Item, Page]]:
    return list(db.execute(select(Item, Page).join(Page, Page.item_id == Item.id)
                           .where(Item.kind == "page", Item.deleted_at.is_(None))).all())


def tree(db: Session, q: str = "", status: str = "") -> list[Row]:
    """Every page in reading order, each under its parent. With a search or a status, only the pages that match,
    each with the pages above it, so it is clear where it sits."""
    pairs = _all(db)
    under: dict[int | None, list[tuple[Item, Page]]] = {}
    for item, pg in pairs:
        under.setdefault(pg.parent_item_id, []).append((item, pg))
    for rows in under.values():
        rows.sort(key=lambda r: (r[1].display_order, r[0].id))
    ids = {item.id for item, _ in pairs}
    rows: list[Row] = []
    shown: set[int] = set()

    def walk(parent: int | None, depth: int) -> None:
        for item, pg in under.get(parent, []):
            if item.id in shown:
                continue
            shown.add(item.id)
            rows.append(Row(item, pg, depth))
            walk(item.id, depth + 1)
    walk(None, 0)
    # A page whose parent was deleted shows at the top, so it can't be lost.
    for parent, orphans in under.items():
        if parent is not None and parent not in ids:
            for item, pg in orphans:
                if item.id not in shown:
                    shown.add(item.id)
                    rows.append(Row(item, pg, 0))
                    walk(item.id, 1)
    q = q.strip().lower()
    if not q and status not in STATUS_LABELS:
        return rows
    parent_of = {item.id: pg.parent_item_id for item, pg in pairs}
    keep: set[int] = set()
    for row in rows:
        if (not q or q in row.item.title.lower()) and (status not in STATUS_LABELS or row.item.status == status):
            node: int | None = row.item.id
            while node is not None and node not in keep:
                keep.add(node)
                node = parent_of.get(node)
    return [row for row in rows if row.item.id in keep]


def get_page(db: Session, item_id: int) -> tuple[Item, Page]:
    item = db.get(Item, item_id)
    pg = db.get(Page, item_id)
    if item is None or pg is None or item.deleted_at is not None or item.kind != "page":
        raise LookupError("page")
    return item, pg


def ancestors(db: Session, pg: Page) -> list[Item]:
    """The pages above this one, from the top page down."""
    chain: list[Item] = []
    seen: set[int] = {pg.item_id}
    parent = pg.parent_item_id
    while parent is not None and parent not in seen:
        seen.add(parent)
        item = db.get(Item, parent)
        above = db.get(Page, parent)
        if item is None or above is None:
            break
        chain.insert(0, item)
        parent = above.parent_item_id
    return chain


def children(db: Session, item_id: int) -> list[tuple[Item, Page]]:
    return list(db.execute(select(Item, Page).join(Page, Page.item_id == Item.id)
                           .where(Page.parent_item_id == item_id, Item.deleted_at.is_(None))
                           .order_by(Page.display_order, Item.id)).all())


def top_collection(db: Session, pg: Page) -> Item | None:
    """The collection or project the page's top page belongs to."""
    chain = ancestors(db, pg)
    top = db.get(Page, chain[0].id) if chain else pg
    return db.get(Item, top.collection_item_id) if top and top.collection_item_id else None


def pages_of_collection(db: Session, collection_id: int) -> list[tuple[Item, Page]]:
    return list(db.execute(select(Item, Page).join(Page, Page.item_id == Item.id)
                           .where(Page.collection_item_id == collection_id, Page.parent_item_id.is_(None),
                                  Item.deleted_at.is_(None))
                           .order_by(Page.display_order, Item.id)).all())


def _below(db: Session, item_id: int) -> set[int]:
    """The pages under this one, at any depth."""
    found: set[int] = set()
    todo = [item_id]
    while todo:
        ids = [i for (i,) in db.execute(select(Page.item_id).where(Page.parent_item_id.in_(todo))).all()]
        todo = [i for i in ids if i not in found]
        found.update(todo)
    return found


def parent_choices(db: Session, item: Item | None = None) -> list[Row]:
    """Pages this one can go under: not itself, nor a page under it."""
    not_allowed = ({item.id} | _below(db, item.id)) if item else set()
    return [row for row in tree(db) if row.item.id not in not_allowed and row.depth < MAX_DEPTH]


def collection_choices(db: Session) -> list[Item]:
    return list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                           .where(Collection.kind.in_(("collection", "project")), Item.deleted_at.is_(None))
                           .order_by(Item.title)).scalars())


def _siblings(db: Session, parent_id: int | None) -> list[Page]:
    stmt = select(Page).join(Item, Item.id == Page.item_id).where(Item.deleted_at.is_(None))
    stmt = stmt.where(Page.parent_item_id == parent_id) if parent_id else stmt.where(Page.parent_item_id.is_(None))
    return list(db.execute(stmt.order_by(Page.display_order, Page.item_id)).scalars())


def _renumber(rows: list[Page]) -> None:
    for n, row in enumerate(rows, start=1):
        row.display_order = n


def _placement(db: Session, form, item: Item | None) -> tuple[int | None, int | None]:
    """The parent page and the collection chosen on the form, checked."""
    raw = (form.get("parent_id") or "").strip()
    parent_id = int(raw) if raw.isdigit() else None
    if parent_id is not None:
        if item is not None and (parent_id == item.id or parent_id in _below(db, item.id)):
            raise ValidationError("A page can't go under itself or under a page that is under it.")
        try:
            _, parent_page = get_page(db, parent_id)
        except LookupError:
            raise ValidationError("That parent page no longer exists. Choose another.")
        if len(ancestors(db, parent_page)) + 1 > MAX_DEPTH:
            raise ValidationError(f"Pages can go at most {MAX_DEPTH} levels under a top page.")
    raw = (form.get("collection_id") or "").strip()
    collection_id = int(raw) if raw.isdigit() and parent_id is None else None
    if collection_id is not None and collection_id not in {c.id for c in collection_choices(db)}:
        raise ValidationError("Choose a collection or project from the list.")
    return parent_id, collection_id


def create_page(db: Session, actor: Account, form) -> Item:
    parent_id, collection_id = _placement(db, form, None)
    title = form.get("title") or ""
    item = items.create_item(db, actor, "page", title, slug=items.unique_slug(db, "page", title, empty="page"))
    siblings = _siblings(db, parent_id)
    db.add(Page(item_id=item.id, parent_item_id=parent_id, collection_item_id=collection_id,
                display_order=len(siblings) + 1))
    db.flush()
    log_change(db, item, actor, {"title": (None, item.title)}, action="create")
    items.update_basics(db, item, actor, form)  # summary, text and who can see it; commits
    return item


def update_page(db: Session, item: Item, pg: Page, actor: Account, form) -> dict:
    parent_id, collection_id = _placement(db, form, item)
    extra: dict = {}
    if parent_id != pg.parent_item_id:
        old_parent = pg.parent_item_id
        before = db.get(Item, old_parent).title if old_parent else "(top page)"
        after = db.get(Item, parent_id).title if parent_id else "(top page)"
        pg.parent_item_id = parent_id
        pg.display_order = len(_siblings(db, parent_id)) + 1  # goes last among its new neighbours
        db.flush()
        _renumber(_siblings(db, old_parent))
        extra["under"] = (before, after)
    if collection_id != pg.collection_item_id:
        before = db.get(Item, pg.collection_item_id).title if pg.collection_item_id else ""
        after = db.get(Item, collection_id).title if collection_id else ""
        pg.collection_item_id = collection_id
        extra["part of"] = (before, after)
    return items.update_basics(db, item, actor, form, extra)


def move_page(db: Session, item: Item, pg: Page, actor: Account, direction: str) -> None:
    rows = _siblings(db, pg.parent_item_id)
    index = next((i for i, row in enumerate(rows) if row.item_id == item.id), None)
    target = move_in(rows, index, direction, "That page is not in this list.")
    if target is not None:
        _renumber(rows)
        log_change(db, item, actor, {"place": (index + 1, target + 1)})
    db.commit()


def delete_blockers(db: Session, item: Item) -> list[str]:
    under = len(children(db, item.id))
    return [f"{under} page{'s' if under != 1 else ''} under it"] if under else []


def delete_page(db: Session, item: Item, pg: Page, actor: Account) -> None:
    if delete_blockers(db, item):
        raise ValidationError("Move or delete the pages under this one first.")
    parent = pg.parent_item_id
    items.delete_item(db, item, actor)  # commits
    _renumber(_siblings(db, parent))
    db.commit()
