"""People pages: artists and producers (contributors), and customers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import items, publishing, revenue
from app import people as svc
from app.content import ValidationError
from app.db import get_db
from app.forms import Field, parse, parse_one, values_from
from app.models import Account, Contributor
from app.security import BankKeyMissing, bank_key_available
from app.web import FormData, can, demand, flash, int_or_none, not_found, page, paginate, posted, redirect, require, run

router = APIRouter()
PERSON_TABS = ("profile", "biography", "work", "bank", "login")
CUSTOMER_TABS = ("profile", "orders", "access", "activity", "signins")


# ---------- contributors ----------

@router.get("/people", response_class=HTMLResponse)
def people_list(request: Request, q: str = "", kind: str = "", page_state: str = Query("", alias="page"), form: str = "",
                p: str = "1", type: str = "", me: Account = Depends(require("programme.view")),
                db: Session = Depends(get_db)):
    kinds = svc.kinds(db)
    if not kind and type in ("guru", "artist", "producer"):  # an old link
        kind = {"guru": "dance", "artist": "music"}.get(type, svc.PRODUCER)
    area = next((a for a in kinds if a.code == kind), None)
    paged = paginate(db, svc.contributors_query(q, kind, page_state, int_or_none(form)), p)
    ids = [c.id for c in paged.rows]
    choices = svc.category_choices(db)
    return page(request, "people.html", me=me, paged=paged, people=paged.rows, q=q, kind=kind, page_state=page_state,
                form=form, area=area, kinds=kinds, counts=svc.kind_counts(db), credits=svc.credit_counts(db, ids),
                kinds_of=svc.kinds_of(db, ids), states={c.id: publishing.of_person(c) for c in paged.rows},
                main_choices=(choices.get(area.category_domain, []) if area else []),
                artist_kind=svc.kind_label, PRODUCER=svc.PRODUCER)


def _new_page(request, db, me, values):
    return page(request, "person_new.html", me=me, kinds=svc.kinds(db), values=values, artist_kind=svc.kind_label)


@router.get("/people/new", response_class=HTMLResponse)
def person_new_form(request: Request, kind: str = "", me: Account = Depends(require("contributor.update")),
                    db: Session = Depends(get_db)):
    return _new_page(request, db, me, {"kinds": [kind] if kind else [], "producer": kind == svc.PRODUCER})


@router.post("/people/new")
def person_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("contributor.update")),
               db: Session = Depends(get_db)):
    chosen, producer = form.getlist("kind"), form.get("what") == svc.PRODUCER
    try:
        person = svc.create_contributor(db, me, form.get("display_name"), [] if producer else chosen, producer)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return _new_page(request, db, me, {"display_name": form.get("display_name") or "", "kinds": chosen,
                                           "producer": producer})
    flash(request, "Added. Choose their main art form and fill in their profile next." if not producer
          else "Added. Fill in their profile next.")
    return redirect(f"/people/{person.id}")


def _person(db, person_id) -> Contributor:
    try:
        return svc.get_contributor(db, person_id)
    except LookupError:
        raise not_found("person")


@router.get("/people/{person_id}", response_class=HTMLResponse)
def person_detail(request: Request, person_id: int, tab: str = "profile",
                  me: Account = Depends(require("programme.view")), db: Session = Depends(get_db)):
    person = _person(db, person_id)
    if person.merged_into_id:  # the old site kept them twice; this record was merged into the other
        return redirect(f"/people/{person.merged_into_id}" + (f"?tab={tab}" if tab != "profile" else ""))
    tab = tab if tab in PERSON_TABS else "profile"
    if tab == "bank" and not can(request, "payout.view") and not can(request, "bank_details.update"):
        tab = "profile"
    detail = svc.contributor_detail(db, person)
    return page(request, "person_detail.html", me=me, tab=tab, tabs=PERSON_TABS, base=f"/people/{person.id}",
                publishing=publishing.of_person(person), india_now=publishing.india_now(),
                fields=svc.contributor_fields(), values=values_from(person, svc.contributor_fields()),
                profile_fields=svc.profile_fields(), profile_values=values_from(detail["profile"], svc.profile_fields()),
                all_kinds=svc.kinds(db), main_choices=svc.category_choices(db), GURU_LEVELS=svc.GURU_LEVELS,
                LEVEL_AREA=svc.LEVEL_AREA, PRODUCER=svc.PRODUCER, artist_kind=svc.kind_label, SOCIAL_TYPES=svc.SOCIAL_TYPES,
                bank_ready=bank_key_available(), roles={r.id: r.label for r in items.roles(db)},
                delete_blockers=svc.delete_blockers(db, person) if tab == "profile" else [],
                tags=svc.contributor_tags(db, person.id),
                share=revenue.share_summary(db, person.id) if tab == "bank" else None,
                today_iso=revenue.today().isoformat(), **detail)


def _person_action(request, db, person_id, tab, fn, ok, permission_ok=True):
    person = _person(db, person_id)
    return run(request, db, f"/people/{person_id}?tab={tab}", lambda: fn(person), ok)


@router.post("/people/{person_id}/delete")
def person_delete(request: Request, person_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    person = _person(db, person_id)
    name = person.display_name
    try:
        svc.delete_contributor(db, me, person)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/people/{person_id}#delete")
    flash(request, f"{name} has been deleted.")
    return redirect("/people")


@router.post("/people/{person_id}/publish")
def person_publish(request: Request, person_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    """Their page on the site: publish now, schedule, or unpublish. Separate from Active, which
    says whether they can be credited."""
    person = db.get(Contributor, person_id)
    if person is None:
        raise not_found("person")
    return run(request, db, f"/people/{person_id}", lambda: publishing.publish_person(db, person, form),
               lambda message: message)


@router.post("/people/{person_id}/profile")
def person_save(request: Request, person_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "profile", lambda p: svc.save_contributor(
        db, me, p, parse(svc.contributor_fields(), form), parse(svc.profile_fields(), form),
        form.get("tags") if "tags" in form else None), "Saved.")


@router.post("/people/{person_id}/biography")
def biography_save(request: Request, person_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.save_biography(
        db, me, p, form.get("biography")), lambda changed: "Saved." if changed else "Nothing was changed.")


@router.post("/people/{person_id}/pictures/add")
def picture_add(request: Request, person_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.add_picture(
        db, me, p, form.get("picture"), form.get("alt_text")), "Picture added.")


@router.post("/people/{person_id}/pictures/{picture_id}/remove")
def picture_remove(request: Request, person_id: int, picture_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.remove_picture(db, me, p, picture_id),
                          "Picture removed. The file is kept.")


@router.post("/people/{person_id}/pictures/{picture_id}/move")
def picture_move(request: Request, person_id: int, picture_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.move_picture(
        db, me, p, picture_id, form.get("direction") or ""), None)


@router.post("/people/{person_id}/links/add")
def link_add(request: Request, person_id: int, form: FormData = Depends(posted),
             me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.add_link(
        db, me, p, form.get("social_type") or "", (form.get("url") or "").strip()), "Link added.")


@router.post("/people/{person_id}/links/{link_id}/remove")
def link_remove(request: Request, person_id: int, link_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "biography", lambda p: svc.remove_link(db, me, p, link_id),
                          "Link removed.")


@router.post("/people/{person_id}/kinds")
def person_kinds(request: Request, person_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "profile", lambda p: svc.save_kinds(db, me, p, form), "Saved.")


@router.post("/people/{person_id}/login")
def login_link(request: Request, person_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("contributor.update")), db: Session = Depends(get_db)):
    return _person_action(request, db, person_id, "login", lambda p: svc.link_login(db, me, p, form.get("email") or ""),
                          "Linked. They can now see their own sales and payouts on the site.")


@router.post("/people/{person_id}/bank/add")
def bank_add(request: Request, person_id: int, form: FormData = Depends(posted),
             me: Account = Depends(require("bank_details.update")), db: Session = Depends(get_db)):
    def add(p):
        try:
            svc.add_bank(db, me, p, dict(form))
        except BankKeyMissing:
            raise ValidationError("Bank details can't be stored: the encryption key is not set up on the server.")
    return _person_action(request, db, person_id, "bank", add,
                          "Bank account added. Check it with the person, then mark it as checked.")


@router.post("/people/{person_id}/shares-from")
def shares_from_save(request: Request, person_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    def save(person):
        day = parse_one(Field("shares_from", "Shares count from", "date"), form.get("shares_from") or "")
        revenue.set_shares_from(db, me, person, day)
    return _person_action(request, db, person_id, "bank", save, "Saved.")


@router.post("/people/{person_id}/bank/{bank_id}/state")
def bank_state(request: Request, person_id: int, bank_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("bank_details.update")), db: Session = Depends(get_db)):
    verified = {"1": True, "0": False}.get(form.get("verified") or "")
    active = {"1": True, "0": False}.get(form.get("active") or "")
    return _person_action(request, db, person_id, "bank", lambda p: svc.set_bank_state(
        db, me, p, bank_id, verified=verified, active=active), "Saved.")


@router.post("/people/{person_id}/bank/{bank_id}/reveal", response_class=HTMLResponse)
def bank_reveal(request: Request, person_id: int, bank_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("bank_details.reveal")), db: Session = Depends(get_db)):
    person = _person(db, person_id)
    try:
        number = svc.reveal_bank(db, me, person, bank_id)
    except (ValidationError, BankKeyMissing) as exc:
        db.rollback()
        flash(request, str(exc) if isinstance(exc, ValidationError)
              else f"The number can't be shown: {exc}. Ask the developer to check the server's bank key.", "error")
        return redirect(f"/people/{person_id}?tab=bank")
    bank = svc.get_bank(db, person, bank_id)
    return page(request, "bank_reveal.html", me=me, person=person, bank=bank, number=number)


# ---------- customers ----------

@router.get("/customers", response_class=HTMLResponse)
def customers_list(request: Request, q: str = "", status: str = "", buying: str = "", paid_in: str = "", p: str = "1",
                   country: str = "", paid_orders: str = "",
                   me: Account = Depends(require("customer.view")), db: Session = Depends(get_db)):
    country_id = int(country) if country.isdigit() else None
    paged = paginate(db, svc.customers_query(q, status, buying, paid_in, country_id=country_id,
                                             paid_orders=paid_orders), p, scalars=False)
    countries = svc.customer_countries(db)
    return page(request, "customers_list.html", me=me, paged=paged, q=q, status=status, buying=buying, paid_in=paid_in,
                BUYING=svc.BUYING, PAID_IN=svc.PAID_IN, PAID_ORDERS=svc.PAID_ORDERS, country=country,
                paid_orders=paid_orders, countries=countries, country_names={c: n for c, n, _ in countries},
                orders=svc.order_counts(db, [a.id for a, _ in paged.rows]))


@router.post("/customers/new")
def customer_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("customer.update")),
                 db: Session = Depends(get_db)):
    try:
        account = svc.create_customer(db, me, form.get("email") or "", form.get("full_name"), form.get("phone"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/customers")
    flash(request, "Customer added. They can sign in on the site with this email.")
    return redirect(f"/customers/{account.id}")


def _customer(db, account_id) -> Account:
    try:
        return svc.get_customer(db, account_id)
    except LookupError:
        raise not_found("customer")


@router.get("/customers/{account_id}", response_class=HTMLResponse)
def customer_detail(request: Request, account_id: int, tab: str = "profile",
                    me: Account = Depends(require("customer.view")), db: Session = Depends(get_db)):
    account = _customer(db, account_id)
    tab = tab if tab in CUSTOMER_TABS else "profile"
    if tab == "signins" and not can(request, "audit.view"):
        tab = "profile"
    detail = svc.customer_detail(db, account, tab)
    fields = svc.customer_profile_fields(db)
    from app import customer_sessions, sales
    if tab == "signins":
        detail["sessions_now"], detail["sessions_ended"] = customer_sessions.sessions_for(db, account.id)
        detail["one_device"] = customer_sessions.one_device(db)
        detail["END_REASONS"] = customer_sessions.END_REASONS
    return page(request, "customer_detail.html", me=me, tab=tab, tabs=CUSTOMER_TABS, base=f"/customers/{account.id}",
                fields=fields, values=values_from(detail["profile"], fields), ACCOUNT_ACTIONS=svc.ACCOUNT_ACTIONS,
                access_state=sales.access_state, choices=items.sellable_items(db, "", limit=200) if tab == "access" else [],
                **detail)


@router.post("/customers/{account_id}/sessions/{session_id}/end")
def customer_session_end(request: Request, account_id: int, session_id: int, form: FormData = Depends(posted),
                         me: Account = Depends(require("customer.update")), db: Session = Depends(get_db)):
    from app import customer_sessions
    account = _customer(db, account_id)
    return run(request, db, f"/customers/{account_id}?tab=signins",
               lambda: customer_sessions.end_by_staff(db, me, account.id, session_id),
               "Signed out on that machine. They can sign in again.")


@router.post("/customers/{account_id}/profile")
def customer_save(request: Request, account_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("customer.update")), db: Session = Depends(get_db)):
    account = _customer(db, account_id)
    return run(request, db, f"/customers/{account_id}", lambda: svc.save_customer_profile(
        db, me, account, parse(svc.customer_profile_fields(db), form)), "Saved.")


@router.post("/customers/{account_id}/status")
def customer_status(request: Request, account_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require("customer.update")), db: Session = Depends(get_db)):
    if form.get("action") == "verify":  # vouching for someone's email hands them the account
        demand(request, "customer.email")
    account = _customer(db, account_id)
    return run(request, db, f"/customers/{account_id}", lambda: svc.account_action(
        db, me, account, form.get("action") or "", form.get("reason") or ""), "Account updated.")


@router.post("/customers/{account_id}/email")
def customer_email(request: Request, account_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("customer.email")), db: Session = Depends(get_db)):
    account = _customer(db, account_id)
    return run(request, db, f"/customers/{account_id}", lambda: svc.change_email(
        db, me, account, form.get("email") or "", form.get("reason") or ""),
        "Email changed. They must verify the new address.")
