"""Money pages: revenue (who earned what), split rules, and payouts to gurus and artists."""

from __future__ import annotations

from decimal import Decimal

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
    paged = paginate(db, revenue.entries_query(int_or_none(person), None, _quiet_date(date_from), _quiet_date(date_to)),
                     p, per_page=30, scalars=False)
    lines = {e.id: l for e, l in revenue.entries_for_lines(db, [oi.id for _, oi, _, _ in paged.rows])}
    return page(request, "revenue.html", me=me, balances=revenue.balances(db), paged=paged, lines=lines,
                missing=revenue.sales_without_revenue(db, limit=20), person=person, date_from=date_from,
                date_to=date_to, people=items.contributors(db))


@router.post("/revenue/calculate")
def revenue_calculate(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
                      db: Session = Depends(get_db)):
    def calc():
        return revenue.calculate_missing(db, me)
    return run(request, db, "/revenue", calc,
               lambda r: f"Worked out {r[0]} sales. {r[1]} still have no rule." if r[1] else f"Worked out {r[0]} sales.")


# ---------- split rules ----------

@router.get("/revenue/rules", response_class=HTMLResponse)
def rules_list(request: Request, item: str = "", active: str = "1", p: str = "1", me: Account = Depends(require(VIEW)),
               db: Session = Depends(get_db)):
    paged = paginate(db, revenue.rules_query(int_or_none(item), active), p, scalars=False)
    return page(request, "rules_list.html", me=me, paged=paged, item=item, active=active,
                uncovered=revenue.no_rule_items(db), choices=items.sellable_items(db, "", limit=300))


@router.post("/revenue/rules/new")
def rule_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("revenue.manage")),
             db: Session = Depends(get_db)):
    try:
        rule = revenue.create_rule(db, me, int_or_none(form.get("item_id")), int_or_none(form.get("price_id")),
                                   _date(form.get("valid_from"), "Start date"), _date(form.get("valid_to"), "End date"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/revenue/rules")
    flash(request, "Rule created. Add its lines next.")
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
    return page(request, "rule_detail.html", me=me, rule=rule, item=db.get(Item, rule.item_id),
                price=db.get(Price, rule.price_id) if rule.price_id else None, lines=lines,
                problems=revenue.check_rule(lines), preview=revenue.split(preview_gross, lines),
                preview_gross=preview_gross, heads=revenue.heads(db, active_only=True), people=items.contributors(db),
                names={c.id: c.display_name for c in items.contributors(db)},
                prices=pricing.price_history(db, rule.item_id))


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
                        "Line removed. Sales already worked out keep their amounts.")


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
    flash(request, "A copy starts on that date, and this rule now ends the day before. Change the copy's lines as needed.")
    return redirect(f"/revenue/rules/{new.id}")


@router.post("/revenue/rules/{rule_id}/dates")
def rule_dates(request: Request, rule_id: int, form: FormData = Depends(posted),
               me: Account = Depends(require("revenue.manage")), db: Session = Depends(get_db)):
    def save(rule):
        from app.web import audit
        end = _date(form.get("valid_to"), "End date")
        if end and end < rule.valid_from:
            raise ValidationError("The end date must be on or after the start date.")
        active = form.get("is_active") == "1"
        audit(db, me, "split_rule.update", "split_rule", rule.id, before={"to": rule.valid_to, "active": rule.is_active},
              after={"to": end, "active": active})
        rule.valid_to, rule.is_active = end, active
        db.commit()
    return _rule_action(request, db, rule_id, save, "Rule saved.")


# ---------- payouts ----------

@router.get("/payouts", response_class=HTMLResponse)
def payouts_list(request: Request, status: str = "requested", person: str = "", p: str = "1",
                 me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    paged = paginate(db, revenue.payouts_query(status, int_or_none(person)), p, scalars=False)
    projects = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                               .where(Collection.kind == "project", Item.deleted_at.is_(None))
                               .order_by(Item.title)).scalars())
    return page(request, "payouts_list.html", me=me, paged=paged, status=status, person=person,
                balances=[b for b in revenue.balances(db) if b["owed"] > 0], people=items.contributors(db),
                projects=projects, CURRENCIES=CURRENCIES)


@router.get("/payouts/new", response_class=HTMLResponse)
def payout_new_form(request: Request, person: str = "", currency: str = "INR", year: str = "",
                    me: Account = Depends(require("payout.request")), db: Session = Depends(get_db)):
    contributor = db.get(Contributor, int_or_none(person) or 0)
    if contributor is None:
        raise not_found("person")
    currency = currency if currency in CURRENCIES else "INR"
    years = revenue.unpaid_years(db, contributor.id, currency)
    # a financial year by default: the oldest one not paid yet
    chosen = int_or_none(year) if year != "all" else None
    if year == "" and years:
        chosen = years[-1][0]
    shares = revenue.unpaid_shares(db, contributor.id, currency, chosen)
    return page(request, "payout_new.html", me=me, person=contributor, currency=currency, shares=shares,
                years=years, year=chosen, fy_label=revenue.fy_label, fy_range=revenue.fy_range,
                balance=revenue.balance(db, contributor.id, currency),
                unpaid_total=sum((s["net"] for s in revenue.unpaid_shares(db, contributor.id, currency)), Decimal("0")),
                bank=revenue.default_bank(db, contributor.id))


@router.post("/payouts/new")
def payout_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("payout.request")),
               db: Session = Depends(get_db)):
    person = int_or_none(form.get("contributor_id")) or 0
    currency = form.get("currency") if form.get("currency") in CURRENCIES else "INR"
    try:
        year = int_or_none(form.get("year"))
        payout = revenue.request_payout(db, me, person, currency,
                                        [int(v) for v in form.getlist("line_id") if v.isdigit()], form.get("remarks"),
                                        year)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/payouts/new?person={person}&currency={currency}&year={form.get('year') or 'all'}")
    flash(request, "Payout requested. Someone else with approval rights must approve it.")
    return redirect(f"/payouts/{payout.id}")


@router.post("/payouts/project-fee")
def payout_project_fee(request: Request, form: FormData = Depends(posted),
                       me: Account = Depends(require("payout.request")), db: Session = Depends(get_db)):
    try:
        payout = revenue.request_project_fee(
            db, me, int_or_none(form.get("contributor_id")), int_or_none(form.get("project_id")),
            pricing.money_input(form.get("amount"), "The fee", required=False),
            form.get("currency") if form.get("currency") in CURRENCIES else "INR", form.get("remarks"))
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/payouts")
    flash(request, "Project fee requested. Someone else with approval rights must approve it.")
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
                requested_by=db.get(Account, payout.requested_by),
                approved_by=db.get(Account, payout.approved_by) if payout.approved_by else None)


@router.post("/payouts/{payout_id}/approve")
def payout_approve(request: Request, payout_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    return run(request, db, f"/payouts/{payout_id}", lambda: revenue.approve(db, me, payout),
               "Approved. Pay it from the bank, then record the payment here.")


@router.post("/payouts/{payout_id}/paid")
def payout_paid(request: Request, payout_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("payout.approve")), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    return run(request, db, f"/payouts/{payout_id}", lambda: revenue.mark_paid(
        db, me, payout, _date(form.get("paid_on"), "Paid on"), form.get("reference")), "Recorded as paid.")


@router.post("/payouts/{payout_id}/cancel")
def payout_cancel(request: Request, payout_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("payout.request")), db: Session = Depends(get_db)):
    payout = _payout(db, payout_id)
    return run(request, db, f"/payouts/{payout_id}", lambda: revenue.cancel(db, me, payout, form.get("reason")),
               "Payout cancelled. Its sales can be paid in a new payout.")
