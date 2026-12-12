"""Prices for anything that can be sold: classes, music albums, products.

Rules:
- A price is never changed in place. Saving makes the old rows inactive (valid_to = now) and adds
  new ones, so the history of what was charged is kept.
- Rupees are required for anything that is not free. Dollars are optional: without a dollar price,
  overseas customers can't buy the item.
- Access lasts for life ("pay once"), or for a number of days, months or years ("pay for a period").
- A workshop or webinar can be sold as a ticket ("pay to attend"): its live sessions, and its
  recordings for life or for a period after it ends (2026-12-09).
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
    "ticket": "Pay to attend (a ticket)",
}
PERIOD_UNITS = {"days": "Days", "months": "Months", "years": "Years"}
RENEWAL_MAX_DAYS = 365
MODEL_FOR_ACCESS = {"free": "free", "pay_once": "purchase", "subscription": "subscription", "ticket": "ticket"}
EVENT_FORMATS = ("workshop", "webinar")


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
    if not price.validity_value or price.validity_unit not in PERIOD_UNITS:
        return "a period not set yet"  # never guess one: the old site had some (review, 2026-12-09)
    unit, value = price.validity_unit.rstrip("s"), price.validity_value
    return f"{value} {unit}{'s' if value != 1 else ''}"


def price_text(price: Price | None) -> str:
    if price is None:
        return "No price yet"
    if price.access_model == "free":
        return "Free"
    if price.access_model == "ticket":
        if price.validity_unit in PERIOD_UNITS and price.validity_value:
            return f"Ticket {amounts(price)}, recordings for {period_text(price)} after"
        return f"Ticket {amounts(price)}, recordings for life"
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
        if (renewal.validity_value and renewal.validity_unit not in (None, "lifetime")
                and (renewal.validity_value, renewal.validity_unit) != (fresh.validity_value, fresh.validity_unit)):
            text += f" for {period_text(renewal)}"  # a renewal of its own length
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


# Sections whose series can be free (twelfth review, 2026-12-12: Beyond Dance's series not on the site
# were made free, on the way to Beyond Dance being free on YouTube).
FREE_SERIES_AREAS = ("culture",)


def free_not_allowed(db: Session, item: Item) -> None:
    """A dance or music class is never free. Its lessons are on Vimeo and paid; its only free part is
    its trailers on YouTube. Free videos go on YouTube, in a free video playlist. Workshops and webinars
    can be free, and so can a Beyond Dance series."""
    from app.models import Collection, DimClassArea
    collection = db.get(Collection, item.id)
    if collection is not None and collection.kind == "collection":
        raise ValidationError("A bundle of classes can't be free: every class in it is paid.")
    if collection is None or collection.kind != "programme" or collection.format != "class":
        return
    area = db.get(DimClassArea, collection.area_id) if collection.area_id else None
    if area is not None and area.code in FREE_SERIES_AREAS:
        return
    raise ValidationError("A class can't be free. Its free part is its YouTube trailers; "
                          "free videos go in a free video playlist.")


def _period(form: dict[str, str], value_name: str, unit_name: str, what: str) -> tuple[int, str]:
    value = (form.get(value_name) or "").strip()
    if not value.isdigit() or int(value) < 1 or int(value) > 3650:
        raise ValidationError(f"Please enter how long {what}, as a whole number such as 1 or 3.")
    return int(value), require_choice(form.get(unit_name), PERIOD_UNITS, "days, months or years")


def is_event(db: Session, item: Item) -> bool:
    """A workshop or webinar: the things that can be sold as a ticket."""
    from app.models import Collection
    collection = db.get(Collection, item.id)
    return collection is not None and collection.kind == "programme" and collection.format in EVENT_FORMATS


def set_price(db: Session, item: Item, actor: Account, form: dict[str, str]) -> None:
    """The price of an item. Only "Pay for a period" has a period and a renewal; the renewal lasts as
    long as the first purchase unless it is given its own period (as on the old site, review 2026-12-08).
    A ticket (workshops and webinars only) has how long its recordings last after the workshop."""
    access = require_choice(form.get("access"), ACCESS_LABELS, "how customers pay")
    now = datetime.utcnow()
    before_text = price_summary(db, item.id)

    renewal_inr = renewal_usd = renew_days = None
    renewal_value = renewal_unit = None
    if access == "free":
        free_not_allowed(db, item)
        fresh_inr, fresh_usd = Decimal("0"), None
        validity_value, validity_unit = None, None
    elif access == "ticket":
        if not is_event(db, item):
            raise ValidationError("Only a workshop or a webinar is sold as a ticket.")
        fresh_inr = money_input(form.get("price"), "price", required=True)
        fresh_usd = money_input(form.get("price_usd"), "dollar price", required=False)
        if form.get("recordings") == "period":
            validity_value, validity_unit = _period(form, "recordings_value", "recordings_unit", "the recordings last")
        else:
            validity_value, validity_unit = None, "lifetime"
    else:
        fresh_inr = money_input(form.get("price"), "price", required=True)
        fresh_usd = money_input(form.get("price_usd"), "dollar price", required=False)
        if access == "pay_once":
            validity_value, validity_unit = None, "lifetime"
        else:
            validity_value, validity_unit = _period(form, "period_value", "period_unit", "access lasts")
            renewal_inr = money_input(form.get("renewal_price"), "renewal price", required=False)
            renewal_usd = money_input(form.get("renewal_price_usd"), "dollar renewal price", required=False)
            if renewal_usd is not None and renewal_inr is None:
                raise ValidationError("Enter the renewal price in rupees as well as in dollars.")
            if renewal_inr is not None:
                if (form.get("renewal_period_value") or "").strip():
                    renewal_value, renewal_unit = _period(form, "renewal_period_value", "renewal_period_unit",
                                                          "a renewal lasts")
                else:
                    renewal_value, renewal_unit = validity_value, validity_unit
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
                     price_usd=renewal_usd, validity_value=renewal_value, validity_unit=renewal_unit,
                     renew_before_days=renew_days, valid_from=now, is_active=True, created_by=actor.id))
    db.flush()
    log_change(db, item, actor, {"price": (before_text, price_summary(db, item.id))})
    db.commit()


def stop_selling(db: Session, item: Item, actor: Account) -> None:
    """A bundle's price taken away: it is a list of classes again. The old prices stay in the history,
    and past sales and people's access are not touched."""
    from app.models import Collection
    collection = db.get(Collection, item.id)
    if collection is None or collection.kind != "collection":
        raise ValidationError("Only a bundle of classes can stop being sold this way. Change the price instead.")
    if not active_prices(db, item.id):
        raise ValidationError("It isn't being sold.")
    before_text = price_summary(db, item.id)
    db.execute(update(Price).where(Price.item_id == item.id, Price.is_active.is_(True))
               .values(is_active=False, valid_to=datetime.utcnow()))
    db.flush()
    log_change(db, item, actor, {"price": (before_text, "not sold")})
    db.commit()
