"""Products: the list, adding one, and its page."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import catalogue, items, pricing
from app.content import ValidationError
from app.db import get_db
from app.forms import parse, values_from
from app.models import Account
from app.web import (
    FormData, flash, not_found, page, paginate, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, VIEW, publish_context, tab_context, typed,
)

router = APIRouter()


# ---------- products ----------

PRODUCT_TABS = ("details", "images", "pricing", "people", "categories", "more", "sales", "reviews", "history")


@router.get("/products", response_class=HTMLResponse)
def products_list(request: Request, q: str = "", status: str = "", p: str = "1", me: Account = Depends(require(VIEW)),
                  db: Session = Depends(get_db)):
    paged = paginate(db, catalogue.products_query(q, status), p, scalars=False)
    return page(request, "products_list.html", me=me, paged=paged, q=q, status=status,
                summaries=pricing.price_summaries(db, [i.id for i, _ in paged.rows]))


@router.get("/products/new", response_class=HTMLResponse)
def product_new_form(request: Request, me: Account = Depends(require(EDIT))):
    return page(request, "product_new.html", me=me, values={})


@router.post("/products/new")
def product_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    try:
        item = catalogue.create_product(db, me, form.get("title") or "", form.get("sku") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return page(request, "product_new.html", me=me, values=typed(form))
    flash(request, "The product has been created as Not live. Publish it when it is ready.")
    return redirect(f"/products/{item.id}")


@router.get("/products/{item_id}", response_class=HTMLResponse)
def product_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        item, product = catalogue.get_product(db, item_id)
    except LookupError:
        raise not_found("product")
    tab = tab if tab in PRODUCT_TABS else "details"
    fields = catalogue.product_fields()
    return page(request, "product_detail.html", me=me, item=item, product=product, tab=tab, tabs=PRODUCT_TABS,
                base=f"/products/{item.id}", fields=fields, values=values_from(product, fields),
                description=items.description_text(db, item.id), checks=catalogue.product_checks(db, item, product),
                **publish_context(db, item), **tab_context(db, item, tab, q, request.query_params))


@router.post("/products/{item_id}/details")
def product_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    try:
        item, product = catalogue.get_product(db, item_id)
    except LookupError:
        raise not_found("product")

    def save():
        facts = catalogue.update_product_facts(db, me, item, product, parse(catalogue.product_fields(), form))
        return items.update_basics(db, item, me, form, extra=facts)
    return run(request, db, f"/products/{item_id}?tab=details", save, lambda c: "Saved." if c else "Nothing has changed.")
