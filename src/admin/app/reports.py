"""Figures for the Home page and the Insights pages.

Definitions (shown on the pages too):
- A sale is an order that was paid. Orders later refunded still count as sales, and the refund is
  shown separately, so the figures don't change after the fact.
- Revenue is the order total, per currency. Rupees and dollars are never added together, because
  there is no exchange rate in the data (open question 16).
- India and abroad are told apart by the order currency: rupee orders are India, dollar orders abroad.
- The period is by the date the order was placed. A refund is counted by the date it was made
  (txn_refund, 2026-12-09), so a refund this month on last month's order is this month's refund.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app import fmt
from app import sales as sales_svc
from app.models import (
    Account, Collection, Contributor, Discount, DeductionHead, OrderDiscount, DimCategory, DimCountry, DimLearningState,
    DimReferralSource, Entitlement, Feedback, Item, ItemCategory, ItemMedia, LearnerProfile, Media, Membership,
    Order, OrderItem, Payout, Profile, RatingReview, Refund, RevenueEntry, RevenueLine, Shipment, Visit,
)

SOLD = ("paid", "refunded")
PRESETS = {"today": "Today", "7d": "Last 7 days", "this_month": "This month", "last_month": "Last month",
           "this_year": "This year", "custom": "Choose dates"}


@dataclass
class Period:
    start: datetime
    end: datetime          # exclusive
    label: str

    @property
    def last_day(self) -> date:
        return (self.end - timedelta(days=1)).date()


def _month_start(d: date) -> date:
    return d.replace(day=1)


def chosen_dates(date_from: date | None, date_to: date | None,
                 today: date | None = None) -> tuple[date, date] | None:
    """The days typed in a period picker's From and To (twelfth review, 2026-12-12: typed dates are used
    whatever Period says). Only From: from then to today. Only To: that one day. Swapped if reversed."""
    if not date_from and not date_to:
        return None
    start = date_from or date_to
    end = date_to or max(today or datetime.utcnow().date(), start)
    return (start, end) if end >= start else (end, start)


def period_for(preset: str, date_from: date | None = None, date_to: date | None = None,
               today: date | None = None) -> tuple[Period, Period]:
    """The chosen period, and the one before it to compare with."""
    today = today or datetime.utcnow().date()
    if preset == "today":
        start, end = today, today + timedelta(days=1)
        prev = (start - timedelta(days=1), start)
    elif preset == "7d":
        start, end = today - timedelta(days=6), today + timedelta(days=1)
        prev = (start - timedelta(days=7), start)
    elif preset == "last_month":
        end = _month_start(today)
        start = _month_start(end - timedelta(days=1))
        prev_end = start
        prev = (_month_start(prev_end - timedelta(days=1)), prev_end)
    elif preset == "this_year":
        start, end = date(today.year, 1, 1), today + timedelta(days=1)
        prev = (date(today.year - 1, 1, 1), date(today.year - 1, today.month, min(today.day, 28)) + timedelta(days=1))
    elif preset == "custom" and date_from and date_to and date_to >= date_from:
        start, end = date_from, date_to + timedelta(days=1)
        length = end - start
        prev = (start - length, start)
    else:   # this month
        start = _month_start(today)
        end = today + timedelta(days=1)
        prev_start = _month_start(start - timedelta(days=1))
        days_in = (end - start).days
        last = calendar.monthrange(prev_start.year, prev_start.month)[1]
        prev = (prev_start, prev_start + timedelta(days=min(days_in, last)))
    as_dt = lambda d: datetime.combine(d, datetime.min.time())  # noqa: E731
    current = Period(as_dt(start), as_dt(end), "")
    previous = Period(as_dt(prev[0]), as_dt(prev[1]), "")
    current.label = f"{start:%d %b %Y} – {current.last_day:%d %b %Y}"
    previous.label = f"{prev[0]:%d %b %Y} – {previous.last_day:%d %b %Y}"
    return current, previous


def _in(period: Period):
    return and_(Order.created_at >= period.start, Order.created_at < period.end)


def headline(db: Session, period: Period) -> dict:
    row = db.execute(select(
        func.count(),
        func.sum(case((Order.currency == "INR", Order.total_inr), else_=0)),
        func.sum(case((Order.currency == "USD", Order.total_usd), else_=0)),
        func.sum(case((Order.currency == "INR", 1), else_=0)),
        func.sum(case((Order.currency == "USD", 1), else_=0)),
        func.sum(case((and_(Order.total_inr == 0, func.coalesce(Order.total_usd, 0) == 0), 1), else_=0)),
    ).where(Order.status.in_(SOLD), _in(period))).one()
    items = db.execute(select(func.coalesce(func.sum(OrderItem.quantity), 0)).join(Order, Order.id == OrderItem.order_id)
                       .where(Order.status.in_(SOLD), _in(period))).scalar_one()
    refunds = refund_totals(db, period)
    return {"orders": row[0] or 0, "inr": Decimal(row[1] or 0), "usd": Decimal(row[2] or 0),
            "india": int(row[3] or 0), "abroad": int(row[4] or 0), "refund_inr": refunds["inr"],
            "refund_usd": refunds["usd"], "refunded_orders": refunds["orders"], "free": int(row[5] or 0),
            "items": int(items or 0)}


def refund_totals(db: Session, period: Period) -> dict:
    """Refunds made in the period, by the refund's own date: how many, rupees, dollars, and orders."""
    row = db.execute(select(
        func.count(),
        func.sum(case((Refund.currency == "INR", Refund.amount), else_=0)),
        func.sum(case((Refund.currency == "USD", Refund.amount), else_=0)),
        func.count(func.distinct(Refund.order_id)),
    ).where(Refund.created_at >= period.start, Refund.created_at < period.end)).one()
    return {"count": row[0] or 0, "inr": Decimal(row[1] or 0), "usd": Decimal(row[2] or 0), "orders": row[3] or 0}


def latest_refunds(db: Session, limit: int = 5) -> list:
    """The latest refunds, with their order and who recorded them."""
    return list(db.execute(select(Refund, Order, Account).join(Order, Order.id == Refund.order_id)
                           .outerjoin(Account, Account.id == Refund.actor_id)
                           .order_by(Refund.created_at.desc(), Refund.id.desc()).limit(limit)).all())


def area_of(item_kind: str, collection_kind: str | None) -> str:
    if item_kind == "product":
        return "Products"
    if collection_kind == "programme":
        return "Dance classes"
    if collection_kind == "album":
        return "Music"
    return "Other"


def by_area_and_item(db: Session, period: Period) -> tuple[list[dict], list[dict]]:
    """Totals per area and per item, added up by the database (one row per item, kind and currency)."""
    areas: dict[str, dict] = {}
    items: dict[int, dict] = {}
    rows = db.execute(
        select(OrderItem.item_id, Item.kind, Collection.kind, OrderItem.price_kind, Order.currency,
               func.sum(OrderItem.quantity), func.sum(OrderItem.line_total_inr),
               func.sum(func.coalesce(OrderItem.line_total_usd, 0)))
        .join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id)
        .outerjoin(Collection, Collection.item_id == Item.id)
        .where(Order.status.in_(SOLD), _in(period))
        .group_by(OrderItem.item_id, Item.kind, Collection.kind, OrderItem.price_kind, Order.currency)).all()
    titles = {i.id: i for i in db.execute(select(Item).where(Item.id.in_({r[0] for r in rows} or {0}))).scalars()}
    for item_id, item_kind, ckind, price_kind, currency, quantity, inr, usd in rows:
        area = area_of(item_kind, ckind)
        quantity = int(quantity or 0)
        for bucket in (areas.setdefault(area, {"name": area, "new": 0, "renewal": 0, "items": 0,
                                               "inr": Decimal(0), "usd": Decimal(0)}),
                       items.setdefault(item_id, {"item": titles[item_id], "area": area, "new": 0, "renewal": 0,
                                                  "items": 0, "inr": Decimal(0), "usd": Decimal(0)})):
            bucket["new" if price_kind == "fresh" else "renewal"] += quantity
            bucket["items"] += quantity
            if currency == "USD":
                bucket["usd"] += Decimal(usd or 0)
            else:
                bucket["inr"] += Decimal(inr or 0)
    order_of_areas = ["Dance classes", "Music", "Products", "Other"]
    area_rows = sorted(areas.values(), key=lambda a: order_of_areas.index(a["name"]))
    item_rows = sorted(items.values(), key=lambda r: (-r["inr"], -r["usd"], -r["items"], r["item"].title))
    ratings = dict((r[0], (r[1], float(r[2]))) for r in db.execute(
        select(RatingReview.item_id, func.count(), func.avg(RatingReview.rating))
        .where(RatingReview.item_id.in_(list(items) or [0]), RatingReview.moderation_status == "approved",
               RatingReview.deleted_at.is_(None)).group_by(RatingReview.item_id)).all())
    for row in item_rows:
        row["rating"] = ratings.get(row["item"].id)
    return area_rows, item_rows


def discounts(db: Session, period: Period) -> dict:
    row = db.execute(select(func.coalesce(func.sum(Order.discount_inr), 0), func.coalesce(func.sum(Order.discount_usd), 0),
                            func.count(func.distinct(OrderDiscount.order_id)))
                     .select_from(Order).outerjoin(OrderDiscount, OrderDiscount.order_id == Order.id)
                     .where(Order.status.in_(SOLD), _in(period))).one()
    return {"inr": Decimal(row[0] or 0), "usd": Decimal(row[1] or 0), "discount_orders": int(row[2] or 0)}


def gurus(db: Session, period: Period) -> list[dict]:
    """Net earned per person in the period: their shares less what was kept back (TDS), per currency."""
    kept = DeductionHead.stage == "from_share"
    rows: dict[int, dict] = {}
    for contributor_id, currency, is_kept, amount, sales in db.execute(
            select(RevenueLine.contributor_id, RevenueEntry.currency, kept, func.sum(RevenueLine.amount),
                   func.count(func.distinct(RevenueLine.entry_id)))
            .join(DeductionHead, DeductionHead.id == RevenueLine.head_id)
            .join(RevenueEntry, RevenueEntry.id == RevenueLine.entry_id)
            .join(OrderItem, OrderItem.id == RevenueEntry.order_item_id).join(Order, Order.id == OrderItem.order_id)
            .where(_in(period), RevenueEntry.status == "calculated", RevenueLine.contributor_id.is_not(None),
                   or_(DeductionHead.is_payee_line.is_(True), kept))
            .group_by(RevenueLine.contributor_id, RevenueEntry.currency, kept)).all():
        row = rows.setdefault(contributor_id, {"sales": 0, "inr": Decimal(0), "usd": Decimal(0)})
        if not is_kept:
            row["sales"] += int(sales or 0)
        row["usd" if currency == "USD" else "inr"] += (-1 if is_kept else 1) * Decimal(amount or 0)
    people = {c.id: c for c in db.execute(select(Contributor).where(Contributor.id.in_(list(rows) or [0]))).scalars()}
    result = [{"person": people[cid], **row} for cid, row in rows.items() if cid in people]
    return sorted(result, key=lambda r: (-r["inr"], -r["usd"], r["person"].display_name))


def countries(db: Session, period: Period) -> list[tuple[str, int]]:
    return [(name or "Not given", count) for name, count in db.execute(
        select(DimCountry.name, func.count()).select_from(Order)
        .outerjoin(Profile, Profile.account_id == Order.account_id)
        .outerjoin(DimCountry, DimCountry.id == Profile.country_id)
        .where(Order.status.in_(SOLD), _in(period)).group_by(DimCountry.name)
        .order_by(func.count().desc())).all()]


def change(now_value, before_value) -> dict:
    now_value, before_value = Decimal(now_value or 0), Decimal(before_value or 0)
    diff = now_value - before_value
    return {"diff": diff, "up": diff > 0, "down": diff < 0}


def sales_summary(db: Session, preset: str, date_from: date | None, date_to: date | None) -> dict:
    current, previous = period_for(preset, date_from, date_to)
    now_h, before_h = headline(db, current), headline(db, previous)
    areas, items = by_area_and_item(db, current)
    return {
        "period": current, "previous": previous, "now": now_h, "before": before_h,
        "changes": {k: change(now_h[k], before_h[k]) for k in ("orders", "inr", "usd", "items")},
        "areas": areas, "items": items, "discounts": discounts(db, current), "gurus": gurus(db, current),
        "countries": countries(db, current),
    }


def export_rows(db: Session, period: Period) -> list[list]:
    """One row per order line. Plain columns, not objects, so a year of sales stays quick."""
    rows = [["Order", "Date", "Customer", "Status", "Currency", "Item", "Area", "New or renewal", "Quantity",
             "Line total", "Order discount", "Order refunded"]]
    for r in db.execute(
            select(Order.order_number, Order.created_at, Account.email, Order.status, Order.currency, Item.title,
                   Item.kind, Collection.kind, OrderItem.price_kind, OrderItem.quantity, OrderItem.line_total_inr,
                   OrderItem.line_total_usd, Order.discount_inr, Order.discount_usd, Order.refunded_inr,
                   Order.refunded_usd)
            .join(Order, Order.id == OrderItem.order_id).join(Account, Account.id == Order.account_id)
            .join(Item, Item.id == OrderItem.item_id).outerjoin(Collection, Collection.item_id == Item.id)
            .where(Order.status.in_(SOLD), _in(period)).order_by(Order.created_at, OrderItem.id)):
        usd = r[4] == "USD"
        rows.append([r[0], fmt.india(r[1]).strftime("%Y-%m-%d %H:%M"), r[2], r[3], r[4], r[5], area_of(r[6], r[7]),
                     "renewal" if r[8] == "renewal" else "new", r[9], str(r[11] if usd else r[10]),
                     str(r[13] if usd else r[12]), str(r[15] if usd else r[14])])
    return rows


# ---------- catalogue health ----------

def catalogue_health(db: Session) -> dict:
    from app import classes
    kinds = db.execute(select(func.coalesce(Collection.kind, Item.kind), Item.status, func.count())
                       .outerjoin(Collection, Collection.item_id == Item.id).where(Item.deleted_at.is_(None))
                       .group_by(func.coalesce(Collection.kind, Item.kind), Item.status)).all()
    table: dict[str, dict] = defaultdict(lambda: {"draft": 0, "review": 0, "published": 0, "archived": 0, "total": 0})
    for kind, status, count in kinds:
        table[kind][status] = count
        table[kind]["total"] += count
    has_cover = select(ItemMedia.item_id).where(ItemMedia.role == "cover")
    no_cover = list(db.execute(
        select(Item).outerjoin(Collection, Collection.item_id == Item.id)
        .where(Item.status == "published", Item.deleted_at.is_(None), Item.id.not_in(has_cover),
               or_(Item.kind == "product", Collection.kind.in_(("programme", "album", "photo_gallery", "video_gallery"))))
        .order_by(Item.title).limit(50)).scalars())
    in_some = select(Membership.item_id)
    loose_videos = db.execute(select(func.count()).select_from(Item).join(Media, Media.item_id == Item.id).where(
        Media.media_type == "video", Item.deleted_at.is_(None), Item.status == "published",
        Item.id.not_in(in_some))).scalar_one()
    no_link = db.execute(select(func.count()).select_from(Media).join(Item, Item.id == Media.item_id).where(
        Item.deleted_at.is_(None), Media.external_ref.is_(None), Media.storage_key.is_(None))).scalar_one()
    ratings = [tuple(r) for r in db.execute(
        select(Item, func.count(), func.avg(RatingReview.rating)).join(RatingReview, RatingReview.item_id == Item.id)
        .where(RatingReview.moderation_status == "approved", RatingReview.deleted_at.is_(None))
        .group_by(Item.id).having(func.count() >= 3).order_by(func.avg(RatingReview.rating).desc())).all()]
    from app.items import item_urls
    attention = classes.list_classes(db, attention_only=True)
    return {"kinds": dict(table), "attention": attention[:20], "attention_total": len(attention), "no_cover": no_cover,
            "no_cover_urls": item_urls(db, no_cover), "loose_videos": loose_videos, "no_link": no_link,
            "best": ratings[:10], "worst": list(reversed(ratings[-10:])) if len(ratings) > 10 else [],
            "rating_urls": item_urls(db, [r[0] for r in ratings])}


# ---------- visitors ----------

def visitors(db: Session, period: Period) -> dict:
    in_period = and_(Visit.started_at >= period.start, Visit.started_at < period.end)
    total, people, converted, bounced = db.execute(select(
        func.count(), func.count(func.distinct(Visit.visitor_id)),
        func.sum(case((Visit.converted.is_(True), 1), else_=0)),
        func.sum(case((Visit.is_bounce.is_(True), 1), else_=0))).where(in_period)).one()
    if not total:
        return {"total": 0, "period": period}
    group = lambda column: [tuple(r) for r in db.execute(  # noqa: E731
        select(column, func.count(), func.sum(case((Visit.converted.is_(True), 1), else_=0)))
        .where(in_period).group_by(column).order_by(func.count().desc()).limit(15)).all()]
    sources = [tuple(r) for r in db.execute(
        select(func.coalesce(DimReferralSource.name, "Unknown"), func.count(),
               func.sum(case((Visit.converted.is_(True), 1), else_=0)))
        .select_from(Visit).outerjoin(DimReferralSource, DimReferralSource.id == Visit.referral_source_id)
        .where(in_period).group_by(DimReferralSource.name).order_by(func.count().desc())).all()]
    states = [tuple(r) for r in db.execute(
        select(DimLearningState.name, func.count()).join(LearnerProfile, LearnerProfile.learning_state_id == DimLearningState.id)
        .group_by(DimLearningState.state_no, DimLearningState.name).order_by(DimLearningState.state_no)).all()]
    return {"total": total, "people": people, "converted": int(converted or 0), "bounced": int(bounced or 0),
            "sources": sources, "devices": group(Visit.device_class), "countries": group(Visit.country_code),
            "landing": group(Visit.landing_url), "states": states, "period": period}


# ---------- home ----------

def todo(db: Session, perms: set[str], me_id: int) -> list[dict]:
    from app import classes
    cards = []

    def add(perm, count, title, detail, url):
        if perm in perms and count:
            cards.append({"count": count, "title": title, "detail": detail, "url": url})

    if "programme.view" in perms:
        add("programme.view", classes.count_attention(db), "classes not ready to go live",
            "They are missing a teacher, a live video or a price.", "/classes?attention=1")
    if "feedback.view" in perms:
        pending = db.execute(select(func.count(), func.min(RatingReview.created_at)).where(
            RatingReview.moderation_status == "pending", RatingReview.deleted_at.is_(None))).one()
        oldest = f"The oldest is from {pending[1]:%d %b %Y}." if pending[1] else ""
        add("feedback.view", pending[0], "reviews waiting for a decision", oldest, "/reviews")
        add("feedback.view", db.execute(select(func.count()).select_from(Feedback)
                                        .where(Feedback.status == "new")).scalar_one(),
            "feedback messages to answer", "", "/feedback")
    if "payout.view" in perms:
        to_approve = db.execute(select(func.count()).select_from(Payout).where(
            Payout.status == "requested", Payout.requested_by != me_id)).scalar_one()
        add("payout.approve", to_approve, "payouts to approve", "Requested by someone else.", "/payouts?status=requested")
        add("payout.view", db.execute(select(func.count()).select_from(Payout)
                                      .where(Payout.status == "approved")).scalar_one(),
            "approved payouts to pay", "", "/payouts?status=approved")
    if "transaction.view" in perms:
        add("transaction.view", db.execute(select(func.count()).select_from(Shipment)
                                           .where(Shipment.status == "preparing")).scalar_one(),
            "parcels to send", "", "/shipments?status=preparing")
        hours = sales_svc.checkout_hours(db)
        stuck = db.execute(select(func.count()).select_from(sales_svc.stale_checkouts(db).subquery())).scalar_one()
        add("transaction.view", stuck, "unpaid checkouts past the time limit",
            f"Started more than {hours} hours ago and never paid. Close them as abandoned on the Orders page.",
            "/orders?status=unpaid")
    if "purchase.view" in perms:
        soon = db.execute(select(func.count()).select_from(Entitlement).where(
            Entitlement.status == "active", Entitlement.access_end > datetime.utcnow(),
            Entitlement.access_end <= datetime.utcnow() + timedelta(days=7))).scalar_one()
        add("purchase.view", soon, "customers' access ends in the next 7 days", "", "/access?ending=7")
    if "payout.view" in perms:
        from app.revenue import sales_without_revenue
        add("payout.view", len(sales_without_revenue(db)), "paid sales with no revenue split",
            "Add a split rule for these classes, then work them out.", "/revenue")
    if "transaction.view" in perms:
        expired_discounts = db.execute(select(func.count()).select_from(Discount).where(
            Discount.status == "active", Discount.valid_to.is_not(None), Discount.valid_to < datetime.utcnow())).scalar_one()
        add("coupon.manage", expired_discounts, "discounts past their end date still marked usable", "", "/discounts")
    return cards


def month_sales(db: Session) -> dict:
    current, previous = period_for("this_month")
    now_h, before_h = headline(db, current), headline(db, previous)
    return {"now": now_h, "before": before_h, "period": current, "previous": previous,
            "refunds": refund_totals(db, current), "refunds_before": refund_totals(db, previous),
            "latest_refunds": latest_refunds(db)}


def categories_by_domain(db: Session) -> dict[str, list[DimCategory]]:
    result: dict[str, list[DimCategory]] = defaultdict(list)
    for category in db.execute(select(DimCategory).order_by(DimCategory.label)).scalars():
        result[category.domain].append(category)
    return result


def primary_categories(db: Session, ids: list[int]) -> dict[int, str]:
    return dict(db.execute(select(ItemCategory.item_id, DimCategory.label)
                           .join(DimCategory, DimCategory.id == ItemCategory.category_id)
                           .where(ItemCategory.item_id.in_(ids or [0]), ItemCategory.is_primary.is_(True))).all())


# ---------- Home: Dance and Music first (2026-12-07) ----------

def _live_classes(area_code: str, formats: tuple[str, ...] | None = None):
    from app.models import DimClassArea
    stmt = (select(Collection.item_id).join(Item, Item.id == Collection.item_id)
            .join(DimClassArea, DimClassArea.id == Collection.area_id)
            .where(Collection.kind == "programme", DimClassArea.code == area_code,
                   Item.deleted_at.is_(None), Item.status == "published"))
    return stmt.where(Collection.format.in_(formats)) if formats else stmt


def _count(db: Session, stmt) -> int:
    return db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()


def section_numbers(db: Session, area_code: str) -> dict:
    """A class section's live classes, workshops (and webinars), and the videos and practice audios in them."""
    from app.models import DimClassArea
    live = _live_classes(area_code)
    not_live = (select(Collection.item_id).join(Item, Item.id == Collection.item_id)
                .join(DimClassArea, DimClassArea.id == Collection.area_id)
                .where(Collection.kind == "programme", DimClassArea.code == area_code, Item.deleted_at.is_(None),
                       Item.status.in_(("draft", "review"))))
    videos = (select(Media.item_id).join(Membership, Membership.item_id == Media.item_id)
              .join(Item, Item.id == Media.item_id)
              .where(Membership.collection_item_id.in_(live), Media.media_type == "video",
                     Item.deleted_at.is_(None)).distinct())
    audios = (select(ItemMedia.media_id).where(ItemMedia.item_id.in_(live), ItemMedia.role == "audio").distinct())
    return {"classes": _count(db, _live_classes(area_code, ("class",))),
            "workshops": _count(db, _live_classes(area_code, ("workshop", "webinar"))),
            "not_live": _count(db, not_live), "videos": _count(db, videos), "audios": _count(db, audios)}


def music_numbers(db: Session) -> dict:
    """Live music albums and the tracks in them."""
    albums = (select(Collection.item_id).join(Item, Item.id == Collection.item_id)
              .where(Collection.kind == "album", Item.deleted_at.is_(None), Item.status == "published"))
    not_live = (select(Collection.item_id).join(Item, Item.id == Collection.item_id)
                .where(Collection.kind == "album", Item.deleted_at.is_(None), Item.status.in_(("draft", "review"))))
    tracks = (select(Media.item_id).join(Membership, Membership.item_id == Media.item_id)
              .join(Item, Item.id == Media.item_id)
              .where(Membership.collection_item_id.in_(albums), Media.media_type.in_(("track", "audio")),
                     Item.deleted_at.is_(None)).distinct())
    return {"albums": _count(db, albums), "not_live": _count(db, not_live), "tracks": _count(db, tracks)}
