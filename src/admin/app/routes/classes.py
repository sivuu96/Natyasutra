"""Classes, workshops and webinars: the lists, the free pages, adding a class and its tabs
(details, videos, audio, price)."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import content, items, latest, people
from app import latest as latest_svc  # _class_list has a parameter named latest
from app import classes as classes_svc
from app.content import ValidationError
from app.db import get_db
from app.forms import values_from
from app.models import Account, Collection
from app.web import (
    FormData, demand, flash, go_back, int_or_none, not_found, page, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, PUBLISH, SCHEDULE_FIELDS, VIEW, _tick_latest, publish_context, tab_context, typed,
)

router = APIRouter()


# ---------- classes ----------

CLASS_TABS = ("details", "videos", "audio", "pricing", "images", "people", "categories", "more", "sales", "reviews", "history")


@router.get("/content")
def content_redirect():
    return redirect("/classes")


def _class_list(request: Request, db: Session, me: Account, *, heading: str, lead: str, base: str,
                area=None, formats: tuple[str, ...] | None = None, workshops: bool = False, q: str = "",
                status: str = "", attention: str = "", category: str = "", teacher: str = "", free: str = "",
                section: str = "", mode: str = "", when: str = "", type: str = "", p: str = "1", latest: str = "",
                paid_only: bool = False):
    """One list page: a class section, Workshops, or all classes. paid_only: a section's list leaves its free
    ones to Free (review, 2026-12-12)."""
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
                                    latest_only=latest == "1" and area is not None and area.code == latest_svc.AREA,
                                    with_bundles=not workshops, paid_only=paid_only)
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
                                 else classes_svc.count_attention(db, area_id, formats, with_bundles=not workshops,
                                                                  paid_only=paid_only)),
                category=category, teacher=teacher, free=free == "1", section=section, mode=mode, when=when,
                latest=latest == "1", latest_filter=area is not None and area.code == latest_svc.AREA,
                type=type, sections=classes_svc.areas(db), category_groups=groups,
                totals=_tab_totals(db, area_id, formats, len(rows), attention == "1", status, not workshops, paid_only),
                teachers=people.teachers(db, area_id or None), new_link=new_link,
                new_label="Add a workshop" if workshops else f"Add a {noun}",
                empty_text=("No workshops match. Try a different search, or add one." if workshops else
                            f"No {nouns} match. Try a different search, or add a new {noun}."))


def _tab_totals(db: Session, area_id, formats, shown: int, attention: bool, status: str,
                with_bundles: bool = False, paid_only: bool = False) -> dict:
    """The counts on the All and Removed tabs. The tab being looked at counts what the filters show;
    the other counts everything it would hold."""
    totals = classes_svc.count_by_status(db, area_id, formats, with_bundles, paid_only)
    if not attention:
        totals["removed" if status == "archived" else "deleted" if status == "deleted" else "all"] = shown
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
                       formats=("class",), paid_only=True,
                       lead=f"Each {area.item_noun} has its details, videos, prices, images and people. Open a "
                            f"{area.item_noun} to work on it. Workshops and webinars are under Workshops; free "
                            f"ones are under Free.",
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
        albums = items.music_albums(db, removed)
        return page(request, "free.html", me=me, sections=sections, tab=None, albums=albums, removed=removed,
                    album_urls=items.item_urls(db, albums), removed_count=len(items.music_albums(db, True)),
                    album_facts=items.album_facts(db, [a.id for a in albums]))
    current = next(a for a in sections if a.code == tab)
    playlists = items.free_playlists(db, current.id, removed)
    others = classes_svc.list_classes(db, "archived" if removed else "", area_id=current.id, free_only=True)
    removed_count = (len(items.free_playlists(db, current.id, True))
                     + len(classes_svc.list_classes(db, "archived", area_id=current.id, free_only=True)))
    # one list, as the old site's videos were: playlists and free series side by side (review, 2026-12-12)
    rows = ([{"item": pl, "type": "Free video playlist", "teacher": None, "count": n,
              "url": f"/playlists/{pl.id}?tab=members"} for pl, n in playlists]
            + [{"item": r.item, "type": current.item_noun.capitalize() if r.collection.format == "class"
                else classes_svc.FORMAT_LABELS.get(r.collection.format, r.collection.format),
                "teacher": r.teacher, "count": r.video_count, "url": f"/classes/{r.item.id}"} for r in others])
    rows.sort(key=lambda r: (r["item"].status != "published", r["item"].title.lower()))
    return page(request, "free.html", me=me, sections=sections, tab=current, rows=rows,
                albums=[], album_urls={}, removed=removed, removed_count=removed_count)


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
        deleted = classes_svc.deleted_class(db, item_id)
        if deleted is None:
            raise not_found("class")
        return _deleted_class_page(request, db, me, deleted, tab)
    tab = tab if tab in CLASS_TABS else "details"
    extra = tab_context(db, detail["item"], tab, q, request.query_params)
    if tab == "videos":
        source = int_or_none(from_class)
        extra["other_classes"] = classes_svc.other_classes(db, item_id)
        extra["from_class"] = next((c for c in extra["other_classes"] if c.id == source), None)
        extra["from_videos"] = classes_svc.live_videos(db, source) if extra["from_class"] else []
    if tab == "history":
        extra["history"] = content.recent_changes(db, limit=60, item_id=item_id)
    if tab == "more":
        extra["delete_blockers"] = items.delete_blockers(db, item_id)
        if detail["collection"].format == "class" and detail["item"].status != "archived":
            from app import bundles
            from app.sales import now as sales_now
            extra["part_choices"] = bundles.part_choices(db, detail["item"])
            extra["left_out"] = bundles.left_out(db, detail["item"], extra["part_choices"])
            extra["moving_discounts"] = bundles.running_discounts(db, detail["item"], sales_now())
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


DELETED_TABS = ("details", "sales", "history")


def _deleted_class_page(request: Request, db: Session, me: Account, deleted: dict, tab: str):
    """A deleted class, read-only: what it was, its sales and its history (review, 2026-12-13: its orders
    and buyers are kept, and must be easy to find)."""
    item, coll, area = deleted["item"], deleted["collection"], deleted["area"]
    tab = tab if tab in DELETED_TABS else "details"
    list_base = ("/workshops" if coll.format in classes_svc.EVENT_FORMATS
                 else f"/classes/section/{area.code}" if area else "/classes")
    return page(request, "class_deleted.html", me=me, tab=tab, tabs=DELETED_TABS, base=f"/classes/{item.id}",
                nav_here=list_base, list_url=list_base + "?status=deleted",
                **{**deleted, **tab_context(db, item, tab, "", request.query_params)})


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


@router.post("/classes/{item_id}/categories")
def class_save_categories(request: Request, item_id: int, form: FormData = Depends(posted),
                          me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "categories",
                         lambda item: classes_svc.update_categories(db, item, me, form), "Saved.")


@router.post("/classes/{item_id}/remove")
def class_remove(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    return _class_action(request, db, item_id, "more", lambda item: items.archive(db, item, me),
                         "Removed from the site. It is kept, with its history, and can be brought back "
                         "by publishing it again.")


@router.post("/classes/{item_id}/sell-as-parts")
def class_sell_as_parts(request: Request, item_id: int, form: FormData = Depends(posted),
                        me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    from app import bundles
    demand(request, "price.update")
    try:
        item = classes_svc.get_class(db, item_id)
    except LookupError:
        raise not_found("class")
    try:
        bundle, owners = bundles.sell_as_parts(db, me, item, [int(v) for v in form.getlist("part_id") if v.isdigit()])
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/classes/{item_id}?tab=more")
    flash(request, f"“{bundle.title}” is now sold as a bundle of its parts. {owners} "
                   f"{'person who has' if owners == 1 else 'people who have'} the class got the parts too. "
                   "The class itself is removed from the site and kept.")
    return redirect(f"/collections/{bundle.id}?tab=members")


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
        return redirect(f"/classes/{item_id}?tab=more")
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
