"""Figures for the Home page and the Insights pages.

Definitions (shown on the pages too):
- A sale is an order that was paid. Orders later refunded still count as sales, and the refund is
  shown separately, so the figures don't change after the fact. An order that came to nothing (a free
  workshop sign-up, a free place) is a free sign-up, not a sale: counted apart (review, 2026-12-13).
- Revenue is the order total, per currency. Rupees and dollars are never added together, because
  there is no exchange rate in the data (open question 16).
- The Orders tile tells rupee orders from dollar orders by the order currency. The India and Abroad
  columns of By area go by where the buyer lives (their profile's country), which is not always the
  currency they paid in (thirteenth review, 2026-12-13).
- Areas follow the class sections (Dance classes, Beyond Dance, Music classes ...); a bundle counts under
  the section most of its classes are in (bundles.section), then Music albums, Products, Other.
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
from app.sales import came_to_nothing, free_order, paid_for
from app.models import (
    Account, Collection, Contributor, Discount, DeductionHead, OrderDiscount, DimCategory, DimClassArea, DimCountry,
    DimLearningState, DimState,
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
    """Paid orders (sales) in the period, and free sign-ups counted apart."""
    row = db.execute(select(
        func.count(),
        func.sum(case((Order.currency == "INR", Order.total_inr), else_=0)),
        func.sum(case((Order.currency == "USD", Order.total_usd), else_=0)),
        func.sum(case((Order.currency == "INR", 1), else_=0)),
        func.sum(case((Order.currency == "USD", 1), else_=0)),
    ).where(paid_for(), _in(period))).one()
    items = db.execute(select(func.coalesce(func.sum(OrderItem.quantity), 0)).join(Order, Order.id == OrderItem.order_id)
                       .where(paid_for(), _in(period))).scalar_one()
    free, free_people = db.execute(select(func.count(), func.count(func.distinct(Order.account_id)))
                                   .where(free_order(), _in(period))).one()
    refunds = refund_totals(db, period)
    return {"orders": row[0] or 0, "inr": Decimal(row[1] or 0), "usd": Decimal(row[2] or 0),
            "india": int(row[3] or 0), "abroad": int(row[4] or 0), "refund_inr": refunds["inr"],
            "refund_usd": refunds["usd"], "refunded_orders": refunds["orders"], "free": int(free or 0),
            "free_people": int(free_people or 0), "items": int(items or 0)}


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


ALBUMS, PRODUCTS, OTHER = ("albums", "Music albums"), ("products", "Products"), ("other", "Other")


def item_areas(db: Session, item_ids) -> dict[int, tuple[str, str]]:
    """The area each item's sales count under, as (key, label): its class section (a bundle: the section of
    most of its classes), Music albums, Products or Other. The key is what ?area= takes."""
    from app import bundles
    ids = set(item_ids)
    if not ids:
        return {}
    sections = {a.id: (a.code, a.label) for a in db.execute(select(DimClassArea)).scalars()}
    found = {}
    for item_id, item_kind, ckind, area_id in db.execute(
            select(Item.id, Item.kind, Collection.kind, Collection.area_id)
            .outerjoin(Collection, Collection.item_id == Item.id).where(Item.id.in_(ids))).all():
        if item_kind == "product":
            found[item_id] = PRODUCTS
        elif ckind == "album":
            found[item_id] = ALBUMS
        elif ckind == "collection":
            section = bundles.section(db, item_id)
            found[item_id] = sections.get(section.id, OTHER) if section else OTHER
        else:
            found[item_id] = sections.get(area_id, OTHER)
    return found


def area_order(db: Session) -> list[str]:
    """Area keys in the order they are listed: the sections as in Settings, then albums, products, other."""
    return [code for code, in db.execute(select(DimClassArea.code).order_by(DimClassArea.sort_order,
                                                                             DimClassArea.id)).all()] \
        + [ALBUMS[0], PRODUCTS[0], OTHER[0]]


def _india_id(db: Session) -> int | None:
    return db.execute(select(DimCountry.id).where(DimCountry.alpha_2 == "IN")).scalar()


def by_area_and_item(db: Session, period: Period) -> tuple[list[dict], list[dict]]:
    """Totals per area and per item, added up by the database (one row per item, kind, currency and whether
    the buyer lives in India). India and Abroad count items sold, by the buyer's country."""
    areas: dict[str, dict] = {}
    items: dict[int, dict] = {}
    india = _india_id(db)
    # always a column test, never a bare constant: MySQL reads "GROUP BY 0" as a column position
    in_india = func.coalesce(Profile.country_id == (india or 0), False)
    rows = db.execute(
        select(OrderItem.item_id, OrderItem.price_kind, Order.currency, in_india,
               func.sum(OrderItem.quantity), func.sum(OrderItem.line_total_inr),
               func.sum(func.coalesce(OrderItem.line_total_usd, 0)))
        .join(Order, Order.id == OrderItem.order_id)
        .outerjoin(Profile, Profile.account_id == Order.account_id)
        .where(paid_for(), _in(period))
        .group_by(OrderItem.item_id, OrderItem.price_kind, Order.currency, in_india)).all()
    titles = {i.id: i for i in db.execute(select(Item).where(Item.id.in_({r[0] for r in rows} or {0}))).scalars()}
    where = item_areas(db, titles)
    blank = lambda: {"new": 0, "renewal": 0, "items": 0, "india": 0, "abroad": 0,  # noqa: E731
                     "inr": Decimal(0), "usd": Decimal(0)}
    for item_id, price_kind, currency, at_home, quantity, inr, usd in rows:
        key, label = where.get(item_id, OTHER)
        quantity = int(quantity or 0)
        for bucket in (areas.setdefault(key, {"key": key, "name": label, **blank()}),
                       items.setdefault(item_id, {"item": titles[item_id], "area": label, "area_key": key,
                                                  **blank()})):
            bucket["new" if price_kind == "fresh" else "renewal"] += quantity
            bucket["items"] += quantity
            bucket["india" if at_home else "abroad"] += quantity
            if currency == "USD":
                bucket["usd"] += Decimal(usd or 0)
            else:
                bucket["inr"] += Decimal(inr or 0)
    order = area_order(db)
    area_rows = sorted(areas.values(), key=lambda a: order.index(a["key"]) if a["key"] in order else len(order))
    item_rows = sorted(items.values(), key=lambda r: (-r["inr"], -r["usd"], -r["items"], r["item"].title))
    ratings = dict((r[0], (r[1], float(r[2]))) for r in db.execute(
        select(RatingReview.item_id, func.count(), func.avg(RatingReview.rating))
        .where(RatingReview.item_id.in_(list(items) or [0]), RatingReview.moderation_status == "approved",
               RatingReview.deleted_at.is_(None)).group_by(RatingReview.item_id)).all())
    for row in item_rows:
        row["rating"] = ratings.get(row["item"].id)
    return area_rows, item_rows


def free_items(db: Session, period: Period) -> list[dict]:
    """What was signed up for free in the period (orders that came to nothing), most sign-ups first."""
    rows = db.execute(select(OrderItem.item_id, func.sum(OrderItem.quantity), func.count(func.distinct(Order.account_id)))
                      .join(Order, Order.id == OrderItem.order_id).where(free_order(), _in(period))
                      .group_by(OrderItem.item_id)).all()
    titles = {i.id: i for i in db.execute(select(Item).where(Item.id.in_({r[0] for r in rows} or {0}))).scalars()}
    where = item_areas(db, titles)
    result = [{"item": titles[item_id], "area": where.get(item_id, OTHER)[1], "area_key": where.get(item_id, OTHER)[0],
               "signups": int(quantity or 0), "people": int(people or 0)} for item_id, quantity, people in rows]
    return sorted(result, key=lambda r: (-r["signups"], r["item"].title))


def area_totals(areas: list[dict]) -> dict:
    """All areas added up, for the table's last row."""
    total = {k: 0 for k in ("new", "renewal", "items", "india", "abroad")}
    total.update(inr=Decimal(0), usd=Decimal(0))
    for a in areas:
        for k in total:
            total[k] += a[k]
    return total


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


def _city_key(city: str | None) -> str:
    """Cities are typed in by hand: ones differing only in capitals or spaces are taken as one."""
    return " ".join((city or "").split()).casefold()


def places(db: Session, period: Period) -> list[dict]:
    """Where the buyers of the period's sales (paid orders) live, as a tree: country, then state (only India's buyers
    have one), then city. Each place: orders, customers, rupees, dollars, and its share of the orders.
    The place is the buyer's profile now (orders don't keep their own)."""
    rows = db.execute(
        select(DimCountry.id, DimCountry.name, DimState.id, DimState.name, Profile.city, func.count(),
               func.count(func.distinct(Order.account_id)),
               func.sum(case((Order.currency == "INR", Order.total_inr), else_=0)),
               func.sum(case((Order.currency == "USD", Order.total_usd), else_=0)))
        .select_from(Order).outerjoin(Profile, Profile.account_id == Order.account_id)
        .outerjoin(DimCountry, DimCountry.id == Profile.country_id)
        .outerjoin(DimState, DimState.id == Profile.state_id)
        .where(paid_for(), _in(period))
        .group_by(DimCountry.id, DimCountry.name, DimState.id, DimState.name, Profile.city)).all()
    total = sum(r[5] for r in rows) or 1

    def node(key, name):
        return {"key": key, "name": name, "orders": 0, "customers": 0, "inr": Decimal(0), "usd": Decimal(0),
                "children": {}, "spellings": defaultdict(int)}

    countries: dict = {}
    for cid, cname, sid, sname, city, orders, customers, inr, usd in rows:
        country = countries.setdefault(cid, node(f"c{cid}", cname or "Not given"))
        country["has_states"] = country.get("has_states") or sid is not None
        path = [country]
        if sid is not None or country["has_states"] is True:
            state_key = sid if sid is not None else "none"
            path.append(country["children"].setdefault(
                ("s", state_key), node(f"c{cid}-s{state_key}", sname or "State not given")))
        city_key = _city_key(city)
        parent = path[-1]
        place = parent["children"].setdefault(("t", city_key), node(f"{parent['key']}-t{len(parent['children'])}",
                                                                    "City not given"))
        if city_key:
            place["spellings"][" ".join(city.split())] += orders
        path.append(place)
        for n in path:   # each buyer has one profile, so customers add up from the cities to the country
            n["orders"] += orders
            n["customers"] += customers
            n["inr"] += Decimal(inr or 0)
            n["usd"] += Decimal(usd or 0)
    # a country whose states were seen only after some of its cities: put those cities under "State not given"
    for country in countries.values():
        if country.get("has_states"):
            loose = [k for k in country["children"] if k[0] == "t"]
            if loose:
                holder = country["children"].setdefault(("s", "none"), node(f"{country['key']}-snone",
                                                                            "State not given"))
                for k in loose:
                    child = country["children"].pop(k)
                    holder["children"][k] = child
                    for f in ("orders", "customers", "inr", "usd"):
                        holder[f] += child[f]

    def name(n):
        if n["spellings"]:   # a city: the spelling most of its orders used
            n["name"] = max(n["spellings"].items(), key=lambda pair: (pair[1], pair[0]))[0]
        return n

    def finish(n, depth):
        kids = sorted((name(k) for k in n["children"].values()), key=lambda k: (-k["orders"], k["name"].casefold()))
        if len(kids) == 1 and kids[0]["name"] in ("City not given", "State not given") and not kids[0]["children"]:
            kids = []   # nothing more to show
        return {"key": n["key"], "name": n["name"], "depth": depth, "orders": n["orders"],
                "customers": n["customers"], "inr": n["inr"], "usd": n["usd"],
                "share": Decimal(n["orders"] * 100) / total, "children": [finish(k, depth + 1) for k in kids]}

    return [finish(c, 0) for c in sorted(countries.values(), key=lambda c: (-c["orders"], c["name"]))]


def flat_places(tree: list[dict], parent: str = "") -> list[dict]:
    """The tree as table rows, each knowing its parent, for the page to open and close."""
    rows = []
    for n in tree:
        rows.append({**n, "parent": parent, "open_able": bool(n["children"])})
        rows.extend(flat_places(n["children"], n["key"]))
    return rows


def change(now_value, before_value) -> dict:
    now_value, before_value = Decimal(now_value or 0), Decimal(before_value or 0)
    diff = now_value - before_value
    return {"diff": diff, "up": diff > 0, "down": diff < 0}


# ---------- where the period's money went (review, 2026-12-15) ----------

def money_split(db: Session, period: Period) -> dict:
    """How the period's sales were split, added up, one bar per currency the split was worked out in:
    what came off the top (each deduction head), the gurus' and artists' shares after TDS, the TDS kept,
    and NatyaSutra's own share (with in-house productions, whose share stays with the platform). The
    parts add up to the bar's total. Refunded (reversed) sales are left out. Dollar sales split in
    rupees (the old site's data) are in the rupee bar: `from_dollars` says how much, and for how
    many dollars. Sales with no split yet are counted apart in `unsplit`."""
    from app.revenue import WHEEL_COLOURS, WHEEL_TOP_COLOURS
    rows = db.execute(
        select(RevenueEntry.currency, DeductionHead, RevenueLine.contributor_id, Contributor.is_in_house,
               func.sum(RevenueLine.amount))
        .join(RevenueEntry, RevenueEntry.id == RevenueLine.entry_id)
        .join(DeductionHead, DeductionHead.id == RevenueLine.head_id)
        .outerjoin(Contributor, Contributor.id == RevenueLine.contributor_id)
        .join(OrderItem, OrderItem.id == RevenueEntry.order_item_id).join(Order, Order.id == OrderItem.order_id)
        .where(RevenueEntry.status == "calculated", paid_for(), _in(period))
        .group_by(RevenueEntry.currency, DeductionHead.id, RevenueLine.contributor_id, Contributor.is_in_house)).all()
    bars: dict[str, dict] = {}
    for currency, head, contributor_id, in_house, amount in rows:
        bar = bars.setdefault(currency, {"currency": currency, "top": {}, "artists": Decimal(0), "tds": Decimal(0),
                                         "platform": Decimal(0)})
        amount = Decimal(amount or 0)
        if head.stage == "from_share":   # kept back from a share: shown apart, out of that share
            bar["tds"] += amount
            bar["platform" if in_house else "artists"] -= amount
        elif head.stage == "off_the_top":
            bar["top"][head] = bar["top"].get(head, Decimal(0)) + amount
        elif head.is_payee_line and contributor_id is not None and not in_house:
            bar["artists"] += amount
        else:
            bar["platform"] += amount
    sources = {(c, o): (int(n), Decimal(g or 0), Decimal(t or 0)) for c, o, n, g, t in db.execute(
        select(RevenueEntry.currency, Order.currency, func.count(), func.sum(RevenueEntry.gross_amount),
               func.sum(case((Order.currency == "USD", OrderItem.line_total_usd), else_=OrderItem.line_total_inr)))
        .join(OrderItem, OrderItem.id == RevenueEntry.order_item_id).join(Order, Order.id == OrderItem.order_id)
        .where(RevenueEntry.status == "calculated", paid_for(), _in(period))
        .group_by(RevenueEntry.currency, Order.currency)).all()}
    result = []
    for currency in sorted(bars, key=lambda c: (c != "INR", c)):
        bar = bars[currency]
        tops = sorted(bar["top"].items(), key=lambda pair: (pair[0].sort_order or 0, pair[0].id))
        parts = [(head.title, amount, WHEEL_TOP_COLOURS[n % len(WHEEL_TOP_COLOURS)])
                 for n, (head, amount) in enumerate(tops)]
        parts += [("Gurus' and artists' shares, after TDS", bar["artists"], WHEEL_COLOURS["own"]),
                  ("TDS kept from their shares", bar["tds"], WHEEL_COLOURS["tds"]),
                  ("NatyaSutra's share", bar["platform"], WHEEL_COLOURS["platform"])]
        total = sum(amount for _, amount, _ in parts)
        other = "USD" if currency == "INR" else "INR"
        moved = sources.get((currency, other))
        result.append({
            "currency": currency, "total": total,
            "sales": sum(n for (c, _), (n, _, _) in sources.items() if c == currency),
            "kept": bar["platform"], "kept_percent": (bar["platform"] * 100 / total) if total else Decimal(0),
            "from_other": {"currency": other, "sales": moved[0], "split": moved[1], "paid": moved[2]} if moved else None,
            "parts": [{"label": label, "amount": amount, "colour": colour,
                       "percent": (amount * 100 / total) if total else Decimal(0)}
                      for label, amount, colour in parts if amount > 0]})
    has_entry = select(RevenueEntry.order_item_id)
    unsplit = db.execute(select(
        func.count(), func.sum(case((Order.currency == "USD", 0), else_=OrderItem.line_total_inr)),
        func.sum(case((Order.currency == "USD", OrderItem.line_total_usd), else_=0)))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status == "paid", ~came_to_nothing(), _in(period), OrderItem.id.not_in(has_entry))).one()
    return {"bars": result, "unsplit": {"count": int(unsplit[0] or 0), "inr": Decimal(unsplit[1] or 0),
                                        "usd": Decimal(unsplit[2] or 0)}}


SUMMARY_TABS = {"sold": "What sold", "places": "Where customers are", "gurus": "Earned by gurus and artists"}


def sales_summary(db: Session, preset: str, date_from: date | None, date_to: date | None,
                  tab: str = "sold") -> dict:
    """The overview (every tab) and the chosen tab's own figures only."""
    current, previous = period_for(preset, date_from, date_to)
    now_h, before_h = headline(db, current), headline(db, previous)
    now_d, before_d = discounts(db, current), discounts(db, previous)
    result = {
        "period": current, "previous": previous, "now": now_h, "before": before_h,
        "changes": {k: change(now_h[k], before_h[k]) for k in ("orders", "inr", "usd", "items", "free")},
        "discounts": now_d, "discount_change": change(now_d["inr"], before_d["inr"]),
        "money": money_split(db, current),
    }
    if tab == "places":
        result["places"] = flat_places(places(db, current))
    elif tab == "gurus":
        result["gurus"] = gurus(db, current)
    else:
        areas, items = by_area_and_item(db, current)
        result.update(areas=areas, items=items, area_total=area_totals(areas), free_items=free_items(db, current))
    return result


def export_rows(db: Session, period: Period) -> list[list]:
    """One row per order line. Plain columns, not objects, so a year of sales stays quick."""
    rows = [["Order", "Date", "Customer", "Country", "State", "Status", "Currency", "Item", "Area",
             "New or renewal", "Quantity", "Line total", "Order discount", "Order refunded"]]
    found = list(db.execute(
        select(Order.order_number, Order.created_at, Account.email, DimCountry.name, DimState.name, Order.status,
               Order.currency, Item.title, Item.id, OrderItem.price_kind, OrderItem.quantity,
               OrderItem.line_total_inr, OrderItem.line_total_usd, Order.discount_inr, Order.discount_usd,
               Order.refunded_inr, Order.refunded_usd, came_to_nothing())
        .join(Order, Order.id == OrderItem.order_id).join(Account, Account.id == Order.account_id)
        .join(Item, Item.id == OrderItem.item_id)
        .outerjoin(Profile, Profile.account_id == Order.account_id)
        .outerjoin(DimCountry, DimCountry.id == Profile.country_id)
        .outerjoin(DimState, DimState.id == Profile.state_id)
        .where(Order.status.in_(SOLD), _in(period)).order_by(Order.created_at, OrderItem.id)).all())
    where = item_areas(db, {r[8] for r in found})
    for r in found:
        usd = r[6] == "USD"
        status = "free" if r[17] else r[5]   # came to nothing: a free sign-up, not a sale
        rows.append([r[0], fmt.india(r[1]).strftime("%Y-%m-%d %H:%M"), r[2], r[3] or "", r[4] or "", status, r[6],
                     r[7], where.get(r[8], OTHER)[1], "renewal" if r[9] == "renewal" else "new", r[10],
                     str(r[12] if usd else r[11]), str(r[14] if usd else r[13]), str(r[16] if usd else r[15])])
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
    if "transaction.view" in perms:
        add("transaction.view", db.execute(select(func.count()).select_from(Shipment)
                                           .where(Shipment.status == "preparing")).scalar_one(),
            "parcels to send", "", "/shipments?status=preparing")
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
