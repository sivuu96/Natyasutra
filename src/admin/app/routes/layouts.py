"""Site > Page layouts (what each page shows, app/layouts.py) and Site > Mudras (app/mudras.py).

Registered before the settings routes, whose POST /site/{what}/{row_id} would otherwise take these addresses.
Looking needs programme.view; changing a layout needs composer.manage; a mudra's words programme.update and
publishing it programme.publish.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import fill_rules as rules
from app import layouts as svc
from app import mudras, publishing, site_preview
from app.db import get_db
from app.forms import values_from
from app.models import Account
from app.content import ValidationError
from app.web import FormData, flash, not_found, page, posted, redirect, require, run

router = APIRouter()
VIEW, MANAGE = "programme.view", "composer.manage"


def _template(db: Session, template_id: int):
    try:
        return svc.get_template(db, template_id)
    except LookupError:
        raise not_found("page layout")


def _placement(db: Session, template_id: int, placement_id: int):
    t = _template(db, template_id)
    try:
        return t, svc.get_placement(db, t, placement_id)
    except LookupError:
        raise not_found("block on this page")


def _slot(db: Session, template_id: int, placement_id: int, slot_id: int):
    t, p = _placement(db, template_id, placement_id)
    try:
        return t, p, svc.get_slot(db, p, slot_id)
    except LookupError:
        raise not_found("slot")


# ---------- page layouts ----------

@router.get("/site/layouts", response_class=HTMLResponse)
def layouts_list(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return page(request, "layouts.html", me=me, **svc.templates(db))


@router.get("/site/layouts/{template_id}", response_class=HTMLResponse)
def layout_detail(request: Request, template_id: int, me: Account = Depends(require(VIEW)),
                  db: Session = Depends(get_db)):
    t = _template(db, template_id)
    return page(request, "layout.html", me=me, t=t, address=svc.address(db, t), **svc.template_view(db, t))


@router.get("/site/layouts/{template_id}/preview", response_class=HTMLResponse)
def layout_preview(request: Request, template_id: int, path: str = "", me: Account = Depends(require(VIEW)),
                   db: Session = Depends(get_db)):
    """What the site builds for one page of this layout, from GET /api/compose (step 2's site API)."""
    t = _template(db, template_id)
    path = path.strip() or site_preview.example_path(t.subject, svc.fixed_path(db, t)) or ""
    answer = site_preview.compose(path) if path.startswith("/") else None
    blocks = site_preview.outline(answer.data) if answer and answer.ok else []
    other = answer.data["page"]["template"] if answer and answer.ok else None
    return page(request, "layout_preview.html", me=me, t=t, path=path, answer=answer, blocks=blocks,
                other_template=other if other and other != t.code else None,
                website=site_preview.website_url(path) if path.startswith("/") else None)


@router.post("/site/layouts/{template_id}/switch")
def layout_switch(request: Request, template_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t = _template(db, template_id)
    return run(request, db, f"/site/layouts/{t.id}", lambda: svc.toggle_template(db, me, t), lambda msg: msg)


@router.post("/site/layouts/{template_id}/placements")
def placement_add(request: Request, template_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t = _template(db, template_id)
    try:
        added = svc.add_placement(db, me, t, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/site/layouts/{t.id}")
    flash(request, "Block added. Now fill its slots.")
    return redirect(f"/site/layouts/{t.id}/placements/{added.id}")


@router.get("/site/layouts/{template_id}/placements/{placement_id}", response_class=HTMLResponse)
def placement_detail(request: Request, template_id: int, placement_id: int, find: int | None = None, q: str = "",
                     me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    t, p = _placement(db, template_id, placement_id)
    view = svc.placement_view(db, t, p)
    fields = svc.placement_fields(db, p.block_id)
    values = values_from(p, fields)
    values["variant_id"] = str(p.variant_id) if p.variant_id else ""
    found = []
    if find is not None and q.strip():
        slot = next((f.slot for f in view.fills if f.slot.id == find), None)
        found = svc.candidates(db, slot, q) if slot else []
    slots = {f.slot.id: {"sources": svc.sources_for(f.slot, t.subject),
                         "entity_fields": svc.entity_fields_for(f.slot, t.subject),
                         "subjects": svc.query_subjects_for(f.slot),
                         "pick_kinds": svc.pick_kinds(f.slot),
                         "config": rules._config(f.fill.config) if f.fill else None} for f in view.fills}
    mine = [x for x in svc.problems(db, t) if f"placement {p.id}" in x]
    return page(request, "layout_placement.html", me=me, t=t, v=view, fields=fields, values=values, slots=slots,
                find=find, q=q, found=found, problems=mine, address=svc.address(db, t),
                SOURCE_LABELS=svc.SOURCE_LABELS, SOURCE_HELP=svc.SOURCE_HELP, SORT_LABELS=svc.SORT_LABELS,
                FILTER_LABELS=svc.FILTER_LABELS, FILTER_VALUES=rules.FILTER_VALUES, SUBJECTS=rules.SUBJECTS,
                SUBJECT=rules.SUBJECT, CTA_STYLES=rules.CTA_STYLES)


@router.post("/site/layouts/{template_id}/placements/{placement_id}")
def placement_save(request: Request, template_id: int, placement_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t, p = _placement(db, template_id, placement_id)
    return run(request, db, f"/site/layouts/{t.id}/placements/{p.id}",
               lambda: svc.save_placement(db, me, t, p, form), "Saved.")


@router.post("/site/layouts/{template_id}/placements/{placement_id}/move")
def placement_move(request: Request, template_id: int, placement_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t, p = _placement(db, template_id, placement_id)
    return run(request, db, f"/site/layouts/{t.id}#zone-{p.zone_id}",
               lambda: svc.move_placement(db, me, t, p, form.get("direction") or ""), None)


def _slot_back(t, p, slot) -> str:
    return f"/site/layouts/{t.id}/placements/{p.id}#slot-{slot.id}"


@router.post("/site/layouts/{template_id}/placements/{placement_id}/slots/{slot_id}")
def fill_save(request: Request, template_id: int, placement_id: int, slot_id: int, form: FormData = Depends(posted),
              me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t, p, slot = _slot(db, template_id, placement_id, slot_id)
    return run(request, db, _slot_back(t, p, slot), lambda: svc.save_fill(db, me, t, p, slot, form), lambda m: m)


@router.post("/site/layouts/{template_id}/placements/{placement_id}/slots/{slot_id}/clear")
def fill_clear(request: Request, template_id: int, placement_id: int, slot_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t, p, slot = _slot(db, template_id, placement_id, slot_id)
    return run(request, db, _slot_back(t, p, slot), lambda: svc.clear_fill(db, me, t, p, slot), lambda m: m)


@router.post("/site/layouts/{template_id}/placements/{placement_id}/slots/{slot_id}/picks")
def pick_add(request: Request, template_id: int, placement_id: int, slot_id: int, form: FormData = Depends(posted),
             me: Account = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    t, p, slot = _slot(db, template_id, placement_id, slot_id)
    return run(request, db, _slot_back(t, p, slot), lambda: svc.add_pick(db, me, t, p, slot, form), lambda m: m)


@router.post("/site/layouts/{template_id}/placements/{placement_id}/slots/{slot_id}/picks/{pick_id}/remove")
def pick_remove(request: Request, template_id: int, placement_id: int, slot_id: int, pick_id: int,
                form: FormData = Depends(posted), me: Account = Depends(require(MANAGE)),
                db: Session = Depends(get_db)):
    t, p, slot = _slot(db, template_id, placement_id, slot_id)
    return run(request, db, _slot_back(t, p, slot), lambda: svc.remove_pick(db, me, t, p, slot, pick_id),
               lambda m: m)


@router.post("/site/layouts/{template_id}/placements/{placement_id}/slots/{slot_id}/picks/{pick_id}/move")
def pick_move(request: Request, template_id: int, placement_id: int, slot_id: int, pick_id: int,
              form: FormData = Depends(posted), me: Account = Depends(require(MANAGE)),
              db: Session = Depends(get_db)):
    t, p, slot = _slot(db, template_id, placement_id, slot_id)
    return run(request, db, _slot_back(t, p, slot),
               lambda: svc.move_pick(db, me, t, p, slot, pick_id, form.get("direction") or ""), None)


# ---------- mudras ----------

@router.get("/site/mudras", response_class=HTMLResponse)
def mudras_list(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    return page(request, "mudras.html", me=me, groups=mudras.groups(db), counts=mudras.counts(db),
                india_now=publishing.india_now())


@router.post("/site/mudras/publish-ready")
def mudras_publish_ready(request: Request, form: FormData = Depends(posted),
                         me: Account = Depends(require("programme.publish")), db: Session = Depends(get_db)):
    return run(request, db, "/site/mudras", lambda: mudras.publish_ready(db, me), lambda m: m)


def _mudra(db: Session, item_id: int):
    try:
        return mudras.get(db, item_id)
    except LookupError:
        raise not_found("mudra")


@router.post("/site/mudras/{item_id}")
def mudra_save(request: Request, item_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("programme.update")), db: Session = Depends(get_db)):
    item, mudra = _mudra(db, item_id)
    return run(request, db, f"/site/mudras#mudra-{item.id}", lambda: mudras.save(db, me, item, mudra, form),
               lambda m: m)


@router.post("/site/mudras/{item_id}/publish")
def mudra_publish(request: Request, item_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("programme.publish")), db: Session = Depends(get_db)):
    item, mudra = _mudra(db, item_id)
    return run(request, db, f"/site/mudras#mudra-{item.id}", lambda: mudras.publish(db, me, item, mudra, form),
               lambda m: m)
