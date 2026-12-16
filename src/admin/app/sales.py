"""Orders, payments, access (entitlements), discounts and shipments.

Rules:
- Orders come from the customer site. The admin can also record a sale made outside it (a bank
  transfer, cash at a workshop, or a free place), mark a stuck order as paid, cancel an unpaid
  order, and refund a paid one.
- Paying an order gives access to each item on it (txn_entitlement) and works out the revenue split
  (app/revenue.py). Access starts now. A renewal bought while access is still running extends it from
  the current end date, so nobody loses days by renewing early. This follows open question 13's
  likely answer and is easy to change in grant_access().
- A refund is an amount in the order's currency, with a reason and the gateway's reference, kept as its
  own dated row (txn_refund, 2026-12-09). A full refund marks the order refunded and reverses
  its revenue. Taking away access is a separate choice, made on the same form.
- Every change is written to the order's status history and to the admin activity log.
- A checkout that is never paid is an abandoned checkout, as on most shops (business answer,
  2026-12-08): kept for history, closed, and off the main Orders list, which shows paid and refunded
  orders unless asked for others. An unpaid checkout closes after the hours set in Settings > Lists
  (cfg_setting checkout_close_hours). Staff can still mark one paid, after checking with the gateway.
"""

from __future__ import annotations

import calendar
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import pricing
from app.content import ValidationError
from app.fmt import cur
from app.models import (
    Account, AccountRole, Collection, DimCategory, DimCountry, DimIntentDimension, DimLearningState, Discount,
    DiscountAccount, DiscountAudience, DiscountCategory, DiscountItem, DiscountWindow, DeliveryAddress, Entitlement, Item, Order,
    OrderDiscount,
    OrderItem, OrderStatusLog, Payment, Price, Profile, Refund, Setting, Shipment,
)
from app.web import audit

# How an order was paid (txn_payment.gateway): the old site's gateways, and the ways a sale is recorded here.
GATEWAYS = {"paypal": "PayPal", "razorpay": "Razorpay", "payumoney": "PayUmoney", "bank_transfer": "Bank transfer",
            "offline": "Recorded here", "manual": "Marked paid here", "free": "Free"}

UNPAID = ("initiated", "failed", "abandoned")
OPEN_CHECKOUT = ("initiated",)
NOT_PAID = ("initiated", "abandoned")  # the Unpaid tab: a checkout never completed, or still open
COMPLETED = ("paid", "refunded")


def came_to_nothing():
    """An order with nothing to pay: total 0 in rupees and in dollars (a free workshop sign-up, a free place
    recorded here, the old site's free sign-ups, a 100%-off coupon)."""
    return and_(Order.total_inr == 0, func.coalesce(Order.total_usd, 0) == 0)


def free_order():
    """A completed order that came to nothing: Free, kept apart from Paid (review, 2026-12-13). Worked out
    from the totals, so no stored status changes."""
    return and_(Order.status.in_(COMPLETED), came_to_nothing())


def paid_for():
    """A completed order that took money: a sale. Paid or refunded, and not free."""
    return and_(Order.status.in_(COMPLETED), ~came_to_nothing())


def is_free(order: Order) -> bool:
    return order.status in COMPLETED and not Decimal(order.total_inr or 0) and not Decimal(order.total_usd or 0)
CURRENCIES = {"INR": "Rupees (₹)", "USD": "Dollars ($)"}
CHECKOUT_HOURS = "checkout_close_hours"
DEFAULT_CHECKOUT_HOURS = 24


def checkout_hours(db: Session) -> int:
    """How many hours an unpaid checkout stays open before it counts as abandoned."""
    setting = db.get(Setting, CHECKOUT_HOURS)
    return setting.int_value if setting and setting.int_value else DEFAULT_CHECKOUT_HOURS


def set_checkout_hours(db: Session, actor: Account, hours: int | None) -> None:
    if hours is None or not 1 <= hours <= 720:
        raise ValidationError("Enter a number of hours from 1 to 720 (30 days).")
    setting = db.get(Setting, CHECKOUT_HOURS) or Setting(code=CHECKOUT_HOURS)
    before = setting.int_value
    setting.int_value, setting.updated_by, setting.updated_at = hours, actor.id, now()
    db.add(setting)
    audit(db, actor, "setting.update", "setting", None, before={CHECKOUT_HOURS: before}, after={CHECKOUT_HOURS: hours})
    db.commit()


def stale_checkouts(db: Session):
    """Unpaid checkouts older than the time limit: they can't complete now."""
    limit = now() - timedelta(hours=checkout_hours(db))
    return select(Order).where(Order.status.in_(OPEN_CHECKOUT), Order.created_at < limit)


def close_stale_checkouts(db: Session, actor: Account | None = None) -> int:
    """Past the time limit, an open checkout becomes abandoned. The Orders list does this itself as it
    opens (actor None: the site did it, as the order's history says)."""
    orders = list(db.execute(stale_checkouts(db)).scalars())
    for order in orders:
        log_status(db, order, "abandoned", actor)
    if orders and actor is not None:
        audit(db, actor, "order.close_abandoned", "order", None, after={"count": len(orders)})
    db.commit()
    return len(orders)


def now() -> datetime:
    return datetime.utcnow()


def add_period(start: datetime, value: int | None, unit: str | None) -> datetime | None:
    if unit in (None, "lifetime") or not value:
        return None
    if unit == "days":
        return start + timedelta(days=value)
    months = value * (12 if unit == "years" else 1)
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))


def new_order_number(db: Session) -> str:
    while True:
        number = f"NS-{now():%Y%m%d}-{secrets.token_hex(3).upper()}"
        if not db.execute(select(Order.id).where(Order.order_number == number)).first():
            return number


def log_status(db: Session, order: Order, to_status: str, actor: Account | None) -> None:
    db.add(OrderStatusLog(order_id=order.id, from_status=order.status, to_status=to_status,
                          actor_id=actor.id if actor else None, created_at=now()))
    order.status = to_status
    order.updated_at = now()


def order_total(order: Order) -> Decimal:
    return Decimal((order.total_usd if order.currency == "USD" else order.total_inr) or 0)


def order_refunded(order: Order) -> Decimal:
    return Decimal((order.refunded_usd if order.currency == "USD" else order.refunded_inr) or 0)


# ---------- lists ----------

def orders_query(q: str = "", status: str = "", currency: str = "", date_from: date | None = None,
                 date_to: date | None = None, account_id: int | None = None, gateway: str = "",
                 country_id: int | None = None):
    stmt = select(Order, Account).join(Account, Account.id == Order.account_id)
    if country_id:  # the customer's country, from their profile (review, 2026-12-13)
        stmt = stmt.where(Order.account_id.in_(select(Profile.account_id).where(Profile.country_id == country_id)))
    paid_by = select(Payment.order_id)
    if gateway == "free":  # the old site's free sign-ups have no payment at all
        stmt = stmt.where(or_(Order.id.in_(paid_by.where(Payment.gateway == "free")),
                              and_(Order.id.not_in(paid_by), Order.total_inr == 0,
                                   func.coalesce(Order.total_usd, 0) == 0)))
    elif gateway == "other":
        stmt = stmt.where(Order.id.in_(paid_by.where(Payment.gateway.not_in(list(GATEWAYS)))))
    elif gateway in GATEWAYS:
        stmt = stmt.where(Order.id.in_(paid_by.where(Payment.gateway == gateway)))
    if q.strip():
        like = f"%{q.strip()}%"
        # ... or a class (or anything bought) by its name, deleted ones too (review, 2026-12-13)
        bought = select(OrderItem.order_id).join(Item, Item.id == OrderItem.item_id).where(Item.title.like(like))
        stmt = stmt.where(or_(Order.order_number.like(like), Account.email.like(like), Order.id.in_(bought)))
    # All (the default), Paid, Free, Unpaid, Refunded, Payment failed (reviews, 2026-12-13)
    if status == "unpaid":
        stmt = stmt.where(Order.status.in_(NOT_PAID))
    elif status == "paid":
        stmt = stmt.where(Order.status == "paid", ~came_to_nothing())
    elif status == "free":
        stmt = stmt.where(free_order())
    elif status in ("refunded", "failed"):
        stmt = stmt.where(Order.status == status)
    if currency in CURRENCIES:
        stmt = stmt.where(Order.currency == currency)
    if date_from:
        stmt = stmt.where(Order.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Order.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    if account_id:
        stmt = stmt.where(Order.account_id == account_id)
    return stmt.order_by(Order.created_at.desc(), Order.id.desc())


def gateway_label(code: str | None) -> str:
    return GATEWAYS.get(code or "", (code or "").replace("_", " ").capitalize())


def paid_through(db: Session, order_ids: list[int]) -> dict[int, str]:
    """How each order was paid: its first completed (or refunded) payment's gateway."""
    result: dict[int, str] = {}
    for order_id, gateway in db.execute(select(Payment.order_id, Payment.gateway)
                                        .where(Payment.order_id.in_(order_ids or [0]),
                                               Payment.status.in_(("completed", "refunded")))
                                        .order_by(Payment.id)).all():
        result.setdefault(order_id, gateway_label(gateway))
    return result


def get_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise LookupError("order")
    return order


def order_lines(db: Session, order_id: int) -> list[tuple[OrderItem, Item]]:
    return [tuple(r) for r in db.execute(select(OrderItem, Item).join(Item, Item.id == OrderItem.item_id)
                                         .where(OrderItem.order_id == order_id).order_by(OrderItem.id)).all()]


def order_detail(db: Session, order: Order) -> dict:
    from app import revenue
    history = [tuple(r) for r in db.execute(
        select(OrderStatusLog, Account).outerjoin(Account, Account.id == OrderStatusLog.actor_id)
        .where(OrderStatusLog.order_id == order.id).order_by(OrderStatusLog.created_at, OrderStatusLog.id)).all()]
    lines = order_lines(db, order.id)
    line_ids = [l.id for l, _ in lines] or [0]
    return {
        "order": order,
        "customer": db.get(Account, order.account_id),
        "profile": db.get(Profile, order.account_id),
        "lines": lines,
        "payments": list(db.execute(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id)).scalars()),
        "refunds": list(db.execute(select(Refund, Account).outerjoin(Account, Account.id == Refund.actor_id)
                                   .where(Refund.order_id == order.id).order_by(Refund.created_at, Refund.id)).all()),
        "history": history,
        "discounts": list(db.execute(select(OrderDiscount, Discount).join(Discount, Discount.id == OrderDiscount.discount_id)
                                     .where(OrderDiscount.order_id == order.id)).all()),
        "address": db.get(DeliveryAddress, order.delivery_address_id) if order.delivery_address_id else None,
        "shipments": list(db.execute(select(Shipment).where(Shipment.order_id == order.id)
                                     .order_by(Shipment.id)).scalars()),
        "access": [tuple(r) for r in db.execute(
            select(Entitlement, Item).join(Item, Item.id == Entitlement.item_id)
            .where(Entitlement.order_item_id.in_(line_ids))).all()],
        "revenue": (entries := revenue.entries_for_lines(db, line_ids)),
        "class_titles": revenue.class_titles(db, entries),
        "total": order_total(order),
        "refunded": order_refunded(order),
    }


# ---------- access ----------

def grant_access(db: Session, account_id: int, item_id: int, order_item: OrderItem | None,
                 value: int | None, unit: str | None, start: datetime | None = None) -> Entitlement:
    start = start or now()
    current = db.execute(select(Entitlement).where(
        Entitlement.account_id == account_id, Entitlement.item_id == item_id, Entitlement.status == "active",
        or_(Entitlement.access_end.is_(None), Entitlement.access_end > start))
        .order_by(Entitlement.access_end.desc())).scalars().first()
    if current is not None and current.access_end is None:
        begin = start      # lifetime access already: record the purchase, end stays open
    elif current is not None:
        begin = current.access_end
    else:
        begin = start
    end = add_period(begin, value, unit)
    entitlement = Entitlement(account_id=account_id, item_id=item_id, order_item_id=order_item.id if order_item else None,
                              access_start=start, access_end=end, status="active", created_at=now())
    db.add(entitlement)
    return entitlement


def grant_ticket(db: Session, account_id: int, line: OrderItem) -> Entitlement:
    """A workshop ticket (2026-12-09): from now, through the workshop, and its recordings for
    the ticket's period after the workshop ends, or after today if it is bought once the workshop is over.
    Recordings for life: no end."""
    start = now()
    collection = db.get(Collection, line.item_id)
    over = (collection.ends_at or collection.starts_at) if collection else None
    end = add_period(max(start, over) if over else start, line.validity_value, line.validity_unit)
    entitlement = Entitlement(account_id=account_id, item_id=line.item_id, order_item_id=line.id,
                              access_start=start, access_end=end, status="active", created_at=now())
    db.add(entitlement)
    return entitlement


def _pay(db: Session, order: Order, actor: Account, gateway: str, reference: str | None) -> None:
    from app import bundles, revenue
    for line, _ in order_lines(db, order.id):
        bundles.check_sellable(db, line.item_id)
    amount = order_total(order)
    db.add(Payment(order_id=order.id, gateway=gateway, gateway_payment_id=reference or None, status="completed",
                   amount=amount, currency=order.currency, created_at=now()))
    log_status(db, order, "paid", actor)
    db.flush()
    for line, _ in order_lines(db, order.id):
        price = db.get(Price, line.price_id) if line.price_id else None
        if price is not None and price.access_model == "ticket":
            grant_ticket(db, order.account_id, line)
        elif bundles.is_bundle_kind(db, line.item_id):
            bundles.grant(db, order.account_id, line.item_id, line, line.validity_value, line.validity_unit)
        else:
            grant_access(db, order.account_id, line.item_id, line, line.validity_value, line.validity_unit)
    db.flush()
    for line, _ in order_lines(db, order.id):
        revenue.calculate_entry(db, line, order)


def customer_by_email(db: Session, email: str) -> Account:
    email = (email or "").strip().lower()
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None:
        raise ValidationError("No customer has that email address. Add them on the Customers page first.")
    return account


def record_offline_sale(db: Session, actor: Account, data: dict) -> Order:
    """data: email, item_id, price_kind (fresh/renewal), currency, amount (optional), reference, free (bool)."""
    account = customer_by_email(db, data["email"])
    item = db.get(Item, data["item_id"]) if data.get("item_id") else None
    if item is None or item.deleted_at is not None:
        raise ValidationError("Choose what was bought from the list.")
    currency = data.get("currency") or "INR"
    kind = data.get("price_kind") or "fresh"
    prices = pricing.active_prices(db, item.id)
    price = next((p for p in prices if p.price_kind == kind), None) or next(
        (p for p in prices if p.price_kind == "fresh"), None)
    if price is None:
        raise ValidationError("This item has no price, so the length of access is unknown. Set a price first.")
    if data.get("free"):
        amount = Decimal("0")
    elif data.get("amount") is not None:
        amount = Decimal(data["amount"])
    else:
        listed = price.price_usd if currency == "USD" else price.price_inr
        if listed is None:
            raise ValidationError("This item has no dollar price. Enter the amount paid.")
        amount = Decimal(listed)
    inr_amount = amount if currency == "INR" else Decimal("0")
    usd_amount = amount if currency == "USD" else None
    order = Order(account_id=account.id, order_number=new_order_number(db), status="initiated", currency=currency,
                  subtotal_inr=inr_amount, subtotal_usd=usd_amount, total_inr=inr_amount, total_usd=usd_amount,
                  created_at=now(), updated_at=now())
    db.add(order)
    db.flush()
    db.add(OrderStatusLog(order_id=order.id, from_status=None, to_status="initiated", actor_id=actor.id,
                          created_at=now()))
    line = OrderItem(order_id=order.id, item_id=item.id, price_id=price.id, price_kind=kind, quantity=1,
                     unit_price_inr=inr_amount, unit_price_usd=usd_amount, line_total_inr=inr_amount,
                     line_total_usd=usd_amount, validity_value=price.validity_value,
                     validity_unit=price.validity_unit)
    db.add(line)
    db.flush()
    _pay(db, order, actor, "free" if data.get("free") else "offline", data.get("reference"))
    audit(db, actor, "order.offline_sale", "order", order.id,
          after={"customer": account.email, "item": item.title, "amount": cur(amount, currency, 2),
                 "reference": data.get("reference")})
    db.commit()
    return order


def mark_paid(db: Session, order: Order, actor: Account, reference: str | None) -> None:
    if order.status not in UNPAID:
        raise ValidationError("Only an unpaid order can be marked as paid.")
    if not (reference or "").strip():
        raise ValidationError("Enter the payment reference, so finance can match it.")
    _pay(db, order, actor, "manual", reference.strip()[:100])
    audit(db, actor, "order.mark_paid", "order", order.id, after={"reference": reference})
    db.commit()


def cancel(db: Session, order: Order, actor: Account) -> None:
    if order.status not in ("initiated", "failed"):
        raise ValidationError("Only an order waiting for payment, or whose payment failed, can be closed as not "
                              "paid. Refund a paid order instead.")
    log_status(db, order, "abandoned", actor)  # Not paid; its history says who closed it
    audit(db, actor, "order.cancel", "order", order.id)
    db.commit()


def refund(db: Session, order: Order, actor: Account, amount: Decimal | None, take_access: bool,
           reason: str | None = None, reference: str | None = None) -> None:
    """Record a refund: its own row (txn_refund, dated now, with a reason) and the order's running total."""
    from app import revenue
    if order.status not in ("paid", "refunded"):
        raise ValidationError("Only a paid order can be refunded.")
    if is_free(order):
        raise ValidationError("A free order has nothing to refund. To end its access, take the access away.")
    reason, reference = (reason or "").strip(), (reference or "").strip()
    if not reason:
        raise ValidationError("Please say why the order is refunded.")
    if len(reason) > 500:
        raise ValidationError("Please keep the reason to 500 characters.")
    if len(reference) > 100:
        raise ValidationError("Please keep the refund reference to 100 characters.")
    total, already = order_total(order), order_refunded(order)
    left = total - already
    if amount is None:
        amount = left
    if amount <= 0:
        raise ValidationError("Enter an amount more than zero.")
    if amount > left:
        raise ValidationError(f"That is more than is left to refund ({cur(left, order.currency, 2)}).")
    if order.currency == "USD":
        order.refunded_usd = Decimal(order.refunded_usd or 0) + amount
    else:
        order.refunded_inr = Decimal(order.refunded_inr or 0) + amount
    db.add(Refund(order_id=order.id, amount=amount, currency=order.currency, reason=reason,
                  reference=reference or None, took_access=take_access, actor_id=actor.id, created_at=now()))
    full = already + amount >= total
    if full and order.status != "refunded":
        log_status(db, order, "refunded", actor)
        for payment in db.execute(select(Payment).where(Payment.order_id == order.id,
                                                        Payment.status == "completed")).scalars():
            payment.status = "refunded"
        revenue.reverse_for_order(db, order)
    order.updated_at = now()
    if take_access:
        line_ids = [l.id for l, _ in order_lines(db, order.id)]
        for entitlement in db.execute(select(Entitlement).where(Entitlement.order_item_id.in_(line_ids or [0]),
                                                                Entitlement.status == "active")).scalars():
            entitlement.status = "revoked"
            entitlement.revoked_by = actor.id
    audit(db, actor, "order.refund", "order", order.id,
          after={"amount": cur(amount, order.currency, 2), "full": full, "access_taken_away": take_access,
                 "reason": reason, "reference": reference or None})
    db.commit()


# ---------- access screens ----------

def access_query(q: str = "", state: str = "", ending_days: int | None = None, account_id: int | None = None):
    stmt = (select(Entitlement, Account, Item).join(Account, Account.id == Entitlement.account_id)
            .join(Item, Item.id == Entitlement.item_id))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Account.email.like(like), Item.title.like(like)))
    t = now()
    if state == "active":
        stmt = stmt.where(Entitlement.status == "active",
                          or_(Entitlement.access_end.is_(None), Entitlement.access_end > t))
    elif state == "ended":
        stmt = stmt.where(or_(Entitlement.status == "expired",
                              (Entitlement.status == "active") & (Entitlement.access_end <= t)))
    elif state == "revoked":
        stmt = stmt.where(Entitlement.status == "revoked")
    if ending_days:
        stmt = stmt.where(Entitlement.status == "active", Entitlement.access_end > t,
                          Entitlement.access_end <= t + timedelta(days=ending_days))
    if account_id:
        stmt = stmt.where(Entitlement.account_id == account_id)
    return stmt.order_by(Entitlement.created_at.desc(), Entitlement.id.desc())


def access_state(entitlement: Entitlement) -> str:
    if entitlement.status == "revoked":
        return "revoked"
    if entitlement.status == "expired" or (entitlement.access_end and entitlement.access_end <= now()):
        return "expired"
    return "active"


def give_access(db: Session, actor: Account, email: str, item_id: int | None, end: date | None, reason: str) -> Entitlement:
    account = customer_by_email(db, email)
    item = db.get(Item, item_id) if item_id else None
    if item is None:
        raise ValidationError("Choose what to give access to.")
    if not (reason or "").strip():
        raise ValidationError("Say why access is being given, for the record.")
    if end is not None and end <= now().date():
        raise ValidationError("The end date must be in the future. Leave it empty for access for life.")
    entitlement = Entitlement(account_id=account.id, item_id=item.id, order_item_id=None, access_start=now(),
                              access_end=datetime.combine(end, datetime.min.time()) if end else None,
                              status="active", created_at=now())
    db.add(entitlement)
    db.flush()
    audit(db, actor, "access.give", "entitlement", entitlement.id,
          after={"customer": account.email, "item": item.title, "ends": end, "reason": reason.strip()[:200]})
    db.commit()
    return entitlement


def extend_access(db: Session, actor: Account, entitlement: Entitlement, end: date | None, reason: str) -> None:
    if not (reason or "").strip():
        raise ValidationError("Say why access is being changed, for the record.")
    before = entitlement.access_end
    entitlement.access_end = datetime.combine(end, datetime.min.time()) if end else None
    if entitlement.status in ("expired", "revoked") and (end is None or entitlement.access_end > now()):
        entitlement.status = "active"
        entitlement.revoked_by = None
    audit(db, actor, "access.change", "entitlement", entitlement.id, before={"ends": before},
          after={"ends": entitlement.access_end, "reason": reason.strip()[:200]})
    db.commit()


def take_access(db: Session, actor: Account, entitlement: Entitlement, reason: str) -> None:
    if not (reason or "").strip():
        raise ValidationError("Say why access is being taken away, for the record.")
    entitlement.status = "revoked"
    entitlement.revoked_by = actor.id
    audit(db, actor, "access.take_away", "entitlement", entitlement.id, after={"reason": reason.strip()[:200]})
    db.commit()


def close_ended_access(db: Session, actor: Account) -> int:
    """Mark access whose end date has passed as ended. The site already treats it as ended."""
    rows = list(db.execute(select(Entitlement).where(Entitlement.status == "active",
                                                     Entitlement.access_end <= now())).scalars())
    for entitlement in rows:
        entitlement.status = "expired"
    if rows:
        audit(db, actor, "access.close_ended", "entitlement", None, after={"count": len(rows)})
    db.commit()
    return len(rows)


# ---------- discounts ----------

def discount_uses(db: Session, discount_id: int) -> int:
    """Orders that used the discount and were paid or refunded."""
    return db.execute(select(func.count(func.distinct(OrderDiscount.order_id)))
                      .join(Order, Order.id == OrderDiscount.order_id)
                      .where(OrderDiscount.discount_id == discount_id,
                             Order.status.in_(("paid", "refunded")))).scalar_one()


def check_discount(data: dict) -> None:
    if data["effect_type"] == "percent_off":
        if data.get("value_percent") is None:
            raise ValidationError("Enter the percentage off.")
        if not (0 < data["value_percent"] <= 100):
            raise ValidationError("The percentage must be between 1 and 100.")
    else:
        if data.get("value_inr") is None:
            raise ValidationError("Enter the amount off in rupees. Add dollars too if it should work in USD.")
    if data.get("valid_from") and data.get("valid_to") and data["valid_to"] <= data["valid_from"]:
        raise ValidationError("The end date must be after the start date.")
    if data.get("max_uses_per_account") and data.get("max_uses_total") \
            and data["max_uses_per_account"] > data["max_uses_total"]:
        raise ValidationError("Uses per customer can't be more than uses in all.")


def discount_items(db: Session, discount_id: int) -> list[Item]:
    return list(db.execute(select(Item).join(DiscountItem, DiscountItem.item_id == Item.id)
                           .where(DiscountItem.discount_id == discount_id, DiscountItem.mode == "include")
                           .order_by(Item.title)).scalars())


def discount_people(db: Session, discount_id: int) -> list[Account]:
    return list(db.execute(select(Account).join(DiscountAccount, DiscountAccount.account_id == Account.id)
                           .where(DiscountAccount.discount_id == discount_id).order_by(Account.email)).scalars())


def add_discount_person(db: Session, actor: Account, discount: Discount, email: str) -> None:
    account = customer_by_email(db, email)
    if db.get(DiscountAccount, (discount.id, account.id)) is not None:
        raise ValidationError("That customer can already use this discount.")
    db.add(DiscountAccount(discount_id=discount.id, account_id=account.id, added_by=actor.id))
    audit(db, actor, "discount.give", "discount", discount.id, after={"customer": account.email})
    db.commit()


# Categories it covers or leaves out (txn_discount_category).

def discount_categories(db: Session, discount_id: int) -> list[tuple[DimCategory, str]]:
    return [tuple(r) for r in db.execute(
        select(DimCategory, DiscountCategory.mode).join(DiscountCategory, DiscountCategory.category_id == DimCategory.id)
        .where(DiscountCategory.discount_id == discount_id).order_by(DiscountCategory.mode, DimCategory.label)).all()]


def category_choices(db: Session) -> list[DimCategory]:
    return list(db.execute(select(DimCategory).where(DimCategory.is_active.is_(True))
                           .order_by(DimCategory.domain, DimCategory.label)).scalars())


def set_discount_category(db: Session, actor: Account, discount: Discount, category_id: int | None, mode: str) -> None:
    category = db.get(DimCategory, category_id) if category_id else None
    if category is None:
        raise ValidationError("Choose a category from the list.")
    if mode not in ("include", "exclude"):
        raise ValidationError("Choose whether the category is covered or left out.")
    existing = db.get(DiscountCategory, (discount.id, category.id))
    if existing is not None and existing.mode == mode:
        raise ValidationError("The discount already has that category.")
    if existing is None:
        db.add(DiscountCategory(discount_id=discount.id, category_id=category.id, mode=mode))
    else:
        existing.mode = mode
    audit(db, actor, "discount.category_add", "discount", discount.id, after={"category": category.label, "mode": mode})
    db.commit()


def remove_discount_category(db: Session, actor: Account, discount: Discount, category_id: int | None) -> None:
    existing = db.get(DiscountCategory, (discount.id, category_id)) if category_id else None
    if existing is None:
        raise ValidationError("The discount doesn't have that category.")
    category = db.get(DimCategory, category_id)
    db.delete(existing)
    audit(db, actor, "discount.category_remove", "discount", discount.id, after={"category": category.label})
    db.commit()


# Rules about the customer (txn_discount_audience). Several rules must all hold.

AUDIENCE_RULES = {
    "new_customer": "New customers (no paid order yet)",
    "returning_customer": "Returning customers (at least one paid order)",
    "has_purchased_item": "Has bought an item",
    "has_not_purchased_item": "Has not bought an item",
    "profile_interest": "Shows an interest",
    "learning_state": "Is at a learning stage",
    "country": "Is in a country",
}


def audience_choices(db: Session) -> dict:
    return {
        "dimensions": list(db.execute(select(DimIntentDimension).where(DimIntentDimension.is_active.is_(True))
                                      .order_by(DimIntentDimension.name)).scalars()),
        "states": list(db.execute(select(DimLearningState).where(DimLearningState.is_active.is_(True))
                                  .order_by(DimLearningState.state_no)).scalars()),
        "countries": list(db.execute(select(DimCountry).where(DimCountry.is_active.is_(True))
                                     .order_by(DimCountry.name)).scalars()),
    }


def describe_audience(db: Session, rule: DiscountAudience) -> str:
    """The rule in words, for the discount page and the history."""
    if rule.rule in ("has_purchased_item", "has_not_purchased_item"):
        item = db.get(Item, rule.item_id) if rule.item_id else None
        return f"{'Has' if rule.rule == 'has_purchased_item' else 'Has not'} bought {item.title if item else 'an item'}"
    if rule.rule == "profile_interest":
        dim = db.execute(select(DimIntentDimension.name).where(DimIntentDimension.code == rule.dimension_code)).scalar()
        return f"Interest in {dim or rule.dimension_code}: {rule.value_code}"
    if rule.rule == "learning_state":
        name = db.execute(select(DimLearningState.name).where(DimLearningState.code == rule.value_code)).scalar()
        return f"At the learning stage {name or rule.value_code}"
    if rule.rule == "country":
        name = db.execute(select(DimCountry.name).where(DimCountry.alpha_2 == rule.value_code)).scalar()
        return f"In {name or rule.value_code}"
    return AUDIENCE_RULES.get(rule.rule, rule.rule)


def discount_audience(db: Session, discount_id: int) -> list[tuple[DiscountAudience, str]]:
    rules = db.execute(select(DiscountAudience).where(DiscountAudience.discount_id == discount_id)
                       .order_by(DiscountAudience.id)).scalars()
    return [(r, describe_audience(db, r)) for r in rules]


def add_discount_audience(db: Session, actor: Account, discount: Discount, form) -> None:
    """form: rule, and the value that rule needs: item_id, dimension_code and value, state, or country."""
    rule = (form.get("rule") or "").strip()
    if rule not in AUDIENCE_RULES:
        raise ValidationError("Choose a rule.")
    row = DiscountAudience(discount_id=discount.id, rule=rule)
    if rule in ("has_purchased_item", "has_not_purchased_item"):
        item_id = int(form.get("item_id")) if str(form.get("item_id") or "").isdigit() else None
        item = db.get(Item, item_id) if item_id else None
        if item is None:
            raise ValidationError("Choose the item the rule is about.")
        row.item_id = item.id
    elif rule == "profile_interest":
        code, value = (form.get("dimension_code") or "").strip(), (form.get("value") or "").strip().lower()
        if not db.execute(select(DimIntentDimension.id).where(DimIntentDimension.code == code)).first():
            raise ValidationError("Choose the kind of interest.")
        if not value or len(value) > 120:
            raise ValidationError("Type the interest to match, for example mohiniyattam.")
        row.dimension_code, row.value_code = code, value
    elif rule == "learning_state":
        code = (form.get("state") or "").strip()
        if not db.execute(select(DimLearningState.id).where(DimLearningState.code == code)).first():
            raise ValidationError("Choose the learning stage.")
        row.dimension_code, row.value_code = "learning_state", code
    elif rule == "country":
        code = (form.get("country") or "").strip().upper()
        if not db.execute(select(DimCountry.id).where(DimCountry.alpha_2 == code)).first():
            raise ValidationError("Choose the country.")
        row.dimension_code, row.value_code = "country", code
    existing = list(db.execute(select(DiscountAudience).where(DiscountAudience.discount_id == discount.id)).scalars())
    if any((r.rule, r.item_id, r.dimension_code, r.value_code) == (row.rule, row.item_id, row.dimension_code,
                                                                 row.value_code) for r in existing):
        raise ValidationError("The discount already has that rule.")
    clash = {"new_customer": "returning_customer", "returning_customer": "new_customer"}.get(rule)
    if clash and any(r.rule == clash for r in existing):
        raise ValidationError("A customer can't be both new and returning. Remove the other rule first.")
    if row.item_id and any(r.item_id == row.item_id and r.rule != rule for r in existing):
        raise ValidationError("The discount already has the opposite rule for that item.")
    db.add(row)
    audit(db, actor, "discount.audience_add", "discount", discount.id, after={"rule": describe_audience(db, row)})
    db.commit()


def remove_discount_audience(db: Session, actor: Account, discount: Discount, rule_id: int | None) -> None:
    row = db.get(DiscountAudience, rule_id) if rule_id else None
    if row is None or row.discount_id != discount.id:
        raise ValidationError("The discount doesn't have that rule.")
    words = describe_audience(db, row)
    db.delete(row)
    audit(db, actor, "discount.audience_remove", "discount", discount.id, after={"rule": words})
    db.commit()


# When in the week it works (txn_discount_window), in India time.

WEEKDAYS = [(1, "Mon"), (2, "Tue"), (4, "Wed"), (8, "Thu"), (16, "Fri"), (32, "Sat"), (64, "Sun")]


def describe_window(window: DiscountWindow) -> str:
    days = "Every day" if window.weekdays == 127 else ", ".join(n for bit, n in WEEKDAYS if window.weekdays & bit)
    return f"{days}, {window.start_time:%H:%M} to {window.end_time:%H:%M}"


def discount_windows(db: Session, discount_id: int) -> list[DiscountWindow]:
    return list(db.execute(select(DiscountWindow).where(DiscountWindow.discount_id == discount_id)
                           .order_by(DiscountWindow.id)).scalars())


def _clock(value: str, label: str) -> time:
    try:
        return datetime.strptime((value or "").strip()[:5], "%H:%M").time()
    except ValueError:
        raise ValidationError(f"Enter the {label} time, for example 18:00.") from None


def add_discount_window(db: Session, actor: Account, discount: Discount, form) -> None:
    """form: day (one value per ticked weekday: 1, 2, 4 ... 64), start, end."""
    days = 0
    for value in form.getlist("day"):
        if str(value).isdigit() and int(value) in dict(WEEKDAYS):
            days |= int(value)
    if not days:
        raise ValidationError("Tick at least one day.")
    start, end = _clock(form.get("start"), "start"), _clock(form.get("end"), "end")
    if end == time(23, 59):
        end = time(23, 59, 59)
    if end <= start:
        raise ValidationError("The end time must be after the start time. A window can't cross midnight; "
                              "add two windows instead.")
    window = DiscountWindow(discount_id=discount.id, weekdays=days, start_time=start, end_time=end)
    db.add(window)
    audit(db, actor, "discount.window_add", "discount", discount.id, after={"window": describe_window(window)})
    db.commit()


def remove_discount_window(db: Session, actor: Account, discount: Discount, window_id: int | None) -> None:
    window = db.get(DiscountWindow, window_id) if window_id else None
    if window is None or window.discount_id != discount.id:
        raise ValidationError("The discount doesn't have that time.")
    words = describe_window(window)
    db.delete(window)
    audit(db, actor, "discount.window_remove", "discount", discount.id, after={"window": words})
    db.commit()

# ---------- shipments ----------

def shipments_query(status: str = ""):
    stmt = (select(Shipment, Order, Account).join(Order, Order.id == Shipment.order_id)
            .join(Account, Account.id == Order.account_id))
    if status:
        stmt = stmt.where(Shipment.status == status)
    return stmt.order_by(Shipment.id.desc())


def add_shipment(db: Session, actor: Account, order: Order) -> Shipment:
    if order.status != "paid":
        raise ValidationError("Only a paid order can be sent.")
    shipment = Shipment(order_id=order.id, address_id=order.delivery_address_id, status="preparing")
    db.add(shipment)
    db.flush()
    audit(db, actor, "shipment.add", "shipment", shipment.id, after={"order": order.order_number})
    db.commit()
    return shipment


def update_shipment(db: Session, actor: Account, shipment: Shipment, data: dict) -> None:
    if data["status"] in ("shipped", "delivered") and not data.get("shipped_on"):
        data["shipped_on"] = now().date()
    if data["status"] == "delivered" and not data.get("delivered_on"):
        data["delivered_on"] = now().date()
    if data.get("delivered_on") and data.get("shipped_on") and data["delivered_on"] < data["shipped_on"]:
        raise ValidationError("It can't be delivered before it was sent.")
    from app.publishing import india_now
    today = india_now().date()  # what already happened can't be later than today (review, 2026-12-16)
    if (data.get("shipped_on") or today) > today:
        raise ValidationError("The day it was sent can't be in the future.")
    if (data.get("delivered_on") or today) > today:
        raise ValidationError("The day it was delivered can't be in the future.")
    before = {k: getattr(shipment, k) for k in data}
    for key, value in data.items():
        setattr(shipment, key, value)
    audit(db, actor, "shipment.update", "shipment", shipment.id, before=before, after=data)
    db.commit()


def is_customer(db: Session, account_id: int) -> bool:
    return db.execute(select(AccountRole.role).where(AccountRole.account_id == account_id,
                                                     AccountRole.role == "customer",
                                                     AccountRole.revoked_at.is_(None))).first() is not None


def price_for(db: Session, item_id: int) -> Price | None:
    return pricing.fresh_price(db, item_id)
