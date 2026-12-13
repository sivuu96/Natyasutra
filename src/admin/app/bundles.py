"""Bundles: a collection of classes with a price (2026-12-11).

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

Selling a class as parts (sell_as_parts): a class that also exists as smaller classes, such as
Intermediate Lessons and its Part I and Part II, becomes a bundle of those parts. The bundle takes the
class's name, web address, prices, description, pictures, people, categories and reviews. The bundle takes the
class's place in everyone's access too, a clean substitution (review, 2026-12-13): every access to the class,
past and present, becomes access to the bundle with the same start, end and order, and whoever has it now
also gets every part with those same dates and order. So they renew the bundle. The class itself is then no longer sold:
its prices end and it is removed from the site, kept with its sales and history.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.content import ValidationError, log_change
from app.models import (
    Account, Collection, ContentSection, Discount, DiscountAudience, DiscountItem, Entitlement, Item, ItemCategory, ItemContributor,
    ItemMedia, ItemTag, Media, Membership, OrderItem, Price, RatingReview,
)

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


def section(db: Session, bundle_id: int):
    """The class section a bundle is listed in: the one most of its classes are in (None if none)."""
    from collections import Counter
    from app.models import DimClassArea
    found = Counter(db.execute(select(Collection.area_id).join(Membership, Membership.item_id == Collection.item_id)
                               .where(Membership.collection_item_id == bundle_id,
                                      Collection.area_id.is_not(None))).scalars())
    return db.get(DimClassArea, found.most_common(1)[0][0]) if found else None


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
    before = _summary(db, bundle.id)
    _fill(db, bundle.id, rows, prices)
    log_change(db, bundle, actor, {"parts": (before, _summary(db, bundle.id))})
    db.commit()


def _fill(db: Session, bundle_id: int, rows, prices: list[Decimal]) -> None:
    whole = sum(prices)
    for m, item in classes(db, bundle_id):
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


# ---------- selling a class as parts ----------

def _video_links(db: Session, class_id: int) -> set[tuple[str, str]]:
    """The video links (source and address) of a class's lessons."""
    return set(db.execute(select(Media.source, Media.external_ref)
                          .join(Membership, Membership.item_id == Media.item_id)
                          .where(Membership.collection_item_id == class_id, Media.external_ref.is_not(None))).all())


def left_out(db: Session, whole: Item, parts: list[Item]) -> dict[str, list[Item]]:
    """The class's videos that are in none of the parts, in the class's order: 'paid' lessons (buyers of
    the pack would not get them) and 'free' YouTube videos (trailers and samples, free to anyone)."""
    covered = set().union(*(_video_links(db, p.id) for p in parts)) if parts else set()
    rows = db.execute(select(Item, Media.source, Media.external_ref)
                      .join(Membership, Membership.item_id == Item.id).join(Media, Media.item_id == Item.id)
                      .where(Membership.collection_item_id == whole.id, Item.deleted_at.is_(None))
                      .order_by(Membership.display_order, Item.id)).all()
    found: dict[str, list[Item]] = {"paid": [], "free": []}
    for item, source, ref in rows:
        if (source, ref) not in covered:
            found["free" if source == "youtube" else "paid"].append(item)
    return found


def part_choices(db: Session, whole: Item) -> list[Item]:
    """The parts a class can be sold as: live classes with the same main teacher that share some of its
    videos. Only a class that also exists as smaller classes has two or more; for any other class "Sell as
    parts" is not shown (2026-12-11: it was made for Intermediate Lessons and its Part I and Part II)."""
    from app.revenue import main_teacher_id
    teacher = main_teacher_id(db, whole.id)
    links = _video_links(db, whole.id)
    if teacher is None or not links:
        return []
    found = db.execute(select(Item).join(Collection, Collection.item_id == Item.id)
                       .join(ItemContributor, ItemContributor.item_id == Item.id)
                       .where(Collection.kind == "programme", Collection.format == "class", Item.id != whole.id,
                              Item.deleted_at.is_(None), ItemContributor.contributor_id == teacher)
                       .distinct().order_by(Item.title)).scalars()
    return [item for item in found if is_live(item) and main_teacher_id(db, item.id) == teacher
            and links & _video_links(db, item.id)]




def substitute_access(db: Session, whole_id: int, bundle_id: int, part_ids: list[int], at: datetime) -> int:
    """The bundle takes the class's place in access: every access to the class, past and present, becomes
    access to the bundle (same start, end, order and state), and each one still running at `at` also gives
    every part with the same dates and order. Returns how many people have it now."""
    moved = list(db.execute(select(Entitlement).where(Entitlement.item_id == whole_id)).scalars())
    holders = set()
    for e in moved:
        e.item_id = bundle_id
        if e.status == "active" and (e.access_end is None or e.access_end > at):
            holders.add(e.account_id)
            for part_id in part_ids:
                db.add(Entitlement(account_id=e.account_id, item_id=part_id, order_item_id=e.order_item_id,
                                   access_start=e.access_start, access_end=e.access_end, status="active",
                                   created_at=at))
    db.flush()
    return len(holders)


def class_discounts(db: Session, whole: Item) -> list[Discount]:
    """The discounts that cover the class: "Sell as parts" moves them all to the pack, ended ones too
    (review, 2026-12-13: a clean substitution; before, ended ones stayed on the removed class). The orders
    they were used on keep their own lines, so that history doesn't change."""
    return list(db.execute(select(Discount).join(DiscountItem, DiscountItem.discount_id == Discount.id)
                           .where(DiscountItem.item_id == whole.id).order_by(Discount.name)).scalars())


def substitute_discounts(db: Session, whole_id: int, bundle_id: int) -> int:
    """Every discount covering the class covers the pack instead, and a customer rule "has (not) bought
    the class" names the pack. Returns how many discounts changed."""
    changed = set()
    for link in db.execute(select(DiscountItem).where(DiscountItem.item_id == whole_id)).scalars().all():
        changed.add(link.discount_id)
        if db.get(DiscountItem, (link.discount_id, bundle_id)) is None:
            db.add(DiscountItem(discount_id=link.discount_id, item_id=bundle_id, mode=link.mode))
        db.delete(link)
    for rule in db.execute(select(DiscountAudience).where(DiscountAudience.item_id == whole_id)).scalars().all():
        changed.add(rule.discount_id)
        rule.item_id = bundle_id
    db.flush()
    return len(changed)


def sell_as_parts(db: Session, actor: Account, whole: Item, part_ids: list[int]) -> tuple[Item, int]:
    """Make the bundle of parts that replaces a class. Returns the bundle and how many people were given
    the parts."""
    from app import pricing
    from app.items import unique_slug
    from app.sales import now
    collection = db.get(Collection, whole.id)
    if collection is None or collection.kind != "programme" or collection.format != "class":
        raise ValidationError("Only a class can be sold as parts.")
    if whole.status == "archived":
        raise ValidationError("This class is removed from the site already.")
    prices = pricing.active_prices(db, whole.id)
    if not any(p.price_kind == "fresh" for p in prices):
        raise ValidationError("This class has no price, so there is nothing to sell as parts.")
    ids = list(dict.fromkeys(part_ids))
    allowed = {item.id: item for item in part_choices(db, whole)}
    if len(ids) < 2:
        raise ValidationError("Choose at least two classes as the parts.")
    if any(i not in allowed for i in ids):
        raise ValidationError("Each part must be a live class with the same main teacher that has some of this class's videos.")
    parts = [allowed[i] for i in ids]
    part_prices = []
    for part in parts:
        fresh = pricing.fresh_price(db, part.id)
        if fresh is None or Decimal(fresh.price_inr or 0) <= 0:
            raise ValidationError(f"“{part.title}” has no price. Give each part its own price first.")
        part_prices.append(Decimal(fresh.price_inr))
    at = now()

    # the bundle, in the class's place: its web address too
    slug = whole.slug
    whole.slug = unique_slug(db, "collection", f"{whole.title} whole class", exclude_id=whole.id)
    db.flush()
    bundle = Item(kind="collection", slug=slug, title=whole.title, short_description=whole.short_description,
                  status=whole.status, visibility=whole.visibility, language_id=whole.language_id,
                  meta_title=whole.meta_title, meta_description=whole.meta_description,
                  # the class's own Published date: the pack is not new (review, 2026-12-12)
                  published_from=(whole.published_from or at) if whole.status == "published" else None,
                  created_by=actor.id, updated_by=actor.id)
    db.add(bundle)
    db.flush()
    db.add(Collection(item_id=bundle.id, kind="collection"))
    for section in db.execute(select(ContentSection).where(ContentSection.item_id == whole.id)).scalars().all():
        db.add(ContentSection(item_id=bundle.id, section_type_id=section.section_type_id, title=section.title,
                              heading_level=section.heading_level, html_text=section.html_text,
                              markdown_text=section.markdown_text, display_order=section.display_order))
    for link in db.execute(select(ItemMedia).where(ItemMedia.item_id == whole.id,
                                                   ItemMedia.role != "audio")).scalars().all():
        db.add(ItemMedia(item_id=bundle.id, media_id=link.media_id, role=link.role, display_order=link.display_order))
    for person in db.execute(select(ItemContributor).where(ItemContributor.item_id == whole.id)).scalars().all():
        db.add(ItemContributor(item_id=bundle.id, contributor_id=person.contributor_id, role_id=person.role_id,
                               display_order=person.display_order))
    for cat in db.execute(select(ItemCategory).where(ItemCategory.item_id == whole.id)).scalars().all():
        db.add(ItemCategory(item_id=bundle.id, category_id=cat.category_id, is_primary=cat.is_primary))
    for tag in db.execute(select(ItemTag).where(ItemTag.item_id == whole.id)).scalars().all():
        db.add(ItemTag(item_id=bundle.id, tag_id=tag.tag_id))
    reviews = db.execute(update(RatingReview).where(RatingReview.item_id == whole.id)
                         .values(item_id=bundle.id)).rowcount
    moved = class_discounts(db, whole)
    substitute_discounts(db, whole.id, bundle.id)
    for position, part in enumerate(parts, start=1):
        db.add(Membership(collection_item_id=bundle.id, item_id=part.id, is_preview=False, display_order=position))
    db.flush()
    _fill(db, bundle.id, [(db.get(Membership, (bundle.id, p.id)), p) for p in parts], part_prices)
    for price in prices:
        db.add(Price(item_id=bundle.id, access_model=price.access_model, price_kind=price.price_kind,
                     price_inr=price.price_inr, price_usd=price.price_usd, validity_value=price.validity_value,
                     validity_unit=price.validity_unit, renew_before_days=price.renew_before_days,
                     valid_from=at, is_active=True, created_by=actor.id))
        price.is_active, price.valid_to = False, at

    owners = substitute_access(db, whole.id, bundle.id, [p.id for p in parts], at)

    before_status = whole.status
    whole.status = "archived"
    names = ", ".join(p.title for p in parts)
    log_change(db, bundle, actor, {"title": (None, bundle.title), "made from": (None, f"{whole.title}, as {names}")},
               action="create")
    log_change(db, whole, actor, {"status": (before_status, "archived"),
                                  "sold as parts": (None, f"bundle #{bundle.id}: {names}"),
                                  "web address": (slug, whole.slug), "price": ("sold", "not sold"),
                                  "reviews": (None, f"{reviews} moved to the bundle")}
               | ({"discounts": (None, "moved to the bundle: " + ", ".join(d.name for d in moved))} if moved else {}))
    db.commit()
    return bundle, owners
