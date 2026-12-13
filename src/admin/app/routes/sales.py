"""Sales pages: orders, recording an offline sale, access, discounts, shipments and carts."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import items, pricing, sales
from app.content import ValidationError
from app.db import get_db
from app.fmt import DISCOUNT_STATUS, ORDER_TABS, SHIPMENT_STATUS
from app.forms import Field, apply, parse, parse_one
from app.models import (
    Account, Cart, CartItem, Discount, DiscountCode, DiscountItem, Entitlement, Item, Order, OrderDiscount, Shipment,
)
from app.web import (
    FormData, audit, demand, flash, int_or_none, not_found, page, paginate, posted, redirect, require, run,
)

router = APIRouter()
VIEW = "transaction.view"


def _date(value):
    try:
        return parse_one(Field("d", "Date", "date"), value)
    except ValidationError:
        return None


# ---------- orders ----------

@router.get("/orders", response_class=HTMLResponse)
def orders_list(request: Request, q: str = "", status: str = "", currency: str = "", date_from: str = "",
                date_to: str = "", gateway: str = "", country: str = "", p: str = "1",
                me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    from app import people
    from app.models import DimCountry, Profile
    country_id = int(country) if country.isdigit() else None
    status = status if status in ORDER_TABS else ""
    sales.close_stale_checkouts(db)  # past the time limit, an open checkout is abandoned
    counts = dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all())
    free = db.execute(select(func.count()).select_from(Order).where(sales.free_order(), Order.status == "paid")).scalar_one()
    tab_counts = {"": sum(counts.values()), "unpaid": sum(counts.get(s, 0) for s in sales.NOT_PAID),
                  **{s: counts.get(s, 0) for s in ("paid", "refunded", "failed")}}
    tab_counts["paid"] -= free
    tab_counts["free"] = free
    paged = paginate(db, sales.orders_query(q, status, currency, _date(date_from), _date(date_to), gateway=gateway,
                                            country_id=country_id), p, scalars=False)
    ids = [o.id for o, _ in paged.rows] or [0]
    # each customer's country, from their profile (review, 2026-12-13: in place of Paid through)
    countries = dict(db.execute(select(Profile.account_id, DimCountry.name)
                                .join(DimCountry, DimCountry.id == Profile.country_id)
                                .where(Profile.account_id.in_([c.id for _, c in paged.rows] or [0]))).all())
    titles: dict[int, list[str]] = {}
    from app.models import OrderItem
    for order_id, title in db.execute(select(OrderItem.order_id, Item.title).join(Item, Item.id == OrderItem.item_id)
                                      .where(OrderItem.order_id.in_(ids))).all():
        titles.setdefault(order_id, []).append(title)
    return page(request, "orders_list.html", me=me, paged=paged, titles=titles, q=q, status=status,
                currency=currency, date_from=date_from, date_to=date_to, tab_counts=tab_counts,
                CURRENCIES=sales.CURRENCIES, gateway=gateway, GATEWAYS=sales.GATEWAYS, countries=countries,
                country=country_id, country_choices=people.customer_countries(db))


@router.get("/orders/new", response_class=HTMLResponse)
def offline_sale_form(request: Request, q: str = "", email: str = "", me: Account = Depends(require("order.update")),
                      db: Session = Depends(get_db)):
    return page(request, "order_new.html", me=me, choices=items.sellable_items(db, q, limit=60), q=q, email=email,
                CURRENCIES=sales.CURRENCIES, summaries=None)


OFFLINE_FIELDS = [
    Field("email", "Customer's email", "email", required=True),
    Field("item_id", "What was bought", "int", required=True),
    Field("price_kind", "Price", "choice", choices={"fresh": "First purchase", "renewal": "Renewal"}),
    Field("currency", "Paid in", "choice", choices=sales.CURRENCIES),
    Field("reference", "Payment reference", max=100,
          help="The bank transfer reference, receipt number or note. Needed unless it was free."),
    Field("free", "Given free (no payment)", "bool"),
]


@router.post("/orders/new")
def offline_sale(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("order.update")),
                 db: Session = Depends(get_db)):
    if form.get("free"):  # a sale given free gives access without payment, like marking an order paid
        demand(request, "order.mark_paid")
    try:
        data = parse(OFFLINE_FIELDS, form)
        data["amount"] = pricing.money_input(form.get("amount"), "The amount paid", required=False)
        if not data["free"] and not data["reference"]:
            raise ValidationError("Enter the payment reference, so finance can match it. Tick 'Given free' if no one paid.")
        order = sales.record_offline_sale(db, me, data)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/orders/new?email={form.get('email') or ''}")
    flash(request, f"Sale recorded as order {order.order_number}. The customer has access now.")
    return redirect(f"/orders/{order.id}")


@router.get("/orders/{order_id}", response_class=HTMLResponse)
def order_detail(request: Request, order_id: int, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    try:
        order = sales.get_order(db, order_id)
    except LookupError:
        raise not_found("order")
    return page(request, "order_detail.html", me=me, UNPAID=sales.UNPAID, gateway_label=sales.gateway_label, **sales.order_detail(db, order))


def _order_action(request, db, order_id, fn, ok):
    try:
        order = sales.get_order(db, order_id)
    except LookupError:
        raise not_found("order")
    return run(request, db, f"/orders/{order_id}", lambda: fn(order), ok)


@router.post("/orders/{order_id}/paid")
def order_mark_paid(request: Request, order_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require("order.mark_paid")), db: Session = Depends(get_db)):
    return _order_action(request, db, order_id, lambda o: sales.mark_paid(db, o, me, form.get("reference")),
                         "Marked as paid. The customer has access now.")


@router.post("/orders/{order_id}/cancel")
def order_cancel(request: Request, order_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require("order.update")), db: Session = Depends(get_db)):
    return _order_action(request, db, order_id, lambda o: sales.cancel(db, o, me), "Closed as not paid.")


@router.post("/orders/{order_id}/refund")
def order_refund(request: Request, order_id: int, form: FormData = Depends(posted),
                 me: Account = Depends(require("refund.create")), db: Session = Depends(get_db)):
    def do(order):
        amount = pricing.money_input(form.get("amount"), "The refund amount", required=False)
        sales.refund(db, order, me, amount, form.get("take_access") == "1", form.get("reason"), form.get("reference"))
    return _order_action(request, db, order_id, do,
                         "Refund recorded. Send the money back through the payment gateway or bank if not done yet.")


@router.post("/orders/{order_id}/shipment")
def order_add_shipment(request: Request, order_id: int, form: FormData = Depends(posted),
                       me: Account = Depends(require("order.update")), db: Session = Depends(get_db)):
    return _order_action(request, db, order_id, lambda o: sales.add_shipment(db, me, o),
                         "Added to Shipments, as To send.")


# ---------- access ----------

@router.get("/access", response_class=HTMLResponse)
def access_list(request: Request, q: str = "", state: str = "active", ending: str = "", p: str = "1",
                me: Account = Depends(require("purchase.view")), db: Session = Depends(get_db)):
    paged = paginate(db, sales.access_query(q, state, int_or_none(ending)), p, scalars=False)
    overdue = db.execute(select(func.count()).select_from(Entitlement).where(
        Entitlement.status == "active", Entitlement.access_end <= sales.now())).scalar_one()
    return page(request, "access_list.html", me=me, paged=paged, q=q, state=state, ending=ending,
                access_state=sales.access_state, overdue=overdue, choices=items.sellable_items(db, "", limit=200))


@router.post("/access/give")
def access_give(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("entitlement.update")),
                db: Session = Depends(get_db)):
    return run(request, db, "/access", lambda: sales.give_access(
        db, me, form.get("email") or "", int_or_none(form.get("item_id")),
        parse_one(Field("end", "End date", "date"), form.get("end")), form.get("reason") or ""),
        "Access given.")


def _entitlement(db, entitlement_id):
    entitlement = db.get(Entitlement, entitlement_id)
    if entitlement is None:
        raise not_found("access record")
    return entitlement


@router.post("/access/{entitlement_id}/change")
def access_change(request: Request, entitlement_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("entitlement.update")), db: Session = Depends(get_db)):
    entitlement = _entitlement(db, entitlement_id)
    back = form.get("back") if (form.get("back") or "").startswith("/") else "/access"
    return run(request, db, back, lambda: sales.extend_access(
        db, me, entitlement, parse_one(Field("end", "End date", "date"), form.get("end")), form.get("reason") or ""),
        "Access changed.")


@router.post("/access/{entitlement_id}/take")
def access_take(request: Request, entitlement_id: int, form: FormData = Depends(posted),
                me: Account = Depends(require("entitlement.update")), db: Session = Depends(get_db)):
    entitlement = _entitlement(db, entitlement_id)
    back = form.get("back") if (form.get("back") or "").startswith("/") else "/access"
    return run(request, db, back, lambda: sales.take_access(db, me, entitlement, form.get("reason") or ""),
               "Access taken away.")


@router.post("/access/close-ended")
def access_close_ended(request: Request, form: FormData = Depends(posted),
                       me: Account = Depends(require("entitlement.update")), db: Session = Depends(get_db)):
    return run(request, db, "/access", lambda: sales.close_ended_access(db, me),
               lambda n: f"{n} ended access records marked as Ended." if n else "Nothing to tidy up.")


# ---------- discounts ----------

def discount_fields() -> list[Field]:
    return [
        # no separate name for the team (review, 2026-12-13): a coupon is known by its code
        Field("code", "Coupon code (leave empty for an offer that applies by itself)", max=40,
              help="Letters and numbers, for example DIWALI25. The code is saved in capitals."),
        Field("public_label", "Name customers see", max=160,
              help="For example Monsoon sale. Needed for an offer with no code."),
        Field("description", "Description", "textarea", max=1000),
        Field("status", "Status", "choice", required=True, choices=DISCOUNT_STATUS),
        Field("effect_type", "What it does", "choice", required=True,
              choices={"percent_off": "Takes a percentage off", "amount_off": "Takes an amount off",
                       "fixed_price": "Sets a fixed price"}),
        Field("value_percent", "Percentage off", "decimal", min=0, max=100),
        Field("value_inr", "Amount in rupees", "decimal", min=0, help="The amount off, or the fixed price."),
        Field("value_usd", "Amount in dollars", "decimal", min=0, help="Leave empty if it doesn't apply to dollar orders."),
        Field("max_discount_inr", "Most it can take off, in rupees", "decimal", min=0,
              help="Only for percentage offers. Leave empty for no cap."),
        Field("max_discount_usd", "Most it can take off, in dollars", "decimal", min=0),
        Field("valid_from", "Can be used from", "datetime"),
        Field("valid_to", "Can be used until", "datetime", help="Leave empty for no end date."),
        Field("min_order_inr", "Cart must total at least, in rupees", "decimal", min=0),
        Field("min_order_usd", "Cart must total at least, in dollars", "decimal", min=0,
              help="For dollar orders. Leave empty for no minimum."),
        Field("min_quantity", "Cart must have at least this many items", "int", min=1, max=1000),
        Field("min_distinct_items", "Cart must have at least this many different items", "int", min=1, max=1000,
              help="For example 3 for \"any three classes\". Only items the discount covers count."),
        Field("max_uses_total", "Most uses in all", "int", min=1, max=10000000, help="Leave empty for no limit."),
        Field("max_uses_per_account", "Most uses per customer", "int", min=1, max=1000),
        Field("max_per_order", "Most times in one order", "int", min=1, max=20),
        Field("stacking", "Can be combined with other offers?", "choice", required=True,
              choices={"alone": "No, it works alone", "with_others": "Yes"}),
        Field("priority", "Order when several apply (lower goes first)", "int", min=1, max=10000),
        Field("item_scope", "Which items", "choice", required=True,
              choices={"listed_items": "Only the items listed below", "all_items": "Every item"}),
        Field("applies_to_price_kind", "Which price", "choice", required=True,
              choices={"fresh": "The price for new customers", "renewal": "The renewal price", "both": "Both"}),
    ]


DISCOUNT_FORM_DEFAULTS = {"effect_type": "percent_off", "status": "draft", "stacking": "alone",
                          "item_scope": "listed_items", "applies_to_price_kind": "fresh", "priority": "100",
                          "max_per_order": "1"}


def _discount_data(form) -> dict:
    data = parse(discount_fields(), form)
    code = (data.get("code") or "").strip().upper().replace(" ", "")
    data["code"] = code or None
    data["kind"] = "coupon" if code else "automatic"
    if not code and not data.get("public_label"):
        raise ValidationError("Give the offer a coupon code, or a name customers see.")
    # the stored name (still used to find it) follows the code, or the name customers see
    data["name"] = (code or data["public_label"])[:160]
    return data


@router.get("/coupons")
@router.get("/coupons/{rest:path}")
def coupons_redirect(rest: str = ""):
    """Coupons became discounts (031). Old links go to the list: a coupon's number is not its discount's."""
    return redirect("/discounts")


@router.get("/discounts", response_class=HTMLResponse)
def discounts_list(request: Request, q: str = "", status: str = "", p: str = "1",
                   me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    stmt = select(Discount)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(Discount.name.like(like) | Discount.public_label.like(like)
                          | Discount.id.in_(select(DiscountCode.discount_id).where(DiscountCode.code.like(like))))
    stmt = stmt.where(Discount.status == status) if status else stmt.where(Discount.status != "archived")
    paged = paginate(db, stmt.order_by(Discount.created_at.desc(), Discount.id.desc()), p)
    ids = [d.id for d in paged.rows] or [0]
    uses = dict(db.execute(select(OrderDiscount.discount_id, func.count(func.distinct(OrderDiscount.order_id)))
                           .join(Order, Order.id == OrderDiscount.order_id)
                           .where(OrderDiscount.discount_id.in_(ids), Order.status.in_(("paid", "refunded")))
                           .group_by(OrderDiscount.discount_id)).all())
    codes = dict(db.execute(select(DiscountCode.discount_id, func.min(DiscountCode.code))
                            .where(DiscountCode.discount_id.in_(ids)).group_by(DiscountCode.discount_id)).all())
    return page(request, "discounts_list.html", me=me, paged=paged, q=q, status=status, uses=uses, codes=codes,
                now=sales.now())


@router.get("/discounts/new", response_class=HTMLResponse)
def discount_new_form(request: Request, me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    return page(request, "discount_edit.html", me=me, discount=None, fields=discount_fields(),
                values=DISCOUNT_FORM_DEFAULTS, groups=items.sellable_groups(db))


def _item_ids(form) -> list[int]:
    return sorted({i for i in (int_or_none(v) for v in form.getlist("item_id")) if i})


def _save_discount(db, me, discount: Discount | None, form) -> Discount:
    data = _discount_data(form)
    sales.check_discount(data)
    code = data.pop("code")
    kind = data.pop("kind")
    data["kind"] = kind
    if code:
        clash = select(DiscountCode.id).where(DiscountCode.code == code)
        if discount is not None:
            clash = clash.join(Discount, Discount.id == DiscountCode.discount_id).where(Discount.id != discount.id)
        if db.execute(clash).first():
            raise ValidationError("Another offer already uses that code.")
    if discount is None:
        discount = Discount(**data, created_by=me.id, created_at=sales.now(), updated_at=sales.now())
        db.add(discount)
        db.flush()
        if code:
            db.add(DiscountCode(discount_id=discount.id, code=code))
        audit(db, me, "discount.create", "discount", discount.id, after=data)
        # the classes and other items it covers can be ticked on the new form (review, 2026-12-13)
        for item_id in _item_ids(form):
            if db.get(Item, item_id) is not None:
                db.add(DiscountItem(discount_id=discount.id, item_id=item_id, mode="include"))
    else:
        changed = apply(discount, data)
        discount.kind = kind
        if code:
            existing = db.execute(select(DiscountCode).where(DiscountCode.discount_id == discount.id)
                                  .order_by(DiscountCode.id)).scalars().first()
            if existing is None:
                db.add(DiscountCode(discount_id=discount.id, code=code))
            elif existing.code != code:
                changed["code"] = (existing.code, code)
                existing.code = code
        if changed:
            audit(db, me, "discount.update", "discount", discount.id, before={k: v[0] for k, v in changed.items()},
                  after={k: v[1] for k, v in changed.items()})
    db.commit()
    return discount


@router.post("/discounts/new")
def discount_new(request: Request, form: FormData = Depends(posted), me: Account = Depends(require("coupon.manage")),
                 db: Session = Depends(get_db)):
    try:
        discount = _save_discount(db, me, None, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/discounts/new")
    flash(request, "Discount saved.")
    return redirect(f"/discounts/{discount.id}")


def _discount(db, discount_id) -> Discount:
    discount = db.get(Discount, discount_id)
    if discount is None:
        raise not_found("discount")
    return discount


@router.get("/discounts/{discount_id}", response_class=HTMLResponse)
def discount_detail(request: Request, discount_id: int, me: Account = Depends(require(VIEW)),
                    db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    orders = [tuple(r) for r in db.execute(
        select(Order, Account).join(OrderDiscount, OrderDiscount.order_id == Order.id)
        .join(Account, Account.id == Order.account_id)
        .where(OrderDiscount.discount_id == discount.id).order_by(Order.id.desc()).limit(50)).all()]
    code = db.execute(select(DiscountCode.code).where(DiscountCode.discount_id == discount.id)
                      .order_by(DiscountCode.id)).scalars().first()
    values = {f.name: getattr(discount, f.name, None) for f in discount_fields() if f.name != "code"}
    values["code"] = code or ""
    return page(request, "discount_edit.html", me=me, discount=discount, fields=discount_fields(), values=values,
                uses=sales.discount_uses(db, discount.id), code=code,
                discount_items=sales.discount_items(db, discount.id), people=sales.discount_people(db, discount.id),
                choices=items.sellable_items(db, "", limit=1000), orders=orders,
                groups=items.sellable_groups(db, {it.id for it in sales.discount_items(db, discount.id)}),
                categories=sales.discount_categories(db, discount.id), category_choices=sales.category_choices(db),
                audience=sales.discount_audience(db, discount.id), audience_rules=sales.AUDIENCE_RULES,
                audience_choices=sales.audience_choices(db), windows=[(w, sales.describe_window(w)) for w in
                                                                      sales.discount_windows(db, discount.id)],
                weekdays=sales.WEEKDAYS)


@router.post("/discounts/{discount_id}")
def discount_save(request: Request, discount_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    return run(request, db, f"/discounts/{discount_id}", lambda: _save_discount(db, me, discount, form),
               "Discount saved.")


@router.post("/discounts/{discount_id}/items/{action}")
def discount_items_change(request: Request, discount_id: int, action: str, form: FormData = Depends(posted),
                          me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    item_ids = _item_ids(form)

    def change():
        found = [db.get(Item, i) for i in item_ids]
        if not item_ids or None in found:
            raise ValidationError("Tick the items to add." if action == "add" else "Choose an item from the list.")
        for item in found:
            existing = db.get(DiscountItem, (discount.id, item.id))
            if action == "add":
                if existing is None:
                    db.add(DiscountItem(discount_id=discount.id, item_id=item.id, mode="include"))
            elif existing is not None:
                db.delete(existing)
            audit(db, me, f"discount.item_{'add' if action == 'add' else 'remove'}", "discount", discount.id,
                  after={"item": item.title})
        db.commit()
    if action not in ("add", "remove"):
        raise not_found("page")
    return run(request, db, f"/discounts/{discount_id}", change, "Saved.")


@router.post("/discounts/{discount_id}/people")
def discount_give(request: Request, discount_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    return run(request, db, f"/discounts/{discount_id}",
               lambda: sales.add_discount_person(db, me, discount, form.get("email") or ""),
               "Customer can now use this discount. Tell them the code, if there is one.")


@router.post("/discounts/{discount_id}/categories/{action}")
def discount_categories_change(request: Request, discount_id: int, action: str, form: FormData = Depends(posted),
                               me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    category_id = int_or_none(form.get("category_id"))
    if action == "add":
        change = lambda: sales.set_discount_category(db, me, discount, category_id, form.get("mode") or "include")
    elif action == "remove":
        change = lambda: sales.remove_discount_category(db, me, discount, category_id)
    else:
        raise not_found("page")
    return run(request, db, f"/discounts/{discount_id}", change, "Saved.")


@router.post("/discounts/{discount_id}/audience/{action}")
def discount_audience_change(request: Request, discount_id: int, action: str, form: FormData = Depends(posted),
                             me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    if action == "add":
        change = lambda: sales.add_discount_audience(db, me, discount, form)
    elif action == "remove":
        change = lambda: sales.remove_discount_audience(db, me, discount, int_or_none(form.get("rule_id")))
    else:
        raise not_found("page")
    return run(request, db, f"/discounts/{discount_id}", change, "Saved.")


@router.post("/discounts/{discount_id}/windows/{action}")
def discount_windows_change(request: Request, discount_id: int, action: str, form: FormData = Depends(posted),
                            me: Account = Depends(require("coupon.manage")), db: Session = Depends(get_db)):
    discount = _discount(db, discount_id)
    if action == "add":
        change = lambda: sales.add_discount_window(db, me, discount, form)
    elif action == "remove":
        change = lambda: sales.remove_discount_window(db, me, discount, int_or_none(form.get("window_id")))
    else:
        raise not_found("page")
    return run(request, db, f"/discounts/{discount_id}", change, "Saved.")

# ---------- shipments ----------

SHIPMENT_FIELDS = [
    Field("status", "Status", "choice", required=True, choices=SHIPMENT_STATUS),
    Field("tracking_number", "Tracking number", max=100),
    Field("shipped_on", "Sent on", "date"),
    Field("delivered_on", "Delivered on", "date"),
]


@router.get("/shipments", response_class=HTMLResponse)
def shipments_list(request: Request, status: str = "preparing", p: str = "1", me: Account = Depends(require(VIEW)),
                   db: Session = Depends(get_db)):
    paged = paginate(db, sales.shipments_query(status), p, scalars=False)
    counts = dict(db.execute(select(Shipment.status, func.count()).group_by(Shipment.status)).all())
    from app.models import OrderItem, Product
    waiting = db.execute(
        select(func.count(func.distinct(Order.id))).select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id).join(Product, Product.item_id == OrderItem.item_id)
        .where(Order.status == "paid", Order.id.not_in(select(Shipment.order_id)))).scalar_one()
    return page(request, "shipments_list.html", me=me, paged=paged, status=status, counts=counts, waiting=waiting,
                fields=SHIPMENT_FIELDS)


@router.post("/shipments/{shipment_id}")
def shipment_save(request: Request, shipment_id: int, form: FormData = Depends(posted),
                  me: Account = Depends(require("order.update")), db: Session = Depends(get_db)):
    shipment = db.get(Shipment, shipment_id)
    if shipment is None:
        raise not_found("shipment")
    back = form.get("back") if (form.get("back") or "").startswith("/") else "/shipments"
    return run(request, db, back, lambda: sales.update_shipment(db, me, shipment, parse(SHIPMENT_FIELDS, form)),
               "Shipment saved.")


@router.get("/shipments/waiting", response_class=HTMLResponse)
def shipments_waiting(request: Request, me: Account = Depends(require(VIEW)), db: Session = Depends(get_db)):
    from app.models import OrderItem, Product
    rows = [tuple(r) for r in db.execute(
        select(Order, Account).join(Account, Account.id == Order.account_id)
        .where(Order.status == "paid", Order.id.not_in(select(Shipment.order_id)),
               Order.id.in_(select(OrderItem.order_id).join(Product, Product.item_id == OrderItem.item_id)))
        .order_by(Order.created_at)).all()]
    return page(request, "shipments_waiting.html", me=me, rows=rows)


# ---------- carts ----------

@router.get("/carts", response_class=HTMLResponse)
def carts_list(request: Request, status: str = "open", p: str = "1", me: Account = Depends(require(VIEW)),
               db: Session = Depends(get_db)):
    stmt = select(Cart, Account).outerjoin(Account, Account.id == Cart.account_id)
    if status:
        stmt = stmt.where(Cart.status == status)
    paged = paginate(db, stmt.order_by(Cart.updated_at.desc()), p, scalars=False)
    ids = [c.id for c, _ in paged.rows] or [0]
    contents: dict[int, list[str]] = {}
    for cart_id, title in db.execute(select(CartItem.cart_id, Item.title).join(Item, Item.id == CartItem.item_id)
                                     .where(CartItem.cart_id.in_(ids))).all():
        contents.setdefault(cart_id, []).append(title)
    return page(request, "carts_list.html", me=me, paged=paged, contents=contents, status=status,
                stale_before=sales.now() - timedelta(days=1))

