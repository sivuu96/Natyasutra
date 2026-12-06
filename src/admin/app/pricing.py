"""Prices for anything that can be sold: classes, music albums, products.

Rules:
- A price is never changed in place. Saving makes the old rows inactive (valid_to = now) and adds
  new ones, so the history of what was charged is kept.
- Rupees are required for anything that is not free. Dollars are optional: without a dollar price,
  overseas customers can't buy the item.
- Access lasts for life ("pay once"), or for a number of days, months or years ("pay for a period").
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.content import ValidationError, log_change, require_choice
from app.fmt import inr, usd
from app.models import Account, Item, Price

ACCESS_LABELS = {
    "free": "Free",
    "pay_once": "Pay once, keep for life",
    "subscription": "Pay for a period, then renew",
}
PERIOD_UNITS = {"days": "Days", "months": "Months", "years": "Years"}
RENEWAL_MAX_DAYS = 365
MODEL_FOR_ACCESS = {"free": "free", "pay_once": "purchase", "subscription": "subscription"}


def active_prices(db: Session, item_id: int) -> list[Price]:
    return list(db.execute(
        select(Price).where(Price.item_id == item_id, Price.is_active.is_(True))
        .order_by(Price.price_kind, Price.id)
    ).scalars())


def price_history(db: Session, item_id: int, limit: int = 30) -> list[Price]:
    return list(db.execute(select(Price).where(Price.item_id == item_id)
                           .order_by(Price.valid_from.desc(), Price.id.desc()).limit(limit)).scalars())


def amounts(price: Price) -> str:
    text = inr(price.price_inr)
    if price.price_usd is not None:
        text += f" or {usd(price.price_usd)}"
    return text


def period_text(price: Price) -> str:
    unit = (price.validity_unit or "months").rstrip("s")
    value = price.validity_value or 1
    return f"{value} {unit}{'s' if value != 1 else ''}"


def price_text(price: Price | None) -> str:
    if price is None:
        return "No price yet"
    if price.access_model == "free":
        return "Free"
    if price.access_model == "purchase" or price.validity_unit == "lifetime":
        return f"{amounts(price)}, pay once"
    return f"{amounts(price)} for {period_text(price)}"


def _summary(prices: list[Price]) -> str:
    fresh = next((p for p in prices if p.price_kind == "fresh"), None)
    if fresh is None:
        return "No price yet"
    text = price_text(fresh)
    renewal = next((p for p in prices if p.price_kind == "renewal"), None)
    if renewal is not None:
        text += f", renew for {amounts(renewal)}"
    return text


def price_summary(db: Session, item_id: int) -> str:
    return _summary(active_prices(db, item_id))


def price_summaries(db: Session, item_ids: list[int]) -> dict[int, str]:
    """price_summary for a page of items, in one query."""
    by_item: dict[int, list[Price]] = {i: [] for i in item_ids}
    for price in db.execute(select(Price).where(Price.item_id.in_(item_ids or [0]), Price.is_active.is_(True))
                            .order_by(Price.price_kind, Price.id)).scalars():
        by_item[price.item_id].append(price)
    return {item_id: _summary(prices) for item_id, prices in by_item.items()}


def fresh_price(db: Session, item_id: int) -> Price | None:
    return next((p for p in active_prices(db, item_id) if p.price_kind == "fresh"), None)


def has_price(db: Session, item_id: int) -> bool:
    fresh = fresh_price(db, item_id)
    return fresh is not None and (fresh.access_model == "free" or Decimal(fresh.price_inr or 0) > 0)


def has_dollar_price(db: Session, item_id: int) -> bool:
    fresh = fresh_price(db, item_id)
    return fresh is not None and (fresh.access_model == "free" or fresh.price_usd is not None)


def money_input(value: str | None, label: str, required: bool) -> Decimal | None:
    text_value = (value or "").strip().replace(",", "")
    if not text_value:
        if required:
            raise ValidationError(f"Please enter the {label}.")
        return None
    try:
        amount = Decimal(text_value)
    except InvalidOperation:
        raise ValidationError(f"The {label} must be a number, for example 1500.")
    if amount < 0:
        raise ValidationError(f"The {label} can't be negative.")
    if amount >= Decimal("100000000"):
        raise ValidationError(f"The {label} is too large.")
    return amount.quantize(Decimal("0.01"))


def free_not_allowed(db: Session, item: Item) -> None:
    """A class is never free, in any section. Its lessons are on Vimeo and paid; its only free part is
    its trailers on YouTube. Free videos go on YouTube, in a free video playlist. Workshops and webinars
    can be free."""
    from app.models import Collection
    collection = db.get(Collection, item.id)
    if collection is None or collection.kind != "programme" or collection.format != "class":
        return
    raise ValidationError("A class can't be free. Its free part is its YouTube trailers; "
                          "free videos go in a free video playlist.")


def set_price(db: Session, item: Item, actor: Account, form: dict[str, str]) -> None:
    access = require_choice(form.get("access"), ACCESS_LABELS, "how customers pay")
    now = datetime.utcnow()
    before_text = price_summary(db, item.id)

    if access == "free":
        free_not_allowed(db, item)
        fresh_inr, fresh_usd = Decimal("0"), None
        validity_value, validity_unit = None, None
    else:
        fresh_inr = money_input(form.get("price"), "price", required=True)
        fresh_usd = money_input(form.get("price_usd"), "dollar price", required=False)
        if access == "pay_once":
            validity_value, validity_unit = None, "lifetime"
        else:
            value = (form.get("period_value") or "").strip()
            if not value.isdigit() or int(value) < 1 or int(value) > 3650:
                raise ValidationError("Please enter how long access lasts, for example 3.")
            unit = require_choice(form.get("period_unit"), PERIOD_UNITS, "a period unit")
            validity_value, validity_unit = int(value), unit
    renewal_inr = None if access == "free" else money_input(form.get("renewal_price"), "renewal price", required=False)
    renewal_usd = None if access == "free" else money_input(form.get("renewal_price_usd"), "dollar renewal price",
                                                            required=False)
    if renewal_usd is not None and renewal_inr is None:
        raise ValidationError("Enter the renewal price in rupees as well as in dollars.")
    renew_before = (form.get("renew_before") or "").strip()
    if renew_before and (not renew_before.isdigit() or int(renew_before) > RENEWAL_MAX_DAYS):
        raise ValidationError(f"Remind about renewal this many days before it ends, up to {RENEWAL_MAX_DAYS}.")
    renew_days = int(renew_before) if renew_before else None

    model = MODEL_FOR_ACCESS[access]
    db.execute(update(Price).where(Price.item_id == item.id, Price.is_active.is_(True))
               .values(is_active=False, valid_to=now))
    db.add(Price(item_id=item.id, access_model=model, price_kind="fresh", price_inr=fresh_inr,
                 price_usd=fresh_usd, validity_value=validity_value, validity_unit=validity_unit,
                 renew_before_days=renew_days, valid_from=now, is_active=True, created_by=actor.id))
    if renewal_inr is not None:
        db.add(Price(item_id=item.id, access_model=model, price_kind="renewal", price_inr=renewal_inr,
                     price_usd=renewal_usd, validity_value=validity_value, validity_unit=validity_unit,
                     renew_before_days=renew_days, valid_from=now, is_active=True, created_by=actor.id))
    db.flush()
    log_change(db, item, actor, {"price": (before_text, price_summary(db, item.id))})
    db.commit()
