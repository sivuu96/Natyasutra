"""The tabs and actions every catalogue item shares: images, people, categories, more, schedule,
members, price, publishing, Latest and removing. Each area's pages (classes, collections, galleries,
products, articles, media) are in their own file and use the helpers here."""

from __future__ import annotations


from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app import bundles, catalogue, community, content, galleries, items, latest, people, pricing, publishing
from app import classes as classes_svc
from app import sales
from app.content import ValidationError
from app.db import get_db
from app.forms import Field, parse
from app.models import Account, Collection, Item, Order, OrderItem, RatingReview
from app.web import (
    FormData, demand, int_or_none, not_found, paginate, posted, redirect, require, run,
)

router = APIRouter()
VIEW, EDIT, PUBLISH = "programme.view", "programme.update", "programme.publish"


def typed(form) -> dict:
    """What was typed into a form, to show it again after a mistake."""
    return {key: form.get(key) for key in form.keys() if key != "csrf_token"}


# ---------- shared tabs ----------

# The periods an item's Sales tab can show. The financial year starts on 1 April (India).
SALES_PERIODS = {"all": "All time", "30d": "Last 30 days", "1y": "Last 1 year", "2y": "Last 2 years",
                 "fy": "This financial year", "custom": "Choose dates"}


def _day(value) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def sales_period(preset: str, date_from: str = "", date_to: str = "", today: date | None = None):
    """(start, end, label) for the Sales tab: end is exclusive; None means no limit on that side."""
    today = today or datetime.utcnow().date()
    as_dt = lambda d: datetime.combine(d, datetime.min.time())  # noqa: E731
    tomorrow = as_dt(today + timedelta(days=1))
    if preset == "30d":
        return as_dt(today - timedelta(days=29)), tomorrow, SALES_PERIODS[preset]
    if preset in ("1y", "2y"):
        years = 1 if preset == "1y" else 2
        try:
            start = today.replace(year=today.year - years)
        except ValueError:  # 29 February
            start = today.replace(year=today.year - years, day=28)
        return as_dt(start + timedelta(days=1)), tomorrow, SALES_PERIODS[preset]
    if preset == "fy":
        first = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
        return as_dt(first), tomorrow, f"Financial year {first.year}–{str(first.year + 1)[-2:]}"
    if preset == "custom":
        from app.reports import chosen_dates
        days = chosen_dates(_day(date_from), _day(date_to), today)
        if days:
            start, end = days
            return as_dt(start), as_dt(end + timedelta(days=1)), f"{start:%d %b %Y} – {end:%d %b %Y}"
    return None, None, SALES_PERIODS["all"]


def tab_context(db: Session, item: Item, tab: str, q: str = "", query=None) -> dict:
    """query: the page's other query values (the Sales tab's period and page)."""
    query = query or {}
    ctx: dict = {}
    if tab == "images":
        from app.fmt import CLASS_IMAGE_ROLES
        collection = db.get(Collection, item.id) if item.kind == "collection" else None
        ctx.update(images=items.images(db, item.id),
                   image_roles=CLASS_IMAGE_ROLES if collection and collection.kind == "programme" else None)
    elif tab == "people":
        people_list = items.contributors(db)
        ctx.update(credits=items.credits(db, item.id), roles=items.roles(db), all_people=people_list,
                   people_kinds=people.kinds_of(db, [c.id for c in people_list]))
    elif tab == "categories":
        ctx.update(item_categories=items.item_categories(db, item.id), all_categories=items.categories(db))
    elif tab == "more":
        ctx.update(languages=items.languages(db), tags=", ".join(t.label for t in items.tags_for(db, item.id)))
    elif tab == "history":
        ctx.update(history=content.recent_changes(db, limit=60, item_id=item.id))
    elif tab == "pricing":
        ctx.update(prices=pricing.active_prices(db, item.id), price_history=pricing.price_history(db, item.id),
                   price_summary=pricing.price_summary(db, item.id), PERIOD_UNITS=pricing.PERIOD_UNITS)
    elif tab == "sales":
        preset = query.get("period") or "all"
        preset = preset if preset in SALES_PERIODS else "all"
        if _day(query.get("date_from", "")) or _day(query.get("date_to", "")):
            preset = "custom"  # typed dates are used whatever Period says (twelfth review)
        start, end, period_label = sales_period(preset, query.get("date_from", ""), query.get("date_to", ""))
        where = [OrderItem.item_id == item.id]
        if start is not None:
            where += [Order.created_at >= start, Order.created_at < end]
        # paid sales, with free sign-ups (orders that came to nothing) apart (review, 2026-12-13)
        paid_count, free_count = db.execute(select(
            func.sum(case((sales.paid_for(), 1), else_=0)), func.sum(case((sales.free_order(), 1), else_=0)))
            .select_from(OrderItem).join(Order, Order.id == OrderItem.order_id).where(*where)).one()
        paid_count, free_count = int(paid_count or 0), int(free_count or 0)
        kind = query.get("kind", "")
        kind = kind if kind in ("paid", "free") else ("free" if free_count and not paid_count else "paid")
        where.append(sales.free_order() if kind == "free" else sales.paid_for())
        paged = paginate(db, select(OrderItem, Order, Account).join(Order, Order.id == OrderItem.order_id)
                         .join(Account, Account.id == Order.account_id).where(*where)
                         .order_by(Order.created_at.desc(), Order.id.desc()), query.get("p"), scalars=False)
        # India is what was paid in rupees, abroad what was paid in dollars (the rule Insights uses)
        totals = db.execute(select(
            func.count(),
            func.sum(case((Order.currency == "USD", 0), else_=1)),
            func.sum(case((Order.currency == "USD", 0), else_=OrderItem.line_total_inr)),
            func.sum(case((Order.currency == "USD", 1), else_=0)),
            func.sum(case((Order.currency == "USD", OrderItem.line_total_usd), else_=0)))
            .join(Order, Order.id == OrderItem.order_id).where(*where)).one()
        ctx.update(sales=[tuple(r) for r in paged.rows], sales_paged=paged, sales_periods=SALES_PERIODS,
                   sales_preset=preset, sales_period_label=period_label,
                   sales_from=query.get("date_from", ""), sales_to=query.get("date_to", ""),
                   sales_kind=kind, sales_counts={"paid": paid_count, "free": free_count},
                   sales_totals={"count": totals[0] or 0, "india": int(totals[1] or 0), "inr": totals[2] or 0,
                                 "abroad": int(totals[3] or 0), "usd": totals[4] or 0})
    elif tab == "reviews":
        ctx.update(reviews=[tuple(r) for r in db.execute(
            select(RatingReview, Account).join(Account, Account.id == RatingReview.account_id)
            .where(RatingReview.item_id == item.id).order_by(RatingReview.created_at.desc()).limit(100)).all()],
            rating=community.rating_summary(db, item.id), waiting=community.rating_summary(db, item.id, "pending"))
        ctx["repeats"] = community.repeats(db, [r for r, _ in ctx["reviews"]])
    return ctx


def _item_or_404(db: Session, item_id: int) -> Item:
    try:
        return items.get_item(db, item_id)
    except LookupError:
        raise not_found("item")


def _back(db: Session, item: Item, tab: str) -> str:
    return f"{items.item_url(db, item)}?tab={tab}"


def publish_blockers(db: Session, item: Item) -> list[str]:
    """What must be done before this item can go live. Empty means it can."""
    if item.kind == "product":
        product = items.product_of(db, item.id)
        return [c.label for c in catalogue.product_checks(db, item, product) if c.blocking and not c.ok] if product else []
    if item.kind != "collection":
        return []
    kind = items.collection_kind(db, item.id)
    if kind == "programme":
        return classes_svc.missing_for_publish(classes_svc.checklist(db, item.id))
    if kind == "video_playlist":
        return [] if any(m.status == "published" for _, m, _ in items.members(db, item.id)) else ["a live video"]
    if kind in galleries.KINDS:
        noun = "photo" if kind == "photo_gallery" else "video"
        return [] if items.members(db, item.id) else [f"a {noun}"]
    ctype = items.COLLECTION_TYPES.get(kind)
    missing = []
    if ctype and ctype.bundle and pricing.fresh_price(db, item.id) is not None and bundles.problems(db, item.id):
        missing.append("the classes' parts of the bundle adding up to 100%")
    if ctype and ctype.priced and not pricing.has_price(db, item.id):
        missing.append("a price")
    if ctype and ctype.priced and not items.members(db, item.id):
        missing.append("tracks")
    return missing


def videos_not_live(db: Session, item: Item) -> list[Item]:
    """A class's, playlist's or album's videos that are not live yet: the Publish card offers to publish
    them too."""
    kind = items.collection_kind(db, item.id) if item.kind == "collection" else None
    if kind == "album":
        return [video for _, video, _ in items.album_videos(db, item.id) if video.status in ("draft", "review")]
    if kind in galleries.KINDS:
        return [m for _, m, _ in items.members(db, item.id) if m.status in ("draft", "review")]
    if kind not in ("programme", "video_playlist"):
        return []
    return [m for _, m, media in items.members(db, item.id)
            if m.status in ("draft", "review") and media is not None and media.media_type == "video"]


def publish_context(db: Session, item: Item) -> dict:
    """What the Publish card needs."""
    return {"publishing": publishing.of_item(item), "publish_blockers": publish_blockers(db, item),
            "videos_not_live": videos_not_live(db, item), "india_now": publishing.india_now()}


@router.post("/items/{item_id}/publish")
def item_publish(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    """The Publish card, for every catalogue item: publish now, schedule, or unpublish."""
    item = _item_or_404(db, item_id)
    also = videos_not_live(db, item) if form.get("with_videos") == "1" else []
    back = form.get("back") or items.item_url(db, item)
    if not back.startswith("/"):
        back = items.item_url(db, item)
    def publish():
        first = form.get("action") in ("now", "schedule") and latest.never_published(db, item)
        message = publishing.publish_item(db, item, me, form, missing=lambda: publish_blockers(db, item), also=also)
        if first and latest.to_top(db, item):
            message += " It is at the top of Latest."
        return message
    return run(request, db, back, publish, lambda message: message)


@router.get("/items/{item_id}")
def item_open(request: Request, item_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    """Any item by its number: goes to its own page, keeping what was asked for (?tab=sales&kind=free)."""
    query = request.url.query
    return redirect(items.item_url(db, _item_or_404(db, item_id)) + (f"?{query}" if query else ""))


@router.post("/items/{item_id}/images/add")
def image_add(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "images"), lambda: items.add_image(
        db, item, me, form.get("role"), media_id=int_or_none(form.get("media_id")), url=form.get("url"),
        alt_text=(form.get("alt_text") or "").strip()[:255] or None), "Image added.")


@router.post("/items/{item_id}/images/remove")
def image_remove(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "images"), lambda: items.remove_image(
        db, item, me, int_or_none(form.get("media_id")) or 0, form.get("role") or ""), "Image removed. The file is kept in the library.")


@router.post("/items/{item_id}/credits/add")
def credit_add(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
               db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "people"), lambda: items.add_credit(
        db, item, me, int_or_none(form.get("contributor_id")), int_or_none(form.get("role_id"))), "Credit added.")


@router.post("/items/{item_id}/credits/remove")
def credit_remove(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                  db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "people"), lambda: items.remove_credit(
        db, item, me, int_or_none(form.get("contributor_id")) or 0, int_or_none(form.get("role_id")) or 0), "Credit removed.")


@router.post("/items/{item_id}/categories/{action}")
def category_change(request: Request, item_id: int, action: str, form: FormData = Depends(posted),
                    me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    category_id = int_or_none(form.get("category_id"))
    actions = {
        "add": lambda: items.add_category(db, item, me, category_id, form.get("primary") == "1"),
        "remove": lambda: items.remove_category(db, item, me, category_id or 0),
        "primary": lambda: items.make_primary_category(db, item, me, category_id or 0),
    }
    if action not in actions:
        raise not_found("page")
    return run(request, db, _back(db, item, "categories"), actions[action], "Categories saved.")


@router.post("/items/{item_id}/more")
def more_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "more"), lambda: items.update_more(db, item, me, form),
               lambda changed: "Saved." if changed else "Nothing has changed.")


SCHEDULE_FIELDS = [Field("starts_at", "Starts", "datetime"), Field("ends_at", "Ends", "datetime"),
                   Field("max_participants", "Most participants", "int", min=1, max=65000)]


@router.post("/items/{item_id}/schedule")
def schedule_save(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                  db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    collection = db.get(Collection, item.id)
    if collection is None:
        raise not_found("collection")

    def save():
        data = parse(SCHEDULE_FIELDS, form)
        if data["starts_at"] and data["ends_at"] and data["ends_at"] <= data["starts_at"]:
            raise ValidationError("The end must be after the start.")
        from app.forms import apply
        changed = apply(collection, data)
        content.log_change(db, item, me, changed)
        db.commit()
        return changed
    return run(request, db, _back(db, item, "details"), save, lambda c: "Dates saved." if c else "Nothing has changed.")


@router.post("/items/{item_id}/members/{action}")
def members_change(request: Request, item_id: int, action: str, form: FormData = Depends(posted),
                   me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    ckind = items.collection_kind(db, item.id)
    ctype = items.COLLECTION_TYPES.get(ckind)
    if ctype is None or ckind == "playlist":
        raise HTTPException(status_code=400, detail="This can't be changed here.")
    member_id = int_or_none(form.get("member_id")) or 0
    actions = {
        "add": (lambda: items.add_member(db, item, me, member_id, ctype.member_types), "Added."),
        "new": (lambda: items.new_member(db, item, me, form.get("title"), form.get("url")), "Added at the end."),
        "remove": (lambda: items.remove_member(db, item, me, member_id), "Removed. The item itself is kept."),
        "move": (lambda: items.move_member(db, item, me, member_id, form.get("direction") or ""), None),
        "preview": (lambda: items.toggle_preview(db, item, me, member_id), None),
        "shares": (lambda: bundles.set_shares(db, item, me, form), "Parts saved."),
        "fill": (lambda: bundles.fill_from_prices(db, item, me), "Parts worked out from the class prices. "
                 "Change any of them and save."),
    }
    if action not in actions:
        raise not_found("page")
    if action in ("shares", "fill"):
        demand(request, "price.update")
    fn, ok = actions[action]
    return run(request, db, _back(db, item, "members"), fn, ok)


@router.post("/items/{item_id}/pricing")
def price_save(request: Request, item_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("price.update")), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "pricing"), lambda: pricing.set_price(db, item, me, form),
               "Price saved. The old price is kept in the history.")


@router.post("/items/{item_id}/pricing/stop")
def price_stop(request: Request, item_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("price.update")), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "pricing"), lambda: pricing.stop_selling(db, item, me),
               "No longer sold. It is a list of classes again; the old price is kept in the history.")


@router.post("/items/{item_id}/archive")
def item_archive(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details"), lambda: items.archive(db, item, me),
               "Removed from the site. It is kept, with its history, and can be brought back by changing its status.")


@router.post("/items/{item_id}/latest")
def item_latest(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    """The "Show in Latest" box on a dance class."""
    item = _item_or_404(db, item_id)
    back = form.get("back") or items.item_url(db, item)
    if not back.startswith("/") or back.startswith("//"):
        back = items.item_url(db, item)
    show = form.get("show") == "1"
    return run(request, db, back, lambda: latest.set_shown(db, me, item, show, form.get("until")),
               lambda changed: ("Saved: it shows in Latest when it is live." if show else "Taken out of Latest.")
               if changed else "Nothing was changed.")


def _tick_latest(db: Session, me: Account, item, form) -> None:
    """A new dance class: "Show in Latest" starts ticked on its Add form."""
    if form.get("show_in_latest") == "1" and latest.can_be_in(db, item):  # dance classes only
        latest.set_shown(db, me, item, True)


@router.post("/items/{item_id}/details")
def item_details_save(request: Request, item_id: int, form: FormData = Depends(posted),
                      me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    """Details for albums, galleries, collections and projects."""
    item = _item_or_404(db, item_id)
    ckind = items.collection_kind(db, item.id)
    if ckind not in items.COLLECTION_TYPES or ckind == "playlist":
        raise HTTPException(status_code=400, detail="This can't be changed here.")

    def save():
        extra = {}
        if ckind == "video_playlist":
            collection = db.get(Collection, item.id)
            area_id = int_or_none(form.get("area_id"))
            if area_id is None or db.get(classes_svc.DimClassArea, area_id) is None:
                raise ValidationError("Please choose the section the playlist is in, such as Dance.")
            if collection.area_id != area_id:
                extra["section"] = (collection.area_id, area_id)
                collection.area_id = area_id
        return items.update_basics(db, item, me, form, extra=extra)
    return run(request, db, _back(db, item, "details"), save, lambda c: "Saved." if c else "Nothing has changed.")


def _ctype(kind: str) -> items.CollectionType:
    return items.COLLECTION_TYPES[kind]
