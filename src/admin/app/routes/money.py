"""Money pages: revenue (who earned what), rates and class exceptions, and payouts to gurus and artists."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import items, pricing, revenue
from app.content import ValidationError
from app.db import get_db
from app.forms import Field, parse_one
from app.models import Account, BankAccount, Collection, Contributor, Item, Payout, Price, SplitRule
from app.web import FormData, flash, int_or_none, not_found, page, paginate, posted, redirect, require, run

router = APIRouter()
VIEW = "payout.view"
CURRENCIES = {"INR": "Rupees (₹)", "USD": "Dollars ($)"}


def _date(value, label="Date"):
    return parse_one(Field("d", label, "date"), value)


def _quiet_date(value):
    try:
        return _date(value)
    except ValidationError:
        return None


# ---------- revenue ----------

@router.get("/revenue", response_class=HTMLResponse)
def revenue_home(request: Request, person: str = "", date_from: str = "", date_to: str = "", p: str = "1",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    if int_or_none(person):  # the Person filter, or an old link: their own earnings page
        query = urlencode({k: v for k, v in (("date_from", date_from), ("date_to", date_to)) if v})
        return redirect(f"/revenue/person/{int_or_none(person)}" + (f"?{query}" if query else ""))
    return _revenue_page(request, db, me, None, date_from, date_to, p)


@router.get("/revenue/person/{person_id}", response_class=HTMLResponse)
def revenue_person(request: Request, person_id: int, date_from: str = "", date_to: str = "", p: str = "1",
                   tab: str = "summary",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    """One person's earnings, at an address of its own (review, 2026-12-13): at /revenue?person= the page
    counted as Revenue in the sidebar, which starts a fresh trail, so its back link and the artist's
    page led to each other."""
    chosen = db.get(Contributor, person_id)
    if chosen is None:
        raise not_found("person")
    return _revenue_page(request, db, me, chosen, date_from, date_to, p, tab if tab in ("summary", "sales") else "summary")


def _revenue_page(request, db, me, chosen, date_from, date_to, p, tab="sales"):
    paged = paginate(db, revenue.entries_query(chosen.id if chosen else None, None, _quiet_date(date_from),
                                               _quiet_date(date_to)), p, per_page=30, scalars=False)
    entries = revenue.entries_for_lines(db, [oi.id for _, oi, _, _ in paged.rows])
    lines = {e.id: l for e, l in entries}
    # one person's earnings: only their balance and sales (review, 2026-12-12: the page showed everyone's)
    balances = revenue.balances(db)
    if chosen is not None:
        balances = [b for b in balances if b["contributor_id"] == chosen.id]
    # one person: a wheel of their classes' sales, all added up; the sale-by-sale list is its own tab
    wheels = revenue.person_wheel(db, chosen.id, _quiet_date(date_from), _quiet_date(date_to)) \
        if chosen is not None and tab == "summary" else []
    return page(request, "revenue.html", me=me, balances=balances, paged=paged, lines=lines, tab=tab, wheels=wheels,
                class_titles=revenue.class_titles(db, entries), chosen=chosen,
                missing=[] if chosen else revenue.sales_without_revenue(db, limit=20),
                person=str(chosen.id) if chosen else "",
                date_from=date_from, date_to=date_to, people=items.contributors(db))


@router.post("/revenue/calculate")
def revenue_calculate(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
                      db: Session = Depends(get_db)):
    def calc():
        return revenue.calculate_missing(db, me)
    return run(request, db, "/revenue", calc,
               lambda r: f"Worked out {r[0]} sales. {r[1]} still can't be split." if r[1] else f"Worked out {r[0]} sales.")


# ---------- rates: the site's, and people's own shares ----------

@router.get("/revenue/rates", response_class=HTMLResponse)
def rates_page(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    today = revenue.today()
    current = revenue.site_rates(db, today)
    rows = revenue.site_rate_rows(db)
    return page(request, "rates.html", me=me, heads=revenue.site_rate_heads(db), current=current, today=today,
                rows=rows, own=revenue.own_share_rows(db), locked={r.id for r, *_ in rows if revenue.rate_locked(db, r)},
                payee=revenue.payee_head(db), platform=revenue.platform_head(db))


@router.post("/revenue/rates/set")
def rate_set(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
             db: Session = Depends(get_db)):
    back = "/revenue/rates"
    person = int_or_none(form.get("contributor_id"))
    if person:
        back = f"/people/{person}?tab=bank"

    def save():
        standard = person and form.get("standard") == "1"
        percent = None if standard else pricing.money_input(form.get("percent"), "The percentage", required=True)
        revenue.set_rate(db, me, int_or_none(form.get("head_id")), percent, _date(form.get("valid_from"), "Start date"),
                         contributor_id=person, note=(form.get("note") or "").strip() or None)
    return run(request, db, back, save, "Saved. Sales from that day use it; sales before keep what they were worked out with.")


@router.post("/revenue/rates/{rate_id}/delete")
def rate_delete(request: Request, rate_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    from app.models import Rate
    rate = db.get(Rate, rate_id)
    if rate is None:
        raise not_found("rate")
    back = f"/people/{rate.contributor_id}?tab=bank" if rate.contributor_id else "/revenue/rates"
    return run(request, db, back, lambda: revenue.delete_rate(db, me, rate), "Change taken back.")


# ---------- class exceptions, and the old site's rules ----------

@router.get("/revenue/rules", response_class=HTMLResponse)
def rules_list(request: Request, item: str = "", active: str = "1", kind: str = "exception", p: str = "1",
               me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    kind = kind if kind in ("exception", "full") else "exception"
    paged = paginate(db, revenue.rules_query(int_or_none(item), active, kind), p, scalars=False)
    group_sizes = {rule.id: len(revenue.rule_items(db, rule)) for rule, it in paged.rows if it is None}
    return page(request, "rules_list.html", me=me, paged=paged, item=item, active=active, kind=kind,
                group_sizes=group_sizes,
                uncovered=revenue.no_rule_items(db), choices=items.sellable_items(db, "", limit=300),
                today=revenue.today())


@router.post("/revenue/rules/new")
def rule_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
             db: Session = Depends(get_db)):
    try:
        rule = revenue.create_rule(db, me, int_or_none(form.get("item_id")), None,
                                   _date(form.get("valid_from"), "Start date"), _date(form.get("valid_to"), "End date"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(form.get("back") or "/revenue/rules")
    flash(request, "Exception made. Add what is different for this class.")
    return redirect(f"/revenue/rules/{rule.id}")


@router.get("/revenue/rules/group", response_class=HTMLResponse)
def rule_group_form(request: Request, rule: str = "", guru: str = "", launched_from: str = "",
                    launched_before: str = "", me: Account = Depends(require("revenue.manage")),
                    db: Session = Depends(get_db)):
    """A group exception's classes (review, 2026-12-13): narrow the classes by main teacher and launch date,
    then tick the ones it is for. With rule=, changes an existing group's classes."""
    existing = _rule(db, int(rule)) if rule.isdigit() else None
    if existing is not None and (existing.kind != "exception" or existing.item_id is not None):
        raise not_found("rule")
    found = revenue.group_choices(db, int_or_none(guru), _quiet_date(launched_from), _quiet_date(launched_before))
    ticked = {i.id for i in revenue.rule_items(db, existing)} if existing else set()
    shown = {it.id for it, _ in found}
    # a ticked class stays in the list even when the filters leave it out, so saving never drops it unseen
    extra = [(it, None) for it in revenue.rule_items(db, existing) if it.id not in shown] if existing else []
    rows = found + extra
    notes = {it.id: " · ".join(part for part in (
        who.display_name if who else "", f"launched {it.published_from:%d %b %Y}" if it.published_from else "not launched yet") if part)
        for it, who in rows}
    return page(request, "rule_group.html", me=me, rule=existing, guru=guru, launched_from=launched_from,
                launched_before=launched_before, gurus=revenue.main_teachers(db),
                groups=[("Classes", [it for it, _ in rows])] if rows else [], notes=notes, ticked=ticked,
                today=revenue.today())


@router.post("/revenue/rules/group")
def rule_group_save(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
                    db: Session = Depends(get_db)):
    ids = [i for i in (int_or_none(v) for v in form.getlist("item_id")) if i]
    existing = int_or_none(form.get("rule_id"))
    if existing:
        rule = _rule(db, existing)
        return run(request, db, f"/revenue/rules/{rule.id}",
                   lambda: revenue.set_group_items(db, me, rule, ids, form.get("name")), "Saved.")
    try:
        rule = revenue.create_group_rule(db, me, form.get("name") or "", ids, _date(form.get("valid_from"), "Start date"),
                                         _date(form.get("valid_to"), "End date"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/revenue/rules/group")
    flash(request, f"Exception made for {len(ids)} classes. Add what is different for them.")
    return redirect(f"/revenue/rules/{rule.id}")


def _rule(db, rule_id) -> SplitRule:
    rule = db.get(SplitRule, rule_id)
    if rule is None:
        raise not_found("rule")
    return rule


@router.get("/revenue/rules/{rule_id}", response_class=HTMLResponse)
def rule_detail(request: Request, rule_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    rule = _rule(db, rule_id)
    lines = revenue.rule_lines(db, rule.id)
    preview_gross = Decimal("1000")
    if rule.kind == "exception":
        parts = revenue.exception_parts(db, rule)
        problems = revenue.check_exception(db, rule) + (revenue.check_rule(parts) if parts else [])
    else:
        parts, problems = lines, revenue.check_rule(lines)
    people = items.contributors(db)
    return page(request, "rule_detail.html", me=me, rule=rule, item=db.get(Item, rule.item_id) if rule.item_id else None,
                title=revenue.rule_title(db, rule), covered=revenue.rule_items(db, rule) if rule.item_id is None else [],
                price=db.get(Price, rule.price_id) if rule.price_id else None, lines=lines, parts=parts or [],
                problems=problems, preview=revenue.split(preview_gross, parts) if parts else [],
                preview_gross=preview_gross, heads=revenue.exception_heads(db), people=people,
                names={c.id: c.display_name for c in people}, used=revenue.rule_used(db, rule.id),
                editable=rule.kind == "exception" and not revenue.rule_used(db, rule.id), today=revenue.today())


def _rule_action(request, db, rule_id, fn, ok):
    rule = _rule(db, rule_id)
    return run(request, db, f"/revenue/rules/{rule_id}", lambda: fn(rule), ok)


@router.post("/revenue/rules/{rule_id}/lines/add")
def rule_line_add(request: Request, rule_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    return _rule_action(request, db, rule_id, lambda rule: revenue.add_rule_line(
        db, me, rule, int_or_none(form.get("head_id")), int_or_none(form.get("contributor_id")),
        pricing.money_input(form.get("percent"), "The percentage", required=True)), "Line added.")


@router.post("/revenue/rules/{rule_id}/lines/{line_id}/remove")
def rule_line_remove(request: Request, rule_id: int, line_id: int, form: FormData = Depends(posted),
                     me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    return _rule_action(request, db, rule_id, lambda rule: revenue.remove_rule_line(db, me, rule, line_id),
                        "Line removed.")


@router.post("/revenue/rules/{rule_id}/copy")
def rule_copy(request: Request, rule_id: int, form: FormData = Depends(posted),
              me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    rule = _rule(db, rule_id)
    try:
        new = revenue.copy_rule(db, me, rule, _date(form.get("valid_from"), "Start date"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/revenue/rules/{rule_id}")
    flash(request, "A new version starts on that date, and this one now ends the day before. Change the new one as needed.")
    return redirect(f"/revenue/rules/{new.id}")


@router.post("/revenue/rules/{rule_id}/dates")
def rule_dates(request: Request, rule_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    return _rule_action(request, db, rule_id, lambda rule: revenue.set_rule_dates(
        db, me, rule, _date(form.get("valid_to"), "End date"), form.get("is_active") == "1"), "Saved.")


# ---------- payouts ----------

@router.get("/payouts", response_class=HTMLResponse)
def payouts_list(request: Request, status: str = "", person: str = "", p: str = "1",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    if int_or_none(person):  # an old link: the person's own page
        return redirect(f"/payouts/person/{int_or_none(person)}?status={status}")
    return _payouts_page(request, db, me, status, None, p)


@router.get("/payouts/person/{person_id}", response_class=HTMLResponse)
def payouts_person(request: Request, person_id: int, status: str = "", p: str = "1",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    """One person's payouts, at an address of its own, as their earnings are (review, 2026-12-13)."""
    chosen = db.get(Contributor, person_id)
    if chosen is None:
        raise not_found("person")
    return _payouts_page(request, db, me, status, chosen, p)


def _payouts_page(request, db, me, status, chosen, p):
    person = str(chosen.id) if chosen else ""
    paged = paginate(db, revenue.payouts_query(status, chosen.id if chosen else None), p, scalars=False)
    projects = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                               .where(Collection.kind == "project", Item.deleted_at.is_(None))
                               .order_by(Item.title)).scalars())
    return page(request, "payouts_list.html", me=me, paged=paged, status=status, person=person, chosen=chosen,
                balances=[b for b in revenue.balances(db) if b["owed"] > 0
                          and (chosen is None or b["contributor_id"] == chosen.id)], people=items.contributors(db),
                projects=projects, CURRENCIES=CURRENCIES, today=revenue.today())


@router.get("/payouts/new", response_class=HTMLResponse)
def payout_new_form(request: Request, person: str = "", currency: str = "INR", year: str = "",
                    me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    contributor = db.get(Contributor, int_or_none(person) or 0)
    if contributor is None:
        raise not_found("person")
    currency = currency if currency in CURRENCIES else "INR"
    unpaid = revenue.unpaid_shares(db, contributor.id, currency)  # read once: the years and the list come from it
    years = revenue.years_of(unpaid)
    # a financial year by default: the oldest one not paid yet
    chosen = int_or_none(year) if year != "all" else None
    if year == "" and years:
        chosen = years[-1][0]
    shares = unpaid if chosen is None else [s for s in unpaid if revenue.fy_start(s["entry"].created_at) == chosen]
    return page(request, "payout_new.html", me=me, person=contributor, currency=currency, shares=shares,
                years=years, year=chosen, fy_label=revenue.fy_label, fy_range=revenue.fy_range,
                balance=revenue.balance(db, contributor.id, currency),
                unpaid_total=sum((s["net"] for s in unpaid), Decimal("0")),
                bank=revenue.default_bank(db, contributor.id), today=revenue.today())


@router.post("/payouts/new")
def payout_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("payout.approve")),
               db: Session = Depends(get_db)):
    person = int_or_none(form.get("contributor_id")) or 0
    currency = form.get("currency") if form.get("currency") in CURRENCIES else "INR"
    try:
        year = int_or_none(form.get("year"))
        payout = revenue.record_payment(db, me, person, currency,
                                        [int(v) for v in form.getlist("line_id") if v.isdigit()], form.get("remarks"),
                                        year, _date(form.get("paid_on"), "Paid on"), form.get("reference"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/payouts/new?person={person}&currency={currency}&year={form.get('year') or 'all'}")
    flash(request, "Payment recorded.")
    return redirect(f"/payouts/{payout.id}")


@router.post("/payouts/project-fee")
def payout_project_fee(request: Request, form: FormData = Depends(posted),
                       me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    try:
        payout = revenue.record_project_fee(
            db, me, int_or_none(form.get("contributor_id")), int_or_none(form.get("project_id")),
            pricing.money_input(form.get("amount"), "The fee", required=False),
            form.get("currency") if form.get("currency") in CURRENCIES else "INR", form.get("remarks"),
            _date(form.get("paid_on"), "Paid on"), form.get("reference"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/payouts")
    flash(request, "Project fee recorded as paid.")
    return redirect(f"/payouts/{payout.id}")


def _payout(db, payout_id) -> Payout:
    payout = db.get(Payout, payout_id)
    if payout is None:
        raise not_found("payout")
    return payout


@router.get("/payouts/{payout_id}", response_class=HTMLResponse)
def payout_detail(request: Request, payout_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    bank = db.get(BankAccount, payout.bank_account_id) if payout.bank_account_id else None
    return page(request, "payout_detail.html", me=me, payout=payout, person=db.get(Contributor, payout.contributor_id),
                bank=bank, lines=revenue.payout_lines(db, payout.id),
                project=db.get(Item, payout.project_item_id) if payout.project_item_id else None,
                recorded_by=db.get(Account, payout.requested_by), today=revenue.today())


@router.post("/payouts/{payout_id}/paid")
def payout_paid(request: Request, payout_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    return run(request, db, f"/payouts/{payout_id}", lambda: revenue.mark_paid(
        db, me, payout, _date(form.get("paid_on"), "Paid on"), form.get("reference")), "Recorded as paid.")


@router.post("/payouts/{payout_id}/cancel")
def payout_cancel(request: Request, payout_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    return run(request, db, f"/payouts/{payout_id}", lambda: revenue.cancel(db, me, payout, form.get("reason")),
               "Payment cancelled. Its sales can be paid again.")
