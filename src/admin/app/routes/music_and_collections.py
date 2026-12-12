"""Music albums, collections, projects and free video playlists: the lists, adding one, and its page."""

from __future__ import annotations


from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import bundles, galleries, items, latest, pricing
from app import classes as classes_svc
from app.content import ValidationError
from app.db import get_db
from app.forms import values_from
from app.models import Account, Collection, Item, Latest
from app.web import (
    FormData, flash, go_back, int_or_none, not_found, page, paginate, posted, redirect, require, run,
)
from app.routes.item_tabs import (
    EDIT, PUBLISH, SCHEDULE_FIELDS, VIEW, _ctype, _item_or_404, _tick_latest, publish_context, tab_context,
    typed,
)

router = APIRouter()


# ---------- albums, galleries, collections, projects ----------

def _collection_list(request, db, me, kinds: tuple[str, ...], title: str, path: str, q: str, status: str, kind: str, p):
    stmt = (select(Item, Collection).join(Collection, Collection.item_id == Item.id)
            .where(Item.deleted_at.is_(None), Collection.kind.in_((kind,) if kind in kinds else kinds)))
    if "category" in kinds:  # art form and programme pages are under Art forms and Programmes
        from app.artforms import page_ids
        stmt = stmt.where(Item.id.not_in(page_ids(db) or [0]))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if status:
        stmt = stmt.where(Item.status == status)
    paged = paginate(db, stmt.order_by(Item.updated_at.desc(), Item.id.desc()), p, scalars=False)
    ids = [i.id for i, _ in paged.rows] or [0]
    from app.models import Membership
    counts = dict(db.execute(select(Membership.collection_item_id, func.count())
                             .join(Item, Item.id == Membership.item_id)  # deleted ones are not counted
                             .where(Membership.collection_item_id.in_(ids), Item.deleted_at.is_(None))
                             .group_by(Membership.collection_item_id)).all())
    return page(request, "collections_list.html", me=me, paged=paged, counts=counts, q=q, status=status,
                kind=kind, kinds=kinds, title=title, path=path, types=items.COLLECTION_TYPES,
                summaries=pricing.price_summaries(db, [i.id for i, c in paged.rows
                                                      if items.COLLECTION_TYPES[c.kind].priced
                                                      or items.COLLECTION_TYPES[c.kind].bundle]))


@router.get("/music", response_class=HTMLResponse)
def music_list(request: Request, me: Account = Depends(require(VIEW))):
    """Albums are listed under Free > Music albums (twelfth review, 2026-12-12)."""
    return redirect("/free/albums")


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
    return run(request, db, f"/playlists/{item_id}?tab=more", lambda: items.archive(db, item, me),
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
        return redirect(f"/playlists/{item_id}?tab=more")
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
    if collection.kind == "album" and tab == "sales" and not items.ever_sold(db, item.id):
        tab = "details"
    ctx = tab_context(db, item, tab, q, request.query_params)
    if tab == "members" and collection.kind in galleries.KINDS:
        ctx.update(members=items.members(db, item.id), picture_url=galleries.picture_url,
                   youtube_thumb=galleries.youtube_thumb, typed=request.session.pop("gallery_typed", {}))
    elif tab == "members":
        own_section = bundles.section(db, item.id) if ctype.bundle else None
        ctx.update(members=items.members(db, item.id),
                   addable=items.addable(db, item.id, ctype.member_types, q, member_kinds=ctype.member_kinds,
                                         area_id=own_section.id if own_section else None),
                   member_q=q, addable_section=own_section)
        if ctype.bundle:
            ids = [member.id for _, member, _ in ctx["members"]]
            ctx.update(bundle_total=bundles.total(db, item.id), bundle_problems=bundles.problems(db, item.id),
                       bundle_priced=pricing.fresh_price(db, item.id) is not None, is_live=bundles.is_live,
                       class_prices=pricing.price_summaries(db, ids))
    if tab == "details":
        ctx["description"] = items.description_text(db, item.id)
        if collection.kind == "project" or (collection.kind == "collection"
                                            and pricing.fresh_price(db, item.id) is None):
            # a priced bundle is sold as its classes: it has no reading pages of its own (review 2026-12-12)
            from app import pages as pages_svc
            ctx["top_pages"] = pages_svc.pages_of_collection(db, item.id)
    if tab == "more" and collection.kind in ("album", "video_playlist"):
        ctx["delete_blockers"] = items.delete_blockers(db, item.id)
    tabs = ctype.tabs
    if collection.kind == "album":
        ctx.update(free_album=True, nav_here="/free/albums")  # albums are all under Free (twelfth review)
        if not items.ever_sold(db, item.id):  # a Sales tab only where there were sales (twelfth review)
            tabs = [t for t in tabs if t != "sales"]
    if tab == "videos":
        ctx["album_videos"] = items.album_videos(db, item.id)
    checks = []
    if ctype.priced:
        checks = [classes_svc.Check("Has a price", pricing.has_price(db, item.id), True, "Set it on the Pricing tab."),
                  classes_svc.Check("Has tracks", bool(items.members(db, item.id)), True, "Add them on the Tracks tab.")]
    elif ctype.bundle and pricing.fresh_price(db, item.id) is not None:
        found = bundles.problems(db, item.id)
        checks = [classes_svc.Check("Parts add up to 100%", not found, True,
                                    " ".join(found) + " Set them on the Classes tab." if found else "")]
    if ctype.bundle and pricing.fresh_price(db, item.id) is not None:
        # a bundle is listed with its classes: its page belongs to their section (review, 2026-12-12)
        section = bundles.section(db, item.id)
        ctx.update(is_bundle=True, bundle_section=section,
                   nav_here=f"/classes/section/{section.code}" if section else "/classes")
    owner = db.get(Account, item.created_by) if collection.kind == "playlist" and item.created_by else None
    if collection.kind == "video_playlist":
        ctx["sections"] = classes_svc.areas(db, active_only=False)
        ctx["area"] = db.get(classes_svc.DimClassArea, collection.area_id) if collection.area_id else None
    return page(request, "collection_detail.html", me=me, item=item, collection=collection, ctype=ctype, tab=tab, tabs=tabs,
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
    return _album_action(request, db, item_id, "more", lambda item: items.archive(db, item, me),
                         "Removed from the site. It is kept, with its history, and can be brought back by "
                         "publishing it again.")


@router.post("/music/{item_id}/delete")
def album_delete(request: Request, item_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require(PUBLISH)), db: Session = Depends(get_db)):
    item = _item_or_404(db, item_id)
    if items.collection_kind(db, item.id) != "album":
        raise not_found("album")
    title = item.title
    back = go_back(request, "/free/albums")
    try:
        items.delete_item(db, item, me)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/music/{item_id}?tab=more")
    flash(request, f"“{title}” has been deleted. Its tracks are kept.")
    return redirect(back)


@router.get("/collections/{item_id}", response_class=HTMLResponse)
def collection_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                      me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    from app.artforms import art_form_of_page, programme_of_page
    art_form = art_form_of_page(db, item_id)
    if art_form is not None:
        return redirect(f"/art-forms/{art_form.id}?tab={tab if tab in ('images', 'history') else 'details'}")
    level = programme_of_page(db, item_id)
    if level is not None:
        return redirect(f"/programmes/{level.id}?tab={tab if tab in ('images', 'history') else 'details'}")
    return _collection_detail(request, db, me, item_id, ("project", "collection", "category", "playlist"), tab, q)
