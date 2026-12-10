"""Site (page composer) and Settings pages: reference lists, admins and policies, activity and sign-ins."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import composer, customer_sessions, latest, perms, sales, sitepages
from app import settings_svc as svc
from app.content import ValidationError
from app.db import get_db
from app.fmt import HEAD_STAGES
from app.forms import Field, parse, parse_one, values_from
from app.models import Account, CmsBlock, CmsBlockSlot, CmsCtaStyle, CmsZone
from app.web import FormData, can, flash, int_or_none, not_found, page, paginate, posted, redirect, require, run

router = APIRouter()


# ---------- site: page composer ----------

COMPOSER = {
    "zone": (CmsZone, composer.zone_fields),
    "style": (CmsCtaStyle, composer.style_fields),
}


@router.get("/site", response_class=HTMLResponse)
def site_home(request: Request, me: Account = Depends(require("programme.view")), db: Session = Depends(get_db)):
    return page(request, "site.html", me=me, **composer.overview(db))


# ---------- site: pages and their SEO ----------

@router.get("/site/pages", response_class=HTMLResponse)
def site_pages(request: Request, me: Account = Depends(require("programme.view")), db: Session = Depends(get_db)):
    return page(request, "site_pages.html", me=me, pages=sitepages.pages(db))


@router.post("/site/pages/new")
def site_page_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("programme.update")),
                  db: Session = Depends(get_db)):
    try:
        added, _ = sitepages.save(db, me, None, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/site/pages#add")
    flash(request, f"{added.name} has been added. Add its search-engine text below.")
    return redirect(f"/site/pages/{added.id}")


@router.get("/site/pages/{page_id}", response_class=HTMLResponse)
def site_page(request: Request, page_id: int, me: Account = Depends(require("programme.view")),
              db: Session = Depends(get_db)):
    try:
        found = sitepages.get(db, page_id)
    except LookupError:
        raise not_found("page")
    return page(request, "site_page.html", me=me, site_page=found)


@router.post("/site/pages/{page_id}")
def site_page_save(request: Request, page_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("programme.update")), db: Session = Depends(get_db)):
    try:
        found = sitepages.get(db, page_id)
    except LookupError:
        raise not_found("page")
    return run(request, db, f"/site/pages/{page_id}", lambda: sitepages.save(db, me, found, form)[1],
               lambda changed: "Saved." if changed else "Nothing was changed.")


@router.post("/site/pages/{page_id}/delete")
def site_page_delete(request: Request, page_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require("programme.update")), db: Session = Depends(get_db)):
    try:
        found = sitepages.get(db, page_id)
    except LookupError:
        raise not_found("page")
    name = found.name
    sitepages.delete(db, me, found)
    flash(request, f"{name} has been taken off this list. The page itself is not changed.")
    return redirect("/site/pages")


@router.get("/site/blocks/{block_id}", response_class=HTMLResponse)
def site_block(request: Request, block_id: int, me: Account = Depends(require("programme.view")),
               db: Session = Depends(get_db)):
    block = db.get(CmsBlock, block_id)
    if block is None:
        raise not_found("block")
    fields = composer.block_fields(db)
    values = values_from(block, fields)
    values["suited_learning_states"] = [str(s) for s in (block.suited_learning_states or [])]
    return page(request, "site_block.html", me=me, block=block, fields=fields, values=values,
                slot_fields=composer.slot_fields(), **composer.block_parts(db, block.id))


@router.post("/site/blocks/{block_id}")
def site_block_save(request: Request, block_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require("composer.manage")), db: Session = Depends(get_db)):
    block = db.get(CmsBlock, block_id)
    if block is None:
        raise not_found("block")
    return run(request, db, f"/site/blocks/{block_id}",
               lambda: composer.save(db, me, block, parse(composer.block_fields(db), form), "block"), "Block saved.")


@router.post("/site/blocks/{block_id}/slots/{slot_id}")
def site_slot_save(request: Request, block_id: int, slot_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("composer.manage")), db: Session = Depends(get_db)):
    slot = db.get(CmsBlockSlot, slot_id)
    if slot is None or slot.block_id != block_id:
        raise not_found("slot")
    return run(request, db, f"/site/blocks/{block_id}",
               lambda: composer.save(db, me, slot, parse(composer.slot_fields(), form), "block_slot"), "Slot saved.")


@router.post("/site/blocks/{block_id}/variants/{variant_id}")
def site_variant_toggle(request: Request, block_id: int, variant_id: int, form: FormData = Depends(posted),
                        me: Account = Depends(require("composer.manage")), db: Session = Depends(get_db)):
    return run(request, db, f"/site/blocks/{block_id}",
               lambda: composer.toggle_variant(db, me, variant_id, block_id), "Variant saved.")


@router.post("/site/{what}/{row_id}")
def site_row_save(request: Request, what: str, row_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("composer.manage")), db: Session = Depends(get_db)):
    if what not in COMPOSER:
        raise not_found("page")
    model, fields = COMPOSER[what]
    row = db.get(model, row_id)
    if row is None:
        raise not_found(what)
    return run(request, db, "/site", lambda: composer.save(db, me, row, parse(fields(), form), what), "Saved.")


# ---------- settings: reference lists ----------

def _spec(request: Request, db: Session, name: str) -> svc.RefList:
    specs = svc.ref_lists(db)
    if name not in specs:
        raise not_found("list")
    if name == "deduction-heads" and request.method == "POST" and not can(request, "revenue.manage"):
        raise HTTPException(status_code=403, detail="Changing deduction heads needs the revenue permission.")
    return specs[name]


@router.get("/settings/lists", response_class=HTMLResponse)
def lists_home(request: Request, me: Account = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    return page(request, "lists.html", me=me, specs=svc.ref_lists(), counts=svc.list_counts(db),
                checkout_hours=sales.checkout_hours(db), one_device=customer_sessions.one_device(db),
                latest_max=latest.max_shown(db))


@router.post("/settings/one-device")
def one_device_save(request: Request, form: FormData = Depends(posted),
                    me: Account = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    on = form.get("on") == "1"
    customer_sessions.set_one_device(db, me, on)
    flash(request, "Saved. " + ("A customer can be signed in on one machine at a time." if on
                                else "Customers can be signed in on several machines."))
    return redirect("/settings/lists#signin")


@router.post("/settings/latest-max")
def latest_max_save(request: Request, form: FormData = Depends(posted),
                    me: Account = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    try:
        latest.set_max_shown(db, me, int_or_none(form.get("max")))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/settings/lists#latest")
    flash(request, "Saved.")
    return redirect("/settings/lists#latest")


@router.post("/settings/checkout-hours")
def checkout_hours_save(request: Request, form: FormData = Depends(posted),
                        me: Account = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    try:
        sales.set_checkout_hours(db, me, int_or_none(form.get("hours")))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/settings/lists#checkout")
    flash(request, "Saved.")
    return redirect("/settings/lists#checkout")


@router.get("/settings/lists/{name}", response_class=HTMLResponse)
def list_detail(request: Request, name: str, edit: str = "", me: Account = Depends(require("settings.manage")),
                db: Session = Depends(get_db)):
    spec = _spec(request, db, name)
    rows = list(db.execute(select(spec.model).order_by(*spec.order_by)).scalars())
    editing = db.get(spec.model, int_or_none(edit)) if int_or_none(edit) else None
    return page(request, "list_detail.html", me=me, spec=spec, rows=rows, editing=editing,
                values=values_from(editing, spec.fields) if editing else {"is_active": True},
                HEAD_STAGES=HEAD_STAGES)


@router.post("/settings/lists/{name}")
def list_save(request: Request, name: str, form: FormData = Depends(posted),
              me: Account = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    spec = _spec(request, db, name)
    row_id = int_or_none(form.get("id"))
    row = db.get(spec.model, row_id) if row_id else None
    if row_id and row is None:
        raise not_found("value")
    if row is not None and spec.code_attr and not form.get(spec.code_attr):
        form[spec.code_attr] = getattr(row, spec.code_attr)
    back = f"/settings/lists/{name}" + (f"?edit={row_id}" if row_id else "")
    try:
        svc.save_ref(db, me, spec, row, parse(spec.fields, form))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(back)
    flash(request, "Saved.")
    return redirect(f"/settings/lists/{name}")


# ---------- settings: admins and policies ----------

@router.get("/admins", response_class=HTMLResponse)
def admins_page(request: Request, me: Account = Depends(require("policy.manage")), db: Session = Depends(get_db)):
    return page(request, "admins.html", me=me, admins=svc.admins(db), policies=svc.policies(db),
                PERMISSIONS=perms.PERMISSIONS, DEFAULT_ADMIN=perms.DEFAULT_ADMIN)


@router.post("/admins")
def admins_add(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("policy.manage")),
               db: Session = Depends(get_db)):
    try:
        account = svc.add_admin(db, me, form.get("email") or "")
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/admins")
    flash(request, f"{account.email} can now sign in to the admin.")
    return redirect("/admins")


def _admin(db, account_id) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise not_found("person")
    return account


@router.get("/admins/{account_id}", response_class=HTMLResponse)
def admin_detail(request: Request, account_id: int, me: Account = Depends(require("policy.manage")),
                 db: Session = Depends(get_db)):
    account = _admin(db, account_id)
    return page(request, "admin_detail.html", me=me, account=account, assignments=svc.assignments(db, account.id),
                policies=svc.policies(db), is_super=perms.is_superadmin(db, account.id),
                effective=sorted(perms.effective_permissions(db, account.id)), PERMISSIONS=perms.PERMISSIONS)


@router.post("/admins/{account_id}/remove")
def admins_remove(request: Request, account_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("policy.manage")), db: Session = Depends(get_db)):
    return run(request, db, "/admins", lambda: svc.remove_admin(db, me, account_id), "Admin access removed.")


@router.post("/admins/{account_id}/policies")
def admin_give_policy(request: Request, account_id: int, form: FormData = Depends(posted),
                      me: Account = Depends(require("policy.manage")), db: Session = Depends(get_db)):
    account = _admin(db, account_id)
    return run(request, db, f"/admins/{account_id}", lambda: svc.give_policy(
        db, me, account, int_or_none(form.get("policy_id")),
        parse_one(Field("expires", "Ends", "datetime"), form.get("expires")), form.get("reason")),
        "Policy given. They now have only the permissions of their policies.")


@router.post("/admins/{account_id}/policies/{assignment_id}/remove")
def admin_take_policy(request: Request, account_id: int, assignment_id: int, form: FormData = Depends(posted),
                      me: Account = Depends(require("policy.manage")), db: Session = Depends(get_db)):
    account = _admin(db, account_id)
    return run(request, db, f"/admins/{account_id}", lambda: svc.take_policy(db, me, account, assignment_id),
               "Policy taken away.")


@router.post("/admins/{account_id}/superadmin")
def admin_superadmin(request: Request, account_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require("policy.manage")), db: Session = Depends(get_db)):
    account = _admin(db, account_id)
    if not getattr(request.state, "is_superadmin", False):
        raise HTTPException(status_code=403, detail="Only a superadmin can make or unmake superadmins.")
    make = form.get("make") == "1"
    return run(request, db, f"/admins/{account_id}", lambda: svc.set_superadmin(db, me, account, make),
               "They are now a superadmin." if make else "They are no longer a superadmin.")


# ---------- settings: activity ----------

@router.get("/activity", response_class=HTMLResponse)
def activity(request: Request, view: str = "admin", who: str = "", action: str = "", outcome: str = "", p: str = "1",
             me: Account = Depends(require("audit.view")), db: Session = Depends(get_db)):
    view = view if view in ("admin", "content", "signins") else "admin"
    if view == "content":
        paged = paginate(db, svc.content_activity_query(int_or_none(who)), p, scalars=False)
    elif view == "signins":
        paged = paginate(db, svc.signins_query(outcome), p)
    else:
        paged = paginate(db, svc.activity_query(int_or_none(who), action), p, scalars=False)
    return page(request, "activity.html", me=me, view=view, paged=paged, who=who, action=action, outcome=outcome,
                prefixes=svc.action_prefixes(db), admins=svc.admins(db))
