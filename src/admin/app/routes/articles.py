"""Articles (Latest updates and Media coverage): the list, adding one, and editing it. Pages are in pages.py."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import articles as articles_svc
from app import content, items
from app.content import STATUS_LABELS, ValidationError
from app.db import get_db
from app.models import Account, DimArticleType, Item
from app.web import (
    FormData, flash, not_found, page, paginate, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, VIEW, publish_context, tab_context, typed,
)

router = APIRouter()


# ---------- articles ----------

ARTICLE_TABS = ("details", "images", "people", "categories", "more", "history")


@router.get("/articles", response_class=HTMLResponse)
def articles_list(request: Request, q: str = "", status: str = "", type: str = "", p: str = "1",
                  me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    from app.models import Article
    stmt = (select(Item, Article, DimArticleType.code).join(Article, Article.item_id == Item.id)
            .outerjoin(DimArticleType, DimArticleType.id == Article.article_type_id)
            .where(Item.kind == "article", Item.deleted_at.is_(None)))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if status in STATUS_LABELS:
        stmt = stmt.where(Item.status == status)
    if type:
        stmt = stmt.where(DimArticleType.code == type)
    paged = paginate(db, stmt.order_by(Item.updated_at.desc(), Item.id.desc()), p, scalars=False)
    types = {t.code: t.label for t in db.execute(select(DimArticleType).order_by(DimArticleType.label)).scalars()}
    return page(request, "articles_list.html", me=me, rows=paged.rows, paged=paged, q=q, status=status, type=type,
                types={**types, **articles_svc.ARTICLE_TYPES})


@router.get("/articles/new", response_class=HTMLResponse)
def article_new_form(request: Request, me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return page(request, "article_edit.html", me=me, item=None, article=None, body="", tab="details", tabs=ARTICLE_TABS,
                options=articles_svc.article_options(db), history=[])


@router.post("/articles/new")
def article_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    try:
        item = articles_svc.create_article(db, me, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return page(request, "article_edit.html", me=me, item=None, article=None, body=form.get("body") or "",
                    tab="details", tabs=ARTICLE_TABS, options=articles_svc.article_options(db), history=[],
                    draft=typed(form))
    flash(request, "Article saved.")
    return redirect(f"/articles/{item.id}")


@router.get("/articles/{item_id}", response_class=HTMLResponse)
def article_edit_form(request: Request, item_id: int, tab: str = "details", q: str = "",
                      me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        item, article = articles_svc.get_article(db, item_id)
    except LookupError:
        raise not_found("article")
    tab = tab if tab in ARTICLE_TABS else "details"
    type_code = db.execute(select(DimArticleType.code).where(DimArticleType.id == article.article_type_id)).scalar()
    return page(request, "article_edit.html", me=me, item=item, article=article, article_type_code=type_code,
                body=articles_svc._body_text(db, item.id), options=articles_svc.article_options(db), tab=tab,
                sections=items.sections(db, item.id),
                tabs=ARTICLE_TABS, base=f"/articles/{item.id}", **publish_context(db, item),
                **{"history": content.recent_changes(db, limit=60, item_id=item.id), **tab_context(db, item, tab, q)})


@router.post("/articles/{item_id}")
def article_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    try:
        item, article = articles_svc.get_article(db, item_id)
    except LookupError:
        raise not_found("article")

    def save():
        return articles_svc.update_article(db, item, article, me, form)
    return run(request, db, f"/articles/{item_id}", save, lambda c: "Saved." if c else "Nothing has changed.")
