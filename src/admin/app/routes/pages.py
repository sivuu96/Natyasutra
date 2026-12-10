"""Pages: the tree of the site's own long reading (Gita Govinda's Epic and the pages under it), apart from articles."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import content, items
from app import pages as pages_svc
from app.content import ValidationError
from app.db import get_db
from app.models import Account
from app.routes.item_tabs import EDIT, PUBLISH, VIEW, publish_context, tab_context, typed
from app.web import FormData, flash, not_found, page, posted, redirect, require, run

router = APIRouter()

PAGE_TABS = ("details", "images", "people", "categories", "more", "history")


def _page_or_404(db: Session, item_id: int):
    try:
        return pages_svc.get_page(db, item_id)
    except LookupError:
        raise not_found("page")


@router.get("/pages", response_class=HTMLResponse)
def pages_list(request: Request, q: str = "", status: str = "", me: Account = Depends(require(VIEW)),
               db: Session = Depends(get_db)):
    rows = pages_svc.tree(db, q, status)
    collections = {row.page.collection_item_id for row in rows if row.page.collection_item_id}
    return page(request, "pages_list.html", me=me, rows=rows, q=q, status=status,
                collections={c.id: c for c in pages_svc.collection_choices(db) if c.id in collections})


def _new_form(request, db, me, draft: dict):
    return page(request, "page_edit.html", me=me, item=None, pg=None, tab="details", tabs=PAGE_TABS, draft=draft,
                description=draft.get("description", ""), parents=pages_svc.parent_choices(db),
                collections=pages_svc.collection_choices(db), trail=[], under=[], history=[])


@router.get("/pages/new", response_class=HTMLResponse)
def page_new_form(request: Request, parent: str = "", collection: str = "", me: Account = Depends(require(EDIT)),
                  db: Session = Depends(get_db)):
    return _new_form(request, db, me, {"parent_id": parent, "collection_id": collection})


@router.post("/pages/new")
def page_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
             db: Session = Depends(get_db)):
    try:
        item = pages_svc.create_page(db, me, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return _new_form(request, db, me, typed(form))
    flash(request, "Page saved. It is not live until you publish it.")
    return redirect(f"/pages/{item.id}")


@router.get("/pages/{item_id:int}", response_class=HTMLResponse)
def page_edit_form(request: Request, item_id: int, tab: str = "details", q: str = "",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    item, pg = _page_or_404(db, item_id)
    tab = tab if tab in PAGE_TABS else "details"
    return page(request, "page_edit.html", me=me, item=item, pg=pg, tab=tab, tabs=PAGE_TABS, base=f"/pages/{item.id}",
                draft={}, description=items.description_text(db, item.id), sections=items.sections(db, item.id),
                parents=pages_svc.parent_choices(db, item), collections=pages_svc.collection_choices(db),
                trail=pages_svc.ancestors(db, pg), under=pages_svc.children(db, item.id),
                part_of=pages_svc.top_collection(db, pg), delete_blockers=pages_svc.delete_blockers(db, item),
                **publish_context(db, item),
                **{"history": content.recent_changes(db, limit=60, item_id=item.id), **tab_context(db, item, tab, q)})


@router.post("/pages/{item_id:int}")
def page_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    item, pg = _page_or_404(db, item_id)
    return run(request, db, f"/pages/{item_id}", lambda: pages_svc.update_page(db, item, pg, me, form),
               lambda c: "Saved." if c else "Nothing has changed.")


@router.post("/pages/{item_id:int}/move")
def page_move(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    item, pg = _page_or_404(db, item_id)
    back = form.get("back") or "/pages"
    back = back if back.startswith("/pages") else "/pages"
    return run(request, db, back, lambda: pages_svc.move_page(db, item, pg, me, form.get("direction")))


@router.post("/pages/{item_id:int}/delete")
def page_delete(request: Request, item_id: int, me: Account = Depends(require(PUBLISH)),
                db: Session = Depends(get_db)):
    item, pg = _page_or_404(db, item_id)
    parent = pg.parent_item_id
    try:
        pages_svc.delete_page(db, item, pg, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/pages/{item_id}?tab=more")
    flash(request, f'"{item.title}" is deleted.')
    return redirect(f"/pages/{parent}" if parent else "/pages")
