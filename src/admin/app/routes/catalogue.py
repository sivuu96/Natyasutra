"""Catalogue pages: classes, music albums, galleries, collections and projects, products, articles,
the media library, and the tabs every item shares (images, people, categories, more, history)."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import articles as articles_svc
from app import catalogue, community, content, galleries, items, latest, people, pricing, publishing
from app import classes as classes_svc
from app.content import STATUS_LABELS, ValidationError
from app.db import get_db
from app.forms import Field, parse, values_from
from app.models import Account, Collection, DimArticleType, Item, Latest, Order, OrderItem, RatingReview
from app.web import (
    FormData, flash, go_back, int_or_none, not_found, page, paginate, posted, redirect, require, run,
)

router = APIRouter()
VIEW, EDIT, PUBLISH = "programme.view", "programme.update", "programme.publish"


def typed(form) -> dict:
    """What was typed into a form, to show it again after a mistake."""
    return {key: form.get(key) for key in form.keys() if key != "csrf_token"}


# ---------- shared tabs ----------

def tab_context(db: Session, item: Item, tab: str, q: str = "") -> dict:
    ctx: dict = {}
    if tab == "images":
        ctx.update(images=items.images(db, item.id))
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
        rows = [tuple(r) for r in db.execute(
            select(OrderItem, Order, Account).join(Order, Order.id == OrderItem.order_id)
            .join(Account, Account.id == Order.account_id)
            .where(OrderItem.item_id == item.id, Order.status.in_(("paid", "refunded")))
            .order_by(Order.created_at.desc()).limit(100)).all()]
        totals = db.execute(select(func.count(), func.sum(OrderItem.line_total_inr), func.sum(OrderItem.line_total_usd))
                            .join(Order, Order.id == OrderItem.order_id)
                            .where(OrderItem.item_id == item.id, Order.status.in_(("paid", "refunded")))).one()
        ctx.update(sales=rows, sales_totals={"count": totals[0], "inr": totals[1] or 0, "usd": totals[2] or 0})
    elif tab == "reviews":
        ctx.update(reviews=[tuple(r) for r in db.execute(
            select(RatingReview, Account).join(Account, Account.id == RatingReview.account_id)
            .where(RatingReview.item_id == item.id).order_by(RatingReview.created_at.desc()).limit(100)).all()],
            rating=community.rating_summary(db, item.id))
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
def item_open(item_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    """Any item by its number: goes to its own page."""
    return redirect(items.item_url(db, _item_or_404(db, item_id)))


@router.post("/items/{item_id}/sections/add")
def section_add(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details") + "#sections", lambda: items.save_section(
        db, item, me, None, form.get("title"), form.get("text"), form.get("level")), "Section added.")


@router.post("/items/{item_id}/sections/{section_id}")
def section_save(request: Request, item_id: int, section_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details") + f"#section-{section_id}", lambda: items.save_section(
        db, item, me, section_id, form.get("title"), form.get("text"), form.get("level")),
        lambda changed: "Section saved." if changed else "Nothing has changed.")


@router.post("/items/{item_id}/sections/{section_id}/move")
def section_move(request: Request, item_id: int, section_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details") + "#sections", lambda: items.move_section(
        db, item, me, section_id, form.get("direction") or ""))


@router.post("/items/{item_id}/sections/{section_id}/remove")
def section_remove(request: Request, item_id: int, section_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details") + "#sections", lambda: items.remove_section(
        db, item, me, section_id), "Section removed.")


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
    }
    if action not in actions:
        raise not_found("page")
    fn, ok = actions[action]
    return run(request, db, _back(db, item, "members"), fn, ok)


@router.post("/items/{item_id}/pricing")
def price_save(request: Request, item_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("price.update")), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "pricing"), lambda: pricing.set_price(db, item, me, form),
               "Price saved. The old price is kept in the history.")


@router.post("/items/{item_id}/archive")
def item_archive(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    return run(request, db, _back(db, item, "details"), lambda: items.archive(db, item, me),
               "Removed from the site. It is kept, with its history, and can be brought back by changing its status.")


# ---------- classes ----------

CLASS_TABS = ("details", "videos", "audio", "pricing", "images", "people", "categories", "more", "sales", "reviews", "history")


@router.get("/content")
def content_redirect():
    return redirect("/classes")


def _class_list(request: Request, db: Session, me: Account, *, heading: str, lead: str, base: str,
                area=None, formats: tuple[str, ...] | None = None, workshops: bool = False, q: str = "",
                status: str = "", attention: str = "", category: str = "", teacher: str = "", free: str = "",
                section: str = "", mode: str = "", when: str = "", type: str = "", p: str = "1", latest: str = ""):
    """One list page: a class section, Workshops, or all classes."""
    area_id = area.id if area else None
    if area is None and section:
        chosen = classes_svc.area_by_code(db, section) if section != "none" else None
        area_id = chosen.id if chosen else (0 if section == "none" else None)
    if workshops and type in classes_svc.EVENT_FORMATS:
        formats = (type,)
    if workshops:  # workshops have no Need attention view
        attention = ""
    rows = classes_svc.list_classes(db, q, status, attention_only=attention == "1",
                                    category_id=int_or_none(category), teacher_id=int_or_none(teacher),
                                    free_only=free == "1", area_id=area_id, formats=formats,
                                    mode=mode if workshops else "", when=when if workshops else "",
                                    latest_only=latest == "1")
    number = max(1, int_or_none(p) or 1)
    from app.web import Page
    paged = Page(rows=rows[(number - 1) * 50: number * 50], total=len(rows), page=number, per_page=50)
    groups = classes_svc.class_categories(db)
    if area is not None:
        groups = [(a, cats) for a, cats in groups if a.id == area.id]
    new_query = {"area": area.code} if area else {}
    if workshops:
        new_query["format"] = "workshop"
    new_link = "/classes/new" + ("?" + "&".join(f"{k}={v}" for k, v in new_query.items()) if new_query else "")
    noun, nouns = (area.item_noun, area.item_noun_plural) if area is not None else ("class", "classes")
    return page(request, "classes_list.html", me=me, rows=paged.rows, paged=paged, heading=heading, lead=lead,
                base=base, area=area, workshops=workshops, q=q, status=status, attention=attention == "1",
                needs_attention=(0 if workshops else len(rows) if attention == "1"
                                 else classes_svc.count_attention(db, area_id, formats)),
                category=category, teacher=teacher, free=free == "1", section=section, mode=mode, when=when,
                latest=latest == "1",
                type=type, sections=classes_svc.areas(db), category_groups=groups,
                totals=_tab_totals(db, area_id, formats, len(rows), attention == "1", status),
                teachers=people.teachers(db, area_id or None), new_link=new_link,
                new_label="Add a workshop" if workshops else f"Add a {noun}",
                empty_text=("No workshops match. Try a different search, or add one." if workshops else
                            f"No {nouns} match. Try a different search, or add a new {noun}."))


def _tab_totals(db: Session, area_id, formats, shown: int, attention: bool, status: str) -> dict:
    """The counts on the All and Removed tabs. The tab being looked at counts what the filters show;
    the other counts everything it would hold."""
    totals = classes_svc.count_by_status(db, area_id, formats)
    if not attention:
        totals["removed" if status == "archived" else "all"] = shown
    return totals


@router.get("/classes", response_class=HTMLResponse)
def classes_list(request: Request, q: str = "", status: str = "", attention: str = "", category: str = "",
                 teacher: str = "", free: str = "", section: str = "", p: str = "1", latest: str = "",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _class_list(request, db, me, heading="All classes", base="/classes",
                       lead="Every class, workshop and webinar, in every section.", q=q, status=status,
                       attention=attention, category=category, teacher=teacher, free=free, section=section, p=p,
                       latest=latest)


@router.get("/classes/section/{code}", response_class=HTMLResponse)
def classes_section(request: Request, code: str, q: str = "", status: str = "", attention: str = "",
                    category: str = "", teacher: str = "", free: str = "", p: str = "1", latest: str = "",
                    me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    area = classes_svc.area_by_code(db, code)
    if area is None:
        raise not_found("section")
    return _class_list(request, db, me, heading=area.label, base=f"/classes/section/{code}", area=area,
                       formats=("class",),
                       lead=f"Each {area.item_noun} has its details, videos, prices, images and people. Open a "
                            f"{area.item_noun} to work on it. Workshops and webinars are under Workshops.",
                       q=q, status=status, attention=attention, category=category, teacher=teacher, free=free, p=p,
                       latest=latest)


@router.get("/workshops", response_class=HTMLResponse)
def workshops_list(request: Request, q: str = "", status: str = "", attention: str = "", category: str = "",
                   teacher: str = "", free: str = "", section: str = "", mode: str = "", when: str = "",
                   type: str = "", p: str = "1", latest: str = "", me: Account = Depends(require(VIEW)),
                   db: Session = Depends(get_db)):
    return _class_list(request, db, me, heading="Workshops", base="/workshops", workshops=True,
                       formats=classes_svc.EVENT_FORMATS,
                       lead="Workshops and webinars, online, in person or hybrid. The next one is listed first.",
                       q=q, status=status, attention=attention, category=category, teacher=teacher, free=free,
                       section=section, mode=mode, when=when, type=type, p=p, latest=latest)


@router.post("/items/{item_id}/latest")
def item_latest(request: Request, item_id: int, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                db: Session = Depends(get_db)):
    """The "Show in Latest" box on a class, workshop, webinar or music album."""
    item = _item_or_404(db, item_id)
    back = form.get("back") or items.item_url(db, item)
    if not back.startswith("/") or back.startswith("//"):
        back = items.item_url(db, item)
    show = form.get("show") == "1"
    return run(request, db, back, lambda: latest.set_shown(db, me, item, show, form.get("until")),
               lambda changed: ("Saved: it shows in Latest when it is live." if show else "Taken out of Latest.")
               if changed else "Nothing was changed.")


def _tick_latest(db: Session, me: Account, item, form) -> None:
    """A new class, workshop or album: "Show in Latest" starts ticked on its Add form."""
    if form.get("show_in_latest") == "1":
        latest.set_shown(db, me, item, True)


@router.get("/free")
def free_redirect(tab: str = "", status: str = "", db: Session = Depends(get_db)):
    """Free used to be one page with tabs (/free?tab=dance); each part now has its own address."""
    sections = classes_svc.areas(db)
    code = tab if tab == "albums" or any(a.code == tab for a in sections) else (sections[0].code if sections else "albums")
    return redirect(f"/free/{code}" + ("?status=archived" if status == "archived" else ""))


@router.get("/free/{tab}", response_class=HTMLResponse)
def free_list(request: Request, tab: str, status: str = "", me: Account = Depends(require(VIEW)),
              db: Session = Depends(get_db)):
    """Free content, its own part of the sidebar (fifth review). /free/<section> lists the section's free
    video playlists (each opens to its videos) and any free workshop or webinar; /free/albums lists the free
    music albums, which are listed only here. status=archived lists the removed ones instead."""
    removed = status == "archived"
    sections = classes_svc.areas(db)
    if tab != "albums" and not any(a.code == tab for a in sections):
        raise not_found("page")
    if tab == "albums":
        albums = items.free_albums(db, removed)
        return page(request, "free.html", me=me, sections=sections, tab=None, albums=albums, removed=removed,
                    album_urls=items.item_urls(db, albums), removed_count=len(items.free_albums(db, True)))
    current = next(a for a in sections if a.code == tab)
    playlists = items.free_playlists(db, current.id, removed)
    others = classes_svc.list_classes(db, "archived" if removed else "", area_id=current.id, free_only=True)
    removed_count = (len(items.free_playlists(db, current.id, True))
                     + len(classes_svc.list_classes(db, "archived", area_id=current.id, free_only=True)))
    return page(request, "free.html", me=me, sections=sections, tab=current, playlists=playlists,
                others=others, albums=[], album_urls={}, removed=removed, removed_count=removed_count)


@router.get("/classes/new", response_class=HTMLResponse)
def class_new_form(request: Request, area: str = "", format: str = "class", category: str = "",
                   me: Account = Depends(require(EDIT)), db: Session = Depends(get_db), title: str = "",
                   values: dict | None = None):
    sections = classes_svc.areas(db)
    noun = next((a.item_noun for a in sections if a.code == area), "class")
    return page(request, "class_new.html", me=me, sections=sections, area=area, noun=noun,
                format=format if format in classes_svc.FORMAT_LABELS else "class", title=title, values=values or {},
                category=db.get(classes_svc.DimCategory, int_or_none(category) or 0))


@router.post("/classes/new")
def class_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    try:
        area_id = int_or_none(form.get("area_id"))
        if area_id is None and classes_svc.areas(db):
            raise ValidationError("Please choose a section: Dance classes, Music classes and so on.")
        item = classes_svc.create_class(db, me, form.get("title") or "", area_id, form.get("format") or "class",
                                        int_or_none(form.get("category_id")))
        _tick_latest(db, me, item, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        chosen = db.get(classes_svc.DimClassArea, int_or_none(form.get("area_id")) or 0)
        return class_new_form(request, chosen.code if chosen else "", form.get("format") or "class",
                              form.get("category_id") or "", me, db, form.get("title") or "", typed(form))
    flash(request, "Created as Not live. Add its details and videos, then publish it.")
    return redirect(f"/classes/{item.id}?tab=details")


@router.get("/classes/{item_id}", response_class=HTMLResponse)
def class_detail(request: Request, item_id: int, tab: str = "details", q: str = "", from_class: str = "",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        detail = classes_svc.class_detail(db, item_id)
    except LookupError:
        raise not_found("class")
    tab = tab if tab in CLASS_TABS else "details"
    extra = tab_context(db, detail["item"], tab, q)
    if tab == "videos":
        source = int_or_none(from_class)
        extra["other_classes"] = classes_svc.other_classes(db, item_id)
        extra["from_class"] = next((c for c in extra["other_classes"] if c.id == source), None)
        extra["from_videos"] = classes_svc.live_videos(db, source) if extra["from_class"] else []
    if tab == "history":
        extra["history"] = content.recent_changes(db, limit=60, item_id=item_id)
    if tab == "details":
        extra["delete_blockers"] = items.delete_blockers(db, item_id)
    if tab == "audio":
        extra.update(addable_audio=classes_svc.addable_audio(db, item_id, q), audio_q=q,
                     audio_wait=classes_svc.audio_wait_days(db, detail["collection"]))
    coll, area = detail["collection"], detail["area"]
    nav_here = ("/workshops" if coll.format in classes_svc.EVENT_FORMATS
                else f"/classes/section/{area.code}" if area else "/classes")
    return page(request, "class_detail.html", me=me, tab=tab, tabs=CLASS_TABS, base=f"/classes/{item_id}",
                nav_here=nav_here, latest_state=latest.state(db, detail["item"]),
                schedule_fields=SCHEDULE_FIELDS, schedule_values=values_from(detail["collection"], SCHEDULE_FIELDS),
                **{**detail, **publish_context(db, detail["item"]), **extra})


def _class_action(request: Request, db: Session, item_id: int, tab: str, fn, ok: str | None = None):
    try:
        item = classes_svc.get_class(db, item_id)
    except LookupError:
        raise not_found("class")
    return run(request, db, f"/classes/{item_id}?tab={tab}", lambda: fn(item), ok)


@router.post("/classes/{item_id}/details")
def class_save_details(request: Request, item_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    def save(item):
        classes_svc.update_details(db, item, me, form)
    return _class_action(request, db, item_id, "details", save, "Saved.")


@router.post("/classes/{item_id}/remove")
def class_remove(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "details", lambda item: items.archive(db, item, me),
                         "Removed from the site. It is kept, with its history, and can be brought back "
                         "by publishing it again.")


@router.post("/classes/{item_id}/delete")
def class_delete(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    try:
        item = classes_svc.get_class(db, item_id)
    except LookupError:
        raise not_found("class")
    title = item.title
    collection = db.get(Collection, item.id)
    area = db.get(classes_svc.DimClassArea, collection.area_id) if collection.area_id else None
    usual = ("/workshops" if collection.format in classes_svc.EVENT_FORMATS
             else f"/classes/section/{area.code}" if area else "/classes")
    back = go_back(request, usual)
    try:
        items.delete_item(db, item, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/classes/{item_id}?tab=details")
    flash(request, f"“{title}” has been deleted.")
    return redirect(back)


@router.post("/classes/{item_id}/audio/add")
def class_add_audio(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    audio_id = int_or_none(form.get("audio_id"))
    return _class_action(request, db, item_id, "audio",
                         lambda item: classes_svc.add_audio(db, item, audio_id or 0, me), "Audio added.")


@router.post("/classes/{item_id}/audio/new")
def class_new_audio(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "audio", lambda item: classes_svc.new_audio(
        db, item, me, form.get("title"), form.get("url")), "Audio added at the end.")


@router.post("/classes/{item_id}/audio/{audio_id}/move")
def class_move_audio(request: Request, item_id: int, audio_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "audio",
                         lambda item: classes_svc.move_audio(db, item, audio_id, form.get("direction") or "", me))


@router.post("/classes/{item_id}/audio/{audio_id}/remove")
def class_remove_audio(request: Request, item_id: int, audio_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "audio", lambda item: classes_svc.remove_audio(db, item, audio_id, me),
                         "Audio removed. The file itself is kept.")


@router.post("/classes/{item_id}/audio/rule")
def class_audio_rule(request: Request, item_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "audio",
                         lambda item: classes_svc.set_audio_wait(db, item, me, form.get("days")), "Saved.")


@router.post("/classes/{item_id}/videos/new")
def class_new_video(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "videos", lambda item: classes_svc.new_video(
        db, item, me, form.get("title"), form.get("url")), "Video added at the end.")


@router.post("/classes/{item_id}/videos/copy")
def class_copy_video(request: Request, item_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    source = int_or_none(form.get("from_class"))
    try:
        item = classes_svc.get_class(db, item_id)
    except LookupError:
        raise not_found("class")
    return run(request, db, f"/classes/{item_id}?tab=videos" + (f"&from_class={source}" if source else ""),
               lambda: classes_svc.copy_video(db, item, me, int_or_none(form.get("video_id")) or 0),
               "Copied. The copy is its own video, at the end.")


@router.post("/classes/{item_id}/videos/{video_id}/move")
def class_move_video(request: Request, item_id: int, video_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: classes_svc.move_video(db, item, video_id, form.get("direction") or "", me))


@router.post("/classes/{item_id}/videos/{video_id}/remove")
def class_remove_video(request: Request, item_id: int, video_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "videos", lambda item: classes_svc.remove_video(db, item, video_id, me),
                         "Video removed from here. The video itself is kept.")


@router.post("/classes/{item_id}/videos/{video_id}/rename")
def class_rename_video(request: Request, item_id: int, video_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: classes_svc.rename_video(db, item, video_id, form.get("title") or "", me),
                         "Video title saved.")


@router.post("/classes/{item_id}/pricing")
def class_set_price(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require("price.update")), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "pricing", lambda item: classes_svc.set_price(db, item, me, form),
                         "Price saved. The old price is kept in the history.")


# ---------- albums, galleries, collections, projects ----------

def _ctype(kind: str) -> items.CollectionType:
    return items.COLLECTION_TYPES[kind]


def _collection_list(request, db, me, kinds: tuple[str, ...], title: str, path: str, q: str, status: str, kind: str, p,
                     without_free: bool = False, latest_only: bool = False):
    stmt = (select(Item, Collection).join(Collection, Collection.item_id == Item.id)
            .where(Item.deleted_at.is_(None), Collection.kind.in_((kind,) if kind in kinds else kinds)))
    free_count = 0
    if "category" in kinds:  # art form pages are under Art forms
        from app.artforms import art_form_page_ids
        stmt = stmt.where(Item.id.not_in(art_form_page_ids(db) or [0]))
    if without_free:  # Music: free albums are listed only under Free
        free_ids = [a.id for a in items.free_albums(db, None)]
        free_count = len(free_ids)
        stmt = stmt.where(Item.id.not_in(free_ids or [0]))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if status:
        stmt = stmt.where(Item.status == status)
    if latest_only:  # albums ticked "Show in Latest" (the rows carry no Latest tag)
        stmt = stmt.where(Item.id.in_(select(Latest.item_id)))
    paged = paginate(db, stmt.order_by(Item.updated_at.desc(), Item.id.desc()), p, scalars=False)
    ids = [i.id for i, _ in paged.rows] or [0]
    from app.models import Membership
    counts = dict(db.execute(select(Membership.collection_item_id, func.count())
                             .where(Membership.collection_item_id.in_(ids)).group_by(Membership.collection_item_id)).all())
    return page(request, "collections_list.html", me=me, paged=paged, counts=counts, q=q, status=status,
                kind=kind, kinds=kinds, title=title, path=path, types=items.COLLECTION_TYPES, free_count=free_count,
                latest=latest_only, latest_filter="album" in kinds,
                summaries=pricing.price_summaries(db, [i.id for i, c in paged.rows
                                                      if items.COLLECTION_TYPES[c.kind].priced]))


@router.get("/music", response_class=HTMLResponse)
def music_list(request: Request, q: str = "", status: str = "", p: str = "1", latest: str = "",
               me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_list(request, db, me, ("album",), "Music", "/music", q, status, "album", p, without_free=True,
                            latest_only=latest == "1")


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


@router.get("/collections", response_class=HTMLResponse)
def collections_list(request: Request, q: str = "", status: str = "", kind: str = "", p: str = "1",
                     me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_list(request, db, me, ("project", "collection", "category", "playlist"),
                            "Collections and projects", "/collections", q, status, kind, p)


def _new_form(request, me, db, kind, values=None):
    ctype = _ctype(kind)
    if not ctype.can_create:
        raise HTTPException(status_code=400, detail="These are made by customers, not in the admin.")
    from app.models import DimCategory
    taken = select(Collection.category_id).where(Collection.category_id.is_not(None))
    free_forms = list(db.execute(select(DimCategory).where(DimCategory.domain != "dance",
                                                           DimCategory.id.not_in(taken))
                                 .order_by(DimCategory.domain, DimCategory.label)).scalars()) if kind == "category" else []
    return page(request, "collection_new.html", me=me, ctype=ctype, free_forms=free_forms, values=values or {})


def _create(request, db, me, kind, form):
    ctype = _ctype(kind)
    try:
        item = items.create_collection(db, me, kind, form.get("title") or "", int_or_none(form.get("category_id")))
        if kind == "album":
            _tick_latest(db, me, item, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return _new_form(request, me, db, kind, typed(form))
    flash(request, f"The {ctype.label.lower()} has been created as Not live. Publish it when it is ready.")
    return redirect(f"{ctype.path}/{item.id}")


@router.get("/music/new", response_class=HTMLResponse)
def music_new_form(request: Request, me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _new_form(request, me, db, "album")


@router.post("/music/new")
def music_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    return _create(request, db, me, "album", form)


@router.get("/collections/new", response_class=HTMLResponse)
def collection_new_form(request: Request, kind: str = "collection", me: Account = Depends(require(EDIT)),
                        db: Session = Depends(get_db)):
    if kind not in ("project", "collection", "category"):
        kind = "collection"
    return _new_form(request, me, db, kind)


@router.post("/collections/new")
def collection_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                   db: Session = Depends(get_db)):
    kind = form.get("kind") if form.get("kind") in ("project", "collection", "category") else "collection"
    return _create(request, db, me, kind, form)


@router.get("/playlists", response_class=HTMLResponse)
def playlists_list(request: Request, q: str = "", status: str = "", p: str = "1",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_list(request, db, me, ("video_playlist",), "Free video playlists", "/playlists", q, status,
                            "video_playlist", p)


@router.get("/playlists/new", response_class=HTMLResponse)
def playlist_new_form(request: Request, area: str = "", me: Account = Depends(require(EDIT)),
                      db: Session = Depends(get_db)):
    return page(request, "collection_new.html", me=me, ctype=_ctype("video_playlist"), free_forms=[],
                sections=classes_svc.areas(db), area=area, values={})


@router.post("/playlists/new")
def playlist_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    try:
        item = items.create_collection(db, me, "video_playlist", form.get("title") or "",
                                       area_id=int_or_none(form.get("area_id")))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        chosen = db.get(classes_svc.DimClassArea, int_or_none(form.get("area_id")) or 0)
        return page(request, "collection_new.html", me=me, ctype=_ctype("video_playlist"), free_forms=[],
                    sections=classes_svc.areas(db), area=chosen.code if chosen else "", values=typed(form))
    flash(request, "The playlist has been created as Not live. Add its YouTube videos, then publish it.")
    return redirect(f"/playlists/{item.id}?tab=members")


def _playlist(db: Session, item_id: int) -> Item:
    item = _item_or_404(db, item_id)
    if items.collection_kind(db, item.id) != "video_playlist":
        raise not_found("playlist")
    return item


def _free_back(db: Session, item: Item) -> str:
    area = db.get(classes_svc.DimClassArea, db.get(Collection, item.id).area_id or 0)
    return f"/free/{area.code}" if area else "/free"


@router.post("/playlists/{item_id}/remove")
def playlist_remove(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _playlist(db, item_id)
    return run(request, db, f"/playlists/{item_id}?tab=details", lambda: items.archive(db, item, me),
               "Removed from the site. It is kept, with its videos, under Free > Removed, and can be brought "
               "back by publishing it again.")


@router.post("/playlists/{item_id}/delete")
def playlist_delete(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _playlist(db, item_id)
    title, back = item.title, go_back(request, _free_back(db, item))
    try:
        items.delete_item(db, item, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/playlists/{item_id}?tab=details")
    flash(request, f"“{title}” has been deleted. Its videos are kept.")
    return redirect(back)


@router.get("/playlists/{item_id}", response_class=HTMLResponse)
def playlist_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                    me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_detail(request, db, me, item_id, ("video_playlist",), tab, q)


def _collection_detail(request, db, me, item_id, kinds, tab, q):
    try:
        item = items.get_item(db, item_id, "collection")
    except LookupError:
        raise not_found("item")
    collection = db.get(Collection, item.id)
    if collection is None or collection.kind not in kinds:
        raise not_found("item")
    ctype = _ctype(collection.kind)
    tab = tab if tab in ctype.tabs else "details"
    ctx = tab_context(db, item, tab, q)
    if tab == "members" and collection.kind in galleries.KINDS:
        ctx.update(members=items.members(db, item.id), picture_url=galleries.picture_url,
                   youtube_thumb=galleries.youtube_thumb, typed=request.session.pop("gallery_typed", {}))
    elif tab == "members":
        ctx.update(members=items.members(db, item.id), addable=items.addable(db, item.id, ctype.member_types, q),
                   member_q=q)
    if tab == "details":
        ctx["description"] = items.description_text(db, item.id)
        if collection.kind in ("album", "video_playlist"):
            ctx["delete_blockers"] = items.delete_blockers(db, item.id)
    if collection.kind == "album":
        ctx["free_album"] = any(a.id == item.id for a in items.free_albums(db, None))
        ctx["latest_state"] = latest.state(db, item)
    if tab == "videos":
        ctx["album_videos"] = items.album_videos(db, item.id)
    checks = []
    if ctype.priced:
        checks = [classes_svc.Check("Has a price", pricing.has_price(db, item.id), True, "Set it on the Pricing tab."),
                  classes_svc.Check("Has tracks", bool(items.members(db, item.id)), True, "Add them on the Tracks tab.")]
    owner = db.get(Account, item.created_by) if collection.kind == "playlist" and item.created_by else None
    if collection.kind == "video_playlist":
        ctx["sections"] = classes_svc.areas(db, active_only=False)
        ctx["area"] = db.get(classes_svc.DimClassArea, collection.area_id) if collection.area_id else None
    return page(request, "collection_detail.html", me=me, item=item, collection=collection, ctype=ctype, tab=tab,
                base=f"{ctype.path}/{item.id}", schedule_fields=SCHEDULE_FIELDS,
                schedule_values=values_from(collection, SCHEDULE_FIELDS), checks=checks, owner=owner,
                read_only=collection.kind == "playlist", **publish_context(db, item), **ctx)


@router.get("/music/{item_id:int}", response_class=HTMLResponse)
def music_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return _collection_detail(request, db, me, item_id, ("album",), tab, q)


def _album_action(request: Request, db: Session, item_id: int, tab: str, fn, ok=None):
    item = _item_or_404(db, item_id)
    if items.collection_kind(db, item.id) != "album":
        raise not_found("album")
    return run(request, db, f"/music/{item_id}?tab={tab}", lambda: fn(item), ok)


@router.post("/music/{item_id}/videos/add")
def album_video_add(request: Request, item_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _album_action(request, db, item_id, "videos", lambda item: items.add_album_video(
        db, item, me, form.get("title"), form.get("url")), "Video added.")


@router.post("/music/{item_id}/videos/{video_id}/move")
def album_video_move(request: Request, item_id: int, video_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _album_action(request, db, item_id, "videos", lambda item: items.move_album_video(
        db, item, me, video_id, form.get("direction") or ""))


@router.post("/music/{item_id}/videos/{video_id}/remove")
def album_video_remove(request: Request, item_id: int, video_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _album_action(request, db, item_id, "videos", lambda item: items.remove_album_video(
        db, item, me, video_id), "Video removed from this album. The video itself is kept in the library.")


@router.post("/music/{item_id}/remove")
def album_remove(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    return _album_action(request, db, item_id, "details", lambda item: items.archive(db, item, me),
                         "Removed from the site. It is kept, with its history, and can be brought back by "
                         "publishing it again.")


@router.post("/music/{item_id}/delete")
def album_delete(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    if items.collection_kind(db, item.id) != "album":
        raise not_found("album")
    title = item.title
    back = go_back(request, "/free/albums" if any(a.id == item.id for a in items.free_albums(db, None)) else "/music")
    try:
        items.delete_item(db, item, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/music/{item_id}?tab=details")
    flash(request, f"“{title}” has been deleted. Its tracks are kept.")
    return redirect(back)


@router.get("/collections/{item_id}", response_class=HTMLResponse)
def collection_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                      me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    from app.artforms import art_form_of_page
    art_form = art_form_of_page(db, item_id)
    if art_form is not None:
        return redirect(f"/art-forms/{art_form.id}?tab={tab if tab in ('images', 'history') else 'details'}")
    return _collection_detail(request, db, me, item_id, ("project", "collection", "category", "playlist"), tab, q)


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
                **publish_context(db, item), **tab_context(db, item, tab, q))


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


# ---------- articles and pages ----------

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


# ---------- media library ----------

@router.get("/media", response_class=HTMLResponse)
def media_list(request: Request, q: str = "", type: str = "", source: str = "", status: str = "", unused: str = "",
               p: str = "1", me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    paged = paginate(db, catalogue.media_query(q, type, source, status, unused == "1"), p, scalars=False)
    return page(request, "media_list.html", me=me, paged=paged, q=q, type=type, source=source, status=status,
                unused=unused == "1", uses=catalogue.use_counts(db, [i.id for i, _ in paged.rows]))


@router.get("/media/new", response_class=HTMLResponse)
def media_new_form(request: Request, me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    fields = catalogue.media_fields(db)
    return page(request, "media_new.html", me=me, fields=fields, values={})


@router.post("/media/new")
def media_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
              db: Session = Depends(get_db)):
    try:
        item = catalogue.create_media(db, me, form.get("title") or "", parse(catalogue.media_fields(db), form))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return page(request, "media_new.html", me=me, fields=catalogue.media_fields(db), values=typed(form))
    flash(request, "Added to the library as Not live. Publish it when it is ready.")
    return redirect(f"/media/{item.id}")


@router.post("/media/upload")
def media_upload(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    try:
        item = catalogue.upload_photo(db, me, form.get("title") or "", form.get("upload") or "", form.get("alt_text") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return page(request, "media_new.html", me=me, fields=catalogue.media_fields(db), values=typed(form))
    flash(request, "Photo added to the library as Not live. Publish it when it is ready.")
    return redirect(f"/media/{item.id}")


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


def money_or_none(value) -> Decimal | None:
    return pricing.money_input(value, "amount", required=False)
