"""Bundles: a collection of classes with a price (047_bundles.sql, 2026-12-11).

Rules:
- A collection holds classes, from any section. Given a price on its Pricing tab, it is a bundle.
- Each class has a set part of the bundle's money (cnt_membership.share_percent). The parts can be
  filled in from the classes' own prices and then changed. They must add up to 100 before the bundle
  can be sold.
- Each class's part of a sale is split by that class's own revenue share: its exception, its guru's own
  share, or the site rates (app/revenue.py).
- A buyer gets every class in the bundle that is live on the site on the day they buy it, for the
  bundle's period. A class they already have runs to whichever end is later. A class added later is for
  new buyers only; a class taken out later stays with the people who already bought it.
- A class that is not live (removed, or not published yet) is not sold in the bundle and has no part.
- "Stop selling" takes the price away: the collection is a list of classes again (app/pricing.py).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.content import ValidationError, log_change
from app.models import Account, Collection, Entitlement, Item, Membership, OrderItem

HUNDRED = Decimal("100")
PLACES = Decimal("0.001")


def is_bundle_kind(db: Session, item_id: int) -> bool:
    """A collection that can be sold as a bundle (whether or not it has a price yet)."""
    return db.execute(select(Collection.kind).where(Collection.item_id == item_id)).scalar() == "collection"


def is_bundle(db: Session, item_id: int) -> bool:
    from app import pricing
    return is_bundle_kind(db, item_id) and pricing.fresh_price(db, item_id) is not None


def classes(db: Session, bundle_id: int) -> list[tuple[Membership, Item]]:
    return [tuple(r) for r in db.execute(
        select(Membership, Item).join(Item, Item.id == Membership.item_id)
        .where(Membership.collection_item_id == bundle_id, Item.deleted_at.is_(None))
        .order_by(Membership.display_order, Item.id)).all()]


def is_live(item: Item) -> bool:
    from app import publishing
    return publishing.state(item.status, item.published_from, item.published_to) == "live"


def sold_classes(db: Session, bundle_id: int) -> list[tuple[Membership, Item]]:
    """The classes a buyer gets today: the live ones."""
    return [(m, item) for m, item in classes(db, bundle_id) if is_live(item)]


def total(db: Session, bundle_id: int) -> Decimal:
    return sum((Decimal(m.share_percent) for m, _ in sold_classes(db, bundle_id) if m.share_percent is not None),
               Decimal("0"))


def problems(db: Session, bundle_id: int) -> list[str]:
    """Why the bundle can't be sold yet, in plain words. Empty when it can."""
    rows = sold_classes(db, bundle_id)
    if not rows:
        return ["It has no live classes."]
    found = []
    stale = [item.title for m, item in classes(db, bundle_id)
             if not is_live(item) and m.share_percent is not None and Decimal(m.share_percent) > 0]
    if stale:
        found.append("Classes that are not live have no part: " + ", ".join(stale) + ".")
    missing = [item.title for m, item in rows if m.share_percent is None]
    if len(missing) > 3:
        found.append(f"No part set for {len(missing)} classes.")
    elif missing:
        found.append("No part set for " + ", ".join(missing) + ".")
    added = total(db, bundle_id)
    if added != HUNDRED:
        found.append(f"The parts add up to {_pct(added)}, not 100%.")
    return found


def check_sellable(db: Session, item_id: int) -> None:
    if not is_bundle_kind(db, item_id):
        return
    found = problems(db, item_id)
    if found:
        raise ValidationError("This bundle can't be sold yet. " + " ".join(found)
                              + " Fix it on the bundle's Classes tab.")


def _pct(value: Decimal) -> str:
    text = format(Decimal(value).normalize(), "f")
    return f"{text}%"


def _percent_input(value: str | None, title: str) -> Decimal | None:
    text = (value or "").strip().rstrip("%").strip()
    if not text:
        return None
    try:
        percent = Decimal(text)
    except InvalidOperation:
        raise ValidationError(f"The part for “{title}” must be a number, such as 25 or 12.5.")
    if percent < 0 or percent > HUNDRED:
        raise ValidationError(f"The part for “{title}” must be between 0 and 100.")
    if percent != percent.quantize(PLACES):
        raise ValidationError(f"The part for “{title}” can have at most 3 decimal places.")
    return percent.quantize(PLACES)


def _summary(db: Session, bundle_id: int) -> str:
    return ", ".join(f"{item.title} {_pct(m.share_percent)}"
                     for m, item in classes(db, bundle_id) if m.share_percent is not None) or "none set"


def set_shares(db: Session, bundle: Item, actor: Account, form) -> None:
    """form has share_<class id> for each class."""
    if not is_bundle_kind(db, bundle.id):
        raise ValidationError("Only a collection of classes has parts.")
    before = _summary(db, bundle.id)
    for m, item in classes(db, bundle.id):
        m.share_percent = _percent_input(form.get(f"share_{item.id}"), item.title) if is_live(item) else None
    db.flush()
    after = _summary(db, bundle.id)
    if after != before:
        log_change(db, bundle, actor, {"parts": (before, after)})
    db.commit()


def fill_from_prices(db: Session, bundle: Item, actor: Account) -> None:
    """Each class's part in proportion to its own first-purchase rupee price. The last class takes what
    rounding leaves, so they add up to exactly 100."""
    from app import pricing
    if not is_bundle_kind(db, bundle.id):
        raise ValidationError("Only a collection of classes has parts.")
    rows = sold_classes(db, bundle.id)
    if not rows:
        raise ValidationError("There are no live classes in it.")
    prices = []
    for m, item in rows:
        price = pricing.fresh_price(db, item.id)
        if price is None or Decimal(price.price_inr or 0) <= 0:
            raise ValidationError(f"“{item.title}” has no price, so the parts can't be worked out from prices. "
                                  "Type them in instead.")
        prices.append(Decimal(price.price_inr))
    whole = sum(prices)
    before = _summary(db, bundle.id)
    for m, item in classes(db, bundle.id):
        if not is_live(item):
            m.share_percent = None
    left = HUNDRED
    for index, ((m, _), price) in enumerate(zip(rows, prices)):
        if index == len(rows) - 1:
            m.share_percent = left
        else:
            m.share_percent = (price * HUNDRED / whole).quantize(PLACES, rounding=ROUND_HALF_UP)
            left -= m.share_percent
    db.flush()
    log_change(db, bundle, actor, {"parts": (before, _summary(db, bundle.id))})
    db.commit()


def portions(db: Session, bundle_id: int, gross: Decimal) -> list[tuple[Item, Decimal, Decimal]]:
    """(class, its part, its amount) for a bundle sale. The last class with a part takes what rounding
    leaves, so the amounts add up to the sale. Classes with a 0% part are left out."""
    from app.revenue import r2
    rows = [(m, item) for m, item in sold_classes(db, bundle_id)
            if m.share_percent and Decimal(m.share_percent) > 0]
    result, left = [], Decimal(gross)
    for index, (m, item) in enumerate(rows):
        percent = Decimal(m.share_percent)
        amount = left if index == len(rows) - 1 else r2(Decimal(gross) * percent / HUNDRED)
        left -= amount
        result.append((item, percent, amount))
    return result


def grant(db: Session, account_id: int, bundle_id: int, order_item: OrderItem, value: int | None,
          unit: str | None, start: datetime | None = None) -> Entitlement:
    """The bundle itself (so a renewal carries on from it), then each class in it to the bundle's end, or
    to the class's own end if that is later."""
    from app.sales import grant_access, now
    start = start or now()
    own = grant_access(db, account_id, bundle_id, order_item, value, unit, start)
    for _, item in sold_classes(db, bundle_id):
        current = db.execute(select(Entitlement).where(
            Entitlement.account_id == account_id, Entitlement.item_id == item.id, Entitlement.status == "active",
            or_(Entitlement.access_end.is_(None), Entitlement.access_end > start))
            .order_by(Entitlement.access_end.is_(None).desc(), Entitlement.access_end.desc())).scalars().first()
        end = own.access_end
        if current is not None and (current.access_end is None or (end is not None and current.access_end > end)):
            end = current.access_end
        db.add(Entitlement(account_id=account_id, item_id=item.id, order_item_id=order_item.id if order_item else None,
                           access_start=start, access_end=end, status="active", created_at=now()))
    return own
