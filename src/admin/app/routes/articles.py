"""Articles, as two lists with their own forms (review, 2026-12-13): Latest updates (/articles/updates)
and Media coverage (/articles/media). Pages are in pages.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import articles as svc
from app import content, items, uploads
from app.content import STATUS_LABELS, ValidationError
from app.db import get_db
from app.models import Account
from app.web import FormData, flash, not_found, page, paginate, posted, redirect, require, run
from app.routes.item_tabs import EDIT, VIEW, publish_context, tab_context, typed

router = APIRouter()

TABS = {"latest_update": ("details", "images", "videos", "more", "history"),
        "media": ("details", "images", "more", "history")}


def _section(path: str) -> svc.Section:
    if path not in svc.SECTIONS:
        raise not_found("page")
    return svc.SECTIONS[path]


def _article(db: Session, item_id: int):
    try:
        return svc.get_article(db, item_id)
    except LookupError:
        raise not_found("article")


def _form_context(db: Session, section: svc.Section) -> dict:
    return {"section": section, "publications": svc.publications(db), "LINK_KINDS": svc.LINK_KINDS,
            "uploads_ready": uploads.enabled()}


@router.get("/articles")
def articles_home(me: Account = Depends(require(VIEW))):
    return redirect("/articles/updates")


@router.get("/articles/{item_id:int}")
def article_open(item_id: int, tab: str = "", me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    """An article by its number (links from elsewhere): goes to it under its own list."""
    _, article = _article(db, item_id)
    return redirect(f"/articles/{svc.section_of(db, article).path}/{item_id}" + (f"?tab={tab}" if tab else ""))


@router.post("/articles/{item_id:int}")
def article_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    item, article = _article(db, item_id)
    return run(request, db, f"/articles/{item_id}", lambda: svc.update_article(db, item, article, me, form),
               lambda c: "Saved." if c else "Nothing has changed.")


@router.post("/articles/{item_id:int}/links/{action}")
def article_link(request: Request, item_id: int, action: str, form: FormData = Depends(posted),
                 me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item, _ = _article(db, item_id)
    if action == "add":
        return run(request, db, f"/articles/{item_id}", lambda: svc.add_link(db, item, me, form.get("kind"),
                                                                              form.get(f"target_{form.get('kind')}")),
                   "Linked.")
    if action == "remove":
        return run(request, db, f"/articles/{item_id}", lambda: svc.remove_link(db, item, me, form.get("link_id")),
                   "Link removed.")
    raise not_found("page")


@router.post("/articles/{item_id:int}/videos/add")
def article_video_add(request: Request, item_id: int, form: FormData = Depends(posted),
                      me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item, _ = _article(db, item_id)
    return run(request, db, f"/articles/{item_id}?tab=videos",
               lambda: svc.add_video(db, item, me, form.get("title"), form.get("url")), "Video added.")


@router.post("/articles/{item_id:int}/videos/{video_id:int}/{action}")
def article_video_change(request: Request, item_id: int, video_id: int, action: str, form: FormData = Depends(posted),
                         me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item, _ = _article(db, item_id)
    back = f"/articles/{item_id}?tab=videos"
    if action == "move":
        return run(request, db, back, lambda: svc.move_video(db, item, me, video_id, form.get("direction") or ""), None)
    if action == "remove":
        return run(request, db, back, lambda: svc.remove_video(db, item, me, video_id),
                   "Video taken off this article. The video itself is kept in the library.")
    raise not_found("page")


@router.get("/articles/{path}", response_class=HTMLResponse)
def articles_list(request: Request, path: str, q: str = "", status: str = "", p: str = "1",
                  me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    section = _section(path)
    paged = paginate(db, svc.list_query(section, q, status), p, scalars=False)
    return page(request, "articles_list.html", me=me, rows=paged.rows, paged=paged, q=q, status=status,
                section=section, counts=svc.counts(db), STATUS_LABELS=STATUS_LABELS)


@router.get("/articles/{path}/new", response_class=HTMLResponse)
def article_new_form(request: Request, path: str, me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    section = _section(path)
    return page(request, "article_edit.html", me=me, item=None, article=None, body="", tab="details",
                tabs=TABS[section.code], history=[], **_form_context(db, section))


@router.post("/articles/{path}/new")
def article_new(request: Request, path: str, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    section = _section(path)
    try:
        item = svc.create_article(db, me, section, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return page(request, "article_edit.html", me=me, item=None, article=None, body=form.get("body") or "",
                    tab="details", tabs=TABS[section.code], history=[], draft=typed(form),
                    **_form_context(db, section))
    flash(request, "Saved. It is Not live until you publish it.")
    return redirect(f"/articles/{section.path}/{item.id}")


@router.get("/articles/{path}/{item_id:int}", response_class=HTMLResponse)
def article_edit_form(request: Request, path: str, item_id: int, tab: str = "details", q: str = "",
                      me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    item, article = _article(db, item_id)
    section = svc.section_of(db, article)
    if section.path != path:
        return redirect(f"/articles/{section.path}/{item_id}")
    tabs = TABS[section.code]
    tab = tab if tab in tabs else "details"
    extra = {}
    if tab == "details":
        extra = {"links": svc.links(db, item.id), "link_options": svc.link_options(db),
                 "tags": ", ".join(t.label for t in items.tags_for(db, item.id)),
                 "clipping_url": uploads.view_url(article.clipping_key) if article.clipping_key else None}
    elif tab == "videos":
        extra = {"videos": svc.videos(db, item.id)}
    return page(request, "article_edit.html", me=me, item=item, article=article, body=svc._body_text(db, item.id),
                tab=tab, tabs=tabs, base=f"/articles/{section.path}/{item.id}", **publish_context(db, item),
                **_form_context(db, section),
                **{"history": content.recent_changes(db, limit=60, item_id=item.id), **tab_context(db, item, tab, q)},
                **extra)
