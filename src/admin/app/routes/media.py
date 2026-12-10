"""The media library: the list of videos, audio and pictures, and one media item's page."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import catalogue, content, items
from app.content import ValidationError
from app.db import get_db
from app.forms import parse, values_from
from app.models import Account
from app.web import (
    FormData, flash, not_found, page, paginate, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, VIEW, publish_context,
)

router = APIRouter()


# ---------- media library ----------

@router.get("/media", response_class=HTMLResponse)
def media_list(request: Request, q: str = "", type: str = "", source: str = "", status: str = "", unused: str = "",
               p: str = "1", me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    paged = paginate(db, catalogue.media_query(q, type, source, status, unused == "1"), p, scalars=False)
    return page(request, "media_list.html", me=me, paged=paged, q=q, type=type, source=source, status=status,
                unused=unused == "1", uses=catalogue.use_counts(db, [i.id for i, _ in paged.rows]))


@router.get("/media/{item_id}", response_class=HTMLResponse)
def media_detail(request: Request, item_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        item, media = catalogue.get_media(db, item_id)
    except LookupError:
        raise not_found("media item")
    fields = catalogue.media_fields(db)
    if media.source == "upload":
        fields = [f for f in fields if f.name not in ("source", "external_ref")]
    return page(request, "media_detail.html", me=me, item=item, media=media, fields=fields,
                values=values_from(media, fields), used=items.used_in(db, item.id), **publish_context(db, item),
                history=content.recent_changes(db, limit=30, item_id=item.id))


@router.post("/media/{item_id}")
def media_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
               db: Session = Depends(get_db)):
    try:
        item, media = catalogue.get_media(db, item_id)
    except LookupError:
        raise not_found("media item")

    def save():
        fields = catalogue.media_fields(db)
        if media.source == "upload":
            fields = [f for f in fields if f.name not in ("source", "external_ref")]
        return catalogue.update_media(db, me, item, media, form.get("title"), parse(fields, form))
    return run(request, db, f"/media/{item_id}", save, lambda c: "Saved." if c else "Nothing has changed.")


@router.post("/media/{item_id}/delete")
def media_delete(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    try:
        item, _ = catalogue.get_media(db, item_id)
    except LookupError:
        raise not_found("media item")
    title = item.title
    try:
        items.delete_media(db, item, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/media/{item_id}#delete")
    flash(request, f"{title} has been deleted.")
    return redirect("/media")
