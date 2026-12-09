"""The Photo gallery and the Video gallery (app/galleries.py), and the old /galleries addresses."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import galleries, items
from app.content import ValidationError
from app.db import get_db
from app.models import Account, Item
from app.web import (
    FormData, flash, not_found, page, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, VIEW, _ctype, _item_or_404, typed,
)

from app.routes.music_and_collections import _collection_detail

router = APIRouter()


# ---------- the Photo gallery and the Video gallery (app/galleries.py) ----------

def _gallery_page(request, db, me, kind, values=None):
    return page(request, "gallery.html", me=me, kind=kind, ctype=_ctype(kind),
                sections=galleries.sections(db, kind), values=values or {},
                picture_url=galleries.picture_url, youtube_thumb=galleries.youtube_thumb)


@router.get("/photo-gallery", response_class=HTMLResponse)
def photo_gallery(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _gallery_page(request, db, me, "photo_gallery")


@router.get("/video-gallery", response_class=HTMLResponse)
def video_gallery(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _gallery_page(request, db, me, "video_gallery")


def _section_new(request, db, me, kind, form):
    try:
        item = galleries.create_section(db, me, kind, form.get("title") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return _gallery_page(request, db, me, kind, typed(form))
    flash(request, "The section has been created as Not live, at the top of the gallery. Add its "
                   f"{_ctype(kind).member_noun}s, then publish it.")
    return redirect(f"{galleries.PATHS[kind]}/{item.id}?tab=members")


@router.post("/photo-gallery/new")
def photo_section_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                      db: Session = Depends(get_db)):
    return _section_new(request, db, me, "photo_gallery", form)


@router.post("/video-gallery/new")
def video_section_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                      db: Session = Depends(get_db)):
    return _section_new(request, db, me, "video_gallery", form)


@router.get("/photo-gallery/{item_id}", response_class=HTMLResponse)
def photo_section(request: Request, item_id: int, tab: str = "details", q: str = "",
                  me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_detail(request, db, me, item_id, ("photo_gallery",), tab, q)


@router.get("/video-gallery/{item_id}", response_class=HTMLResponse)
def video_section(request: Request, item_id: int, tab: str = "details", q: str = "",
                  me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_detail(request, db, me, item_id, ("video_gallery",), tab, q)


def _section_item(db, item_id) -> Item:
    item = _item_or_404(db, item_id)
    if items.collection_kind(db, item.id) not in galleries.KINDS:
        raise not_found("gallery section")
    return item


@router.post("/gallery-sections/{item_id}/move")
def gallery_section_move(request: Request, item_id: int, form: FormData = Depends(posted),
                         me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _section_item(db, item_id)
    kind = items.collection_kind(db, item.id)
    return run(request, db, galleries.PATHS[kind],
               lambda: galleries.move_section(db, me, item, form.get("direction") or ""), None)


@router.post("/gallery-sections/{item_id}/add")
def gallery_member_add(request: Request, item_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _section_item(db, item_id)
    noun = _ctype(items.collection_kind(db, item.id)).member_noun
    try:
        galleries.add(db, me, item, form.get("url"), form.get("title"), form.get("description"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        request.session["gallery_typed"] = {k: (form.get(k) or "")[:600] for k in ("url", "title", "description")}
        return redirect(f"{items.item_url(db, item)}?tab=members#add")
    flash(request, f"{noun.capitalize()} added." + ("" if item.status == "published"
                                                     else " It goes live when you publish the section."))
    return redirect(f"{items.item_url(db, item)}?tab=members#add")


@router.post("/gallery-sections/{item_id}/members/{member_id}")
def gallery_member_save(request: Request, item_id: int, member_id: int, form: FormData = Depends(posted),
                        me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _section_item(db, item_id)
    return run(request, db, f"{items.item_url(db, item)}?tab=members#m{member_id}",
               lambda: galleries.update(db, me, item, member_id, form.get("title"), form.get("description"),
                                        form.get("url")),
               lambda c: "Saved." if c else "Nothing has changed.")


@router.get("/galleries", response_class=HTMLResponse)
@router.get("/galleries/new", response_class=HTMLResponse)
def galleries_old(me: Account = Depends(require(VIEW))):
    """Galleries became the Photo gallery and the Video gallery (2026-12-07): old links still work."""
    return redirect("/photo-gallery")


@router.get("/galleries/{item_id:int}", response_class=HTMLResponse)
def gallery_old(item_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return redirect(items.item_url(db, _section_item(db, item_id)))
