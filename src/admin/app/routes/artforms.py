"""Art forms and programmes (app/artforms.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import artforms as svc
from app import items, people, publishing
from app.content import ValidationError
from app.db import get_db
from app.models import Account
from app.routes.item_tabs import publish_context, tab_context
from app.web import FormData, flash, int_or_none, not_found, page, posted, redirect, require, run

router = APIRouter()
VIEW, EDIT = "programme.view", "programme.update"
ART_FORM_TABS = {"details": "Details and page text", "images": "Pictures", "classes": "Live classes",
                 "gurus": "Artists", "quotes": "Quotes", "history": "History"}


def _safe_back(raw: str | None) -> str | None:
    raw = (raw or "").strip()
    return raw if raw.startswith("/") and not raw.startswith("//") else None


# ---------- art forms ----------

@router.get("/art-forms", response_class=HTMLResponse)
def art_forms_list(request: Request, hidden: str = "", me: Account = Depends(require(VIEW)),
                   db: Session = Depends(get_db)):
    root = svc.dance_root(db)
    return page(request, "art_forms.html", me=me, rows=svc.art_forms(db, hidden == "1"), hidden=hidden == "1",
                hidden_count=svc.hidden_count(db, svc.DimCategory),
                overview=svc.page_of(db, root.id) if root else None)


@router.post("/art-forms/new")
def art_form_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                 db: Session = Depends(get_db)):
    back = _safe_back(form.get("back"))
    try:
        category = svc.create_art_form(db, me, form.get("name") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(back or "/art-forms")
    if back:
        flash(request, f"{category.label} has been added. You can choose it now. Its page is Not live: "
                       f"fill it in under Art forms when you are ready.")
        return redirect(back)
    flash(request, f"{category.label} has been added, and can be chosen for classes now. Its page is Not live: "
                   f"add its text and pictures, then publish it.")
    return redirect(f"/art-forms/{category.id}")


@router.get("/art-forms/{category_id}", response_class=HTMLResponse)
def art_form_detail(request: Request, category_id: int, tab: str = "details", q: str = "",
                    me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        category = svc.get_art_form(db, category_id)
    except LookupError:
        raise not_found("art form")
    tab = tab if tab in ART_FORM_TABS else "details"
    page_item = svc.page_of(db, category.id)
    ctx: dict = {}
    if page_item is not None:
        ctx.update(publish_context(db, page_item))
        if tab in ("images", "history"):
            ctx.update(tab_context(db, page_item, tab, q))
        if tab == "details":
            ctx.update(description=items.description_text(db, page_item.id),
                       tags=items.tags_text(db, page_item.id), share=items.share_picture(db, page_item.id))
    if tab == "classes":
        f = {"q": request.query_params.get("q", ""), "type": request.query_params.get("type", ""),
             "programme": request.query_params.get("programme", "")}
        ctx.update(class_filters=f, programme_choices=svc.programmes(db),
                   classes=svc.classes_of(db, category.id, f["q"], f["type"], int_or_none(f["programme"])),
                   any_classes=bool(svc.classes_of(db, category.id)) if any(f.values()) else None)
    if tab == "gurus":
        ctx["gurus"] = svc.gurus_of(db, category.id)
        ctx["GURU_LEVELS"] = people.GURU_LEVELS
        ctx["guru_states"] = {g.id: publishing.of_person(g) for g, _ in ctx["gurus"]}
    if tab == "quotes":  # twelfth review: only the quotes, in a short table; one opened at a time to edit
        gurus = svc.gurus_of(db, category.id)
        shown = svc.shown_quotes(db, category.id)
        quoted = {q.contributor_id for q, _ in shown}
        editing = int_or_none(request.query_params.get("edit"))
        ctx.update(shown_quotes=shown, unquoted=[g for g, _ in gurus if g.id not in quoted], any_gurus=bool(gurus),
                   editing=next(((q, g) for q, g in shown if g.id == editing), None))
    return page(request, "art_form.html", me=me, category=category, item=page_item, tab=tab, tabs=ART_FORM_TABS,
                base=f"/art-forms/{category.id}", **ctx)


def _art_form_action(request, db, category_id, fn, ok, tab: str = ""):
    try:
        category = svc.get_art_form(db, category_id)
    except LookupError:
        raise not_found("art form")
    return run(request, db, f"/art-forms/{category_id}" + (f"?tab={tab}" if tab else ""), lambda: fn(category), ok)


@router.post("/art-forms/{category_id}")
def art_form_save(request: Request, category_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _art_form_action(request, db, category_id, lambda c: svc.save_art_form(db, me, c, form),
                            lambda changed: "Saved." if changed else "Nothing was changed.")


@router.post("/art-forms/{category_id}/quotes/{person_id}")
def art_form_quote(request: Request, category_id: int, person_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    try:
        category = svc.get_art_form(db, category_id)
    except LookupError:
        raise not_found("art form")
    if person_id == 0:  # "Add a quote": the artist is chosen in the form
        person_id = int_or_none(form.get("contributor_id")) or -1
    return run(request, db, f"/art-forms/{category_id}?tab=quotes",
               lambda: svc.save_quote(db, me, category, person_id, form),
               lambda changed: "Quote saved." if changed else "Nothing was changed.")


@router.post("/art-forms/{category_id}/quotes/{person_id}/move")
def art_form_quote_move(request: Request, category_id: int, person_id: int, form: FormData = Depends(posted),
                        me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _art_form_action(request, db, category_id,
                            lambda c: svc.move_quote(db, me, c, person_id, form.get("direction") or ""), None, "quotes")


@router.post("/art-forms/{category_id}/quotes/{person_id}/remove")
def art_form_quote_remove(request: Request, category_id: int, person_id: int, form: FormData = Depends(posted),
                          me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _art_form_action(request, db, category_id,
                            lambda c: svc.save_quote(db, me, c, person_id, {"quote": ""}), "Quote taken off the page.",
                            "quotes")


@router.post("/art-forms/{category_id}/page")
def art_form_make_page(request: Request, category_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    return _art_form_action(request, db, category_id, lambda c: svc.make_page(db, me, c),
                            "Its page has been made, Not live. Add its text and pictures, then publish it.")


# ---------- programmes ----------

@router.get("/programmes", response_class=HTMLResponse)
def programmes_list(request: Request, hidden: str = "", me: Account = Depends(require(VIEW)),
                    db: Session = Depends(get_db)):
    return page(request, "programmes.html", me=me, rows=svc.programmes(db, hidden == "1"), hidden=hidden == "1",
                hidden_count=svc.hidden_count(db, svc.DimLevel))


@router.post("/programmes/new")
def programme_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                  db: Session = Depends(get_db)):
    back = _safe_back(form.get("back"))
    try:
        level = svc.create_programme(db, me, form.get("name") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(back or "/programmes")
    flash(request, f"{level.label} has been added, and can be chosen for classes now.")
    return redirect(back or f"/programmes/{level.id}")


PROGRAMME_TABS = {"details": "Details and page text", "images": "Pictures", "classes": "Live classes",
                  "history": "History"}


@router.get("/programmes/{level_id}", response_class=HTMLResponse)
def programme_detail(request: Request, level_id: int, tab: str = "details", me: Account = Depends(require(VIEW)),
                     db: Session = Depends(get_db)):
    """Laid out as an art form is (twelfth review, 2026-12-12): Details, Pictures, Live classes, History.
    Its pictures and history belong to its page, made here the first time it is opened."""
    try:
        level = svc.get_programme(db, level_id)
    except LookupError:
        raise not_found("programme")
    tab = tab if tab in PROGRAMME_TABS else "details"
    page_item = svc.ensure_programme_page(db, me, level)
    ctx: dict = {}
    if tab in ("images", "history"):
        ctx.update(tab_context(db, page_item, tab))
    if tab == "classes":
        ctx["classes"] = svc.classes_in(db, level.id)
    if tab == "details":
        ctx["tags"] = svc.programme_tags(db, level.id)
    return page(request, "programme.html", me=me, level=level, item=page_item, tab=tab, tabs=PROGRAMME_TABS,
                base=f"/programmes/{level.id}",
                live_count=sum(1 for _, c, _ in svc.classes_in(db, level.id) if c.kind == "programme"), **ctx)


@router.post("/programmes/{level_id}")
def programme_save(request: Request, level_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    try:
        level = svc.get_programme(db, level_id)
    except LookupError:
        raise not_found("programme")
    return run(request, db, f"/programmes/{level_id}", lambda: svc.save_programme(db, me, level, form),
               lambda changed: "Saved." if changed else "Nothing was changed.")


# ---------- music categories (app/musiccats.py) ----------

@router.get("/music/categories", response_class=HTMLResponse)
def music_categories(request: Request, hidden: str = "", me: Account = Depends(require(VIEW)),
                     db: Session = Depends(get_db)):
    from app import musiccats
    return page(request, "music_categories.html", me=me, rows=musiccats.tree(db, hidden == "1"),
                hidden=hidden == "1", hidden_count=musiccats.hidden_count(db), groups=musiccats.groups(db))


@router.post("/music/categories/new")
def music_category_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require(EDIT)),
                       db: Session = Depends(get_db)):
    from app import musiccats
    try:
        category = musiccats.create(db, me, form.get("name") or "", form.get("parent_id"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/music/categories")
    flash(request, f"{category.label} has been added, and can be chosen for albums now (on an album's Categories tab).")
    return redirect(f"/music/categories/{category.id}")


@router.get("/music/categories/{category_id}", response_class=HTMLResponse)
def music_category(request: Request, category_id: int, me: Account = Depends(require(VIEW)),
                   db: Session = Depends(get_db)):
    from app import musiccats
    try:
        category = musiccats.get(db, category_id)
    except LookupError:
        raise not_found("music category")
    return page(request, "music_category.html", me=me, category=category,
                parent=musiccats.get(db, category.parent_id) if category.parent_id else None,
                groups=musiccats.groups(db, exclude=category.id), albums=musiccats.albums_in(db, category.id),
                children=musiccats.children_of(db, category.id))


@router.post("/music/categories/{category_id}")
def music_category_save(request: Request, category_id: int, form: FormData = Depends(posted),
                        me: Account = Depends(require(EDIT)), db: Session = Depends(get_db)):
    from app import musiccats
    try:
        category = musiccats.get(db, category_id)
    except LookupError:
        raise not_found("music category")
    return run(request, db, f"/music/categories/{category_id}", lambda: musiccats.save(db, me, category, form),
               lambda changed: "Saved." if changed else "Nothing was changed.")
