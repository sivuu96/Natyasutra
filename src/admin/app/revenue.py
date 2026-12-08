"""How the money from a sale is split, and how contributors are paid.

The split, as the old site worked it out (open question 21, checked on its 3,880 splits: 98.8% match
this exactly; the rest had their settings changed after the sale):
  1. Heads with stage 'off_the_top' (gateway charge, GST, marketing) come off one after another, in the
     heads' order: each is a percentage of what the ones before it left. So a ₹6,000 sale with 5.5%
     gateway, 18% GST and 20% marketing gives 330, then 1,021 (18% of 5,670), then 930 (20% of 4,649).
  2. What is left is shared: heads with stage 'share' (the guru's share, the admin's share) are a
     percentage of what is left.
  3. Heads with stage 'from_share' (TDS) are a percentage of a payee's share, and are kept back from
     that payee. A from_share line with a contributor applies to that contributor's share; without one,
     to every payee share on the rule.
Amounts are rounded to the paisa (or cent), half up. Rounding differences stay with the platform.

One revenue entry per paid order line, worked out when the order is paid (open question 22). A rule
must cover the class (and price, if set) on the day of the sale. Sales with no rule are listed on the
Revenue page, so finance can add a rule and work them out later.

Payouts:
  - A payout settles a contributor's unpaid payee lines, net of what was kept back (TDS), in one currency.
    A revenue line can be in one payout only (the database enforces this).
  - A project fee is a payout with no sale behind it, pointing at the project. A workshop fee (the old
    site's payouts marked Workshop) is the same, for a workshop; neither counts against what sales owe.
  - Gurus are paid once a year, for a financial year (April to March). A payout can be for one year's
    sales, and then says so (period_from, period_to).
  - What a person is owed is a running balance: what their shares earned, less what share-of-sales
    payouts paid or are about to pay. The old site's payments were matched to the oldest sales they
    could cover, but some paid more than that, so the balance, not the list of unmatched sales, is
    what is owed.
  - A person's shares count from their shares_from day, if one is set (Guru Dr Pali Chandra: from 1 April
    2022, as agreed). Shares before it are kept as history and are not owed.
  - The person who requests a payout can't approve it (the database refuses that too). Paying needs
    approval first. Cancelling a payout frees its lines to be paid again.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.content import ValidationError
from app.models import (
    Account, BankAccount, Collection, Contributor, DeductionHead, Item, Order, OrderItem, Payout, PayoutLine,
    RevenueEntry, RevenueLine, SplitRule, SplitRuleLine,
)
from app.web import audit

CENT = Decimal("0.01")
OPEN_PAYOUT = ("requested", "approved", "paid")


def r2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------- rules ----------

def heads(db: Session, active_only: bool = False) -> list[DeductionHead]:
    stmt = select(DeductionHead)
    if active_only:
        stmt = stmt.where(DeductionHead.is_active.is_(True))
    return list(db.execute(stmt.order_by(DeductionHead.sort_order, DeductionHead.title)).scalars())


def rule_lines(db: Session, rule_id: int, active_only: bool = True) -> list[tuple[SplitRuleLine, DeductionHead, Contributor | None]]:
    stmt = (select(SplitRuleLine, DeductionHead, Contributor)
            .join(DeductionHead, DeductionHead.id == SplitRuleLine.head_id)
            .outerjoin(Contributor, Contributor.id == SplitRuleLine.contributor_id)
            .where(SplitRuleLine.rule_id == rule_id))
    if active_only:
        stmt = stmt.where(SplitRuleLine.is_active.is_(True))
    return [tuple(r) for r in db.execute(stmt.order_by(DeductionHead.sort_order, SplitRuleLine.id)).all()]


def find_rule(db: Session, item_id: int, price_id: int | None, on: date) -> SplitRule | None:
    stmt = (select(SplitRule).where(
        SplitRule.item_id == item_id, SplitRule.is_active.is_(True), SplitRule.valid_from <= on,
        or_(SplitRule.valid_to.is_(None), SplitRule.valid_to >= on),
        or_(SplitRule.price_id.is_(None), SplitRule.price_id == price_id))
        .order_by(SplitRule.price_id.is_(None), SplitRule.valid_from.desc(), SplitRule.id.desc()))
    return db.execute(stmt).scalars().first()


def split(gross: Decimal, lines: list[tuple[SplitRuleLine, DeductionHead, Contributor | None]]) -> list[dict]:
    """The amounts a rule gives for a sale. Pure arithmetic, so it is easy to test and to preview."""
    gross = Decimal(gross)
    result = []
    off = [(l, h) for l, h, _ in lines if h.stage == "off_the_top"]
    shares = [(l, h) for l, h, _ in lines if h.stage == "share"]
    kept = [(l, h) for l, h, _ in lines if h.stage == "from_share"]
    left = gross
    for line, head in off:  # one after another, each from what is left
        amount = r2(left * Decimal(line.percent) / 100)
        left -= amount
        result.append({"line": line, "head": head, "contributor_id": line.contributor_id, "amount": amount})
    payee_shares = []
    for line, head in shares:
        amount = r2(left * Decimal(line.percent) / 100)
        entry = {"line": line, "head": head, "contributor_id": line.contributor_id, "amount": amount}
        result.append(entry)
        if head.is_payee_line and line.contributor_id:
            payee_shares.append(entry)
    for line, head in kept:
        targets = [s for s in payee_shares if not line.contributor_id or s["contributor_id"] == line.contributor_id]
        for target in targets:
            amount = r2(target["amount"] * Decimal(line.percent) / 100)
            result.append({"line": line, "head": head, "contributor_id": target["contributor_id"], "amount": amount})
    return result


def check_rule(lines: list[tuple[SplitRuleLine, DeductionHead, Contributor | None]]) -> list[str]:
    """Problems a finance person should see before the rule is used."""
    problems = []
    shares = sum(Decimal(l.percent) for l, h, _ in lines if h.stage == "share")
    for line, head, _ in lines:
        if head.stage == "off_the_top" and Decimal(line.percent) >= 100:
            problems.append(f"“{head.title}” takes {line.percent}% off the top, which leaves nothing to share.")
    if shares > 100:
        problems.append(f"The shares add up to {shares}%, more than everything that is left.")
    elif lines and shares < 100:
        problems.append(f"The shares add up to {shares}%. The other {100 - shares}% is not given to anyone.")
    for line, head, person in lines:
        if head.is_payee_line and not line.contributor_id:
            problems.append(f"“{head.title}” pays a person, but no person is chosen.")
    if not any(h.is_payee_line for _, h, _ in lines):
        problems.append("No line pays a guru or artist.")
    return problems


def create_rule(db: Session, actor: Account, item_id: int | None, price_id: int | None, valid_from: date | None,
                valid_to: date | None) -> SplitRule:
    item = db.get(Item, item_id) if item_id else None
    if item is None:
        raise ValidationError("Choose the class or album this rule is for.")
    if valid_from is None:
        raise ValidationError("Enter the date the rule starts.")
    if valid_to and valid_to < valid_from:
        raise ValidationError("The end date must be on or after the start date.")
    rule = SplitRule(item_id=item.id, price_id=price_id, valid_from=valid_from, valid_to=valid_to, is_active=True,
                     created_by=actor.id, created_at=datetime.utcnow())
    db.add(rule)
    db.flush()
    audit(db, actor, "split_rule.create", "split_rule", rule.id,
          after={"item": item.title, "from": valid_from, "to": valid_to})
    db.commit()
    return rule


def copy_rule(db: Session, actor: Account, rule: SplitRule, valid_from: date | None) -> SplitRule:
    """Close this rule the day before valid_from and start a copy of it on valid_from."""
    if valid_from is None or valid_from <= rule.valid_from:
        raise ValidationError("The new rule must start after this one starts.")
    from datetime import timedelta
    new = SplitRule(item_id=rule.item_id, price_id=rule.price_id, valid_from=valid_from, valid_to=rule.valid_to,
                    is_active=True, created_by=actor.id, created_at=datetime.utcnow())
    rule.valid_to = valid_from - timedelta(days=1)
    db.add(new)
    db.flush()
    for line, _, _ in rule_lines(db, rule.id):
        db.add(SplitRuleLine(rule_id=new.id, head_id=line.head_id, contributor_id=line.contributor_id,
                             percent=line.percent, is_active=True))
    audit(db, actor, "split_rule.copy", "split_rule", new.id, after={"copied_from": rule.id, "from": valid_from})
    db.commit()
    return new


def add_rule_line(db: Session, actor: Account, rule: SplitRule, head_id: int | None, contributor_id: int | None,
                  percent: Decimal | None) -> None:
    head = db.get(DeductionHead, head_id) if head_id else None
    if head is None:
        raise ValidationError("Choose what the line is for.")
    if percent is None or percent < 0 or percent > 100:
        raise ValidationError("Enter a percentage between 0 and 100.")
    if head.is_payee_line and not contributor_id:
        raise ValidationError(f"“{head.title}” pays a person. Choose who.")
    db.add(SplitRuleLine(rule_id=rule.id, head_id=head.id, contributor_id=contributor_id or None, percent=percent,
                         is_active=True))
    audit(db, actor, "split_rule.add_line", "split_rule", rule.id,
          after={"head": head.title, "percent": percent, "contributor_id": contributor_id})
    db.commit()


def remove_rule_line(db: Session, actor: Account, rule: SplitRule, line_id: int) -> None:
    line = db.get(SplitRuleLine, line_id)
    if line is None or line.rule_id != rule.id:
        raise ValidationError("That line is not on this rule.")
    used = db.execute(select(func.count()).select_from(RevenueLine).where(RevenueLine.rule_line_id == line.id)).scalar_one()
    if used:
        line.is_active = False      # sales already used it: keep it for the record
    else:
        db.delete(line)
    audit(db, actor, "split_rule.remove_line", "split_rule", rule.id, before={"line": line_id})
    db.commit()


# ---------- revenue entries ----------

def gross_for(line: OrderItem, order: Order) -> Decimal:
    value = line.line_total_usd if order.currency == "USD" else line.line_total_inr
    return Decimal(value or 0)


def calculate_entry(db: Session, line: OrderItem, order: Order) -> RevenueEntry | None:
    if db.execute(select(RevenueEntry.id).where(RevenueEntry.order_item_id == line.id)).first():
        return None
    rule = find_rule(db, line.item_id, line.price_id, order.created_at.date())
    if rule is None:
        return None
    entry = RevenueEntry(order_item_id=line.id, rule_id=rule.id, gross_amount=gross_for(line, order),
                         currency=order.currency, status="calculated", created_at=datetime.utcnow())
    db.add(entry)
    db.flush()
    for part in split(entry.gross_amount, rule_lines(db, rule.id)):
        db.add(RevenueLine(entry_id=entry.id, head_id=part["head"].id, contributor_id=part["contributor_id"],
                           amount=part["amount"], rule_line_id=part["line"].id))
    db.flush()
    return entry


def sales_without_revenue(db: Session, limit: int = 200) -> list[tuple[OrderItem, Order, Item]]:
    has_entry = select(RevenueEntry.order_item_id)
    return [tuple(r) for r in db.execute(
        select(OrderItem, Order, Item).join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id)
        .where(Order.status == "paid", OrderItem.id.not_in(has_entry))
        .order_by(Order.created_at.desc()).limit(limit)).all()]


def calculate_missing(db: Session, actor: Account) -> tuple[int, int]:
    made, still = 0, 0
    for line, order, _ in sales_without_revenue(db, limit=5000):
        if calculate_entry(db, line, order) is not None:
            made += 1
        else:
            still += 1
    if made:
        audit(db, actor, "revenue.calculate", "revenue", None, after={"entries": made})
    db.commit()
    return made, still


def reverse_for_order(db: Session, order: Order) -> None:
    line_ids = select(OrderItem.id).where(OrderItem.order_id == order.id)
    for entry in db.execute(select(RevenueEntry).where(RevenueEntry.order_item_id.in_(line_ids))).scalars():
        entry.status = "reversed"


def entries_for_lines(db: Session, order_item_ids: list[int]) -> list[tuple[RevenueEntry, list]]:
    entries = list(db.execute(select(RevenueEntry).where(RevenueEntry.order_item_id.in_(order_item_ids or [0]))).scalars())
    lines: dict[int, list] = defaultdict(list)
    for row in db.execute(
            select(RevenueLine, DeductionHead, Contributor).join(DeductionHead, DeductionHead.id == RevenueLine.head_id)
            .outerjoin(Contributor, Contributor.id == RevenueLine.contributor_id)
            .where(RevenueLine.entry_id.in_([e.id for e in entries] or [0]))
            .order_by(DeductionHead.sort_order, RevenueLine.id)).all():
        lines[row[0].entry_id].append(tuple(row))
    return [(entry, lines[entry.id]) for entry in entries]


def entries_query(contributor_id: int | None = None, item_id: int | None = None, date_from: date | None = None,
                  date_to: date | None = None):
    stmt = (select(RevenueEntry, OrderItem, Order, Item).join(OrderItem, OrderItem.id == RevenueEntry.order_item_id)
            .join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id))
    if contributor_id:
        stmt = stmt.where(RevenueEntry.id.in_(select(RevenueLine.entry_id)
                                              .where(RevenueLine.contributor_id == contributor_id)))
    if item_id:
        stmt = stmt.where(OrderItem.item_id == item_id)
    if date_from:
        stmt = stmt.where(Order.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        from datetime import timedelta
        stmt = stmt.where(Order.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    return stmt.order_by(Order.created_at.desc(), RevenueEntry.id.desc())


# ---------- what each contributor is owed ----------

def _live_lines(*columns):
    """A person's lines on live (not reversed) entries, from the day their shares count. The platform's
    own production credit (in-house) is never owed: its share stays with the platform."""
    return (select(*columns).join(RevenueEntry, RevenueEntry.id == RevenueLine.entry_id)
            .join(DeductionHead, DeductionHead.id == RevenueLine.head_id)
            .join(Contributor, Contributor.id == RevenueLine.contributor_id)
            .where(RevenueEntry.status == "calculated", Contributor.is_in_house.is_(False),
                   or_(Contributor.shares_from.is_(None), RevenueEntry.created_at >= Contributor.shares_from)))


# ---------- financial years (April to March) ----------

def fy_start(day: date | datetime) -> int:
    """The year a financial year starts in: 2024 for April 2024 to March 2025."""
    return day.year if day.month >= 4 else day.year - 1


def fy_range(year: int) -> tuple[date, date]:
    return date(year, 4, 1), date(year + 1, 3, 31)


def fy_label(year: int) -> str:
    return f"{year}–{str(year + 1)[-2:]}"


PAYEE = and_(DeductionHead.is_payee_line.is_(True), DeductionHead.stage != "from_share")
KEPT = DeductionHead.stage == "from_share"


def payee_lines(db: Session, contributor_id: int | None = None) -> list[dict]:
    """Every payee share on a live (not reversed) entry, with what was kept back from it and whether it
    is already in a payout.

    What is kept back (TDS) is recorded per sale and person, not per share. When one person has two
    shares in the same sale (guru and co-teacher, say), all of it is taken from their first share, so
    each share is still listed and the total is right."""
    stmt = _live_lines(RevenueLine, RevenueEntry, DeductionHead).where(or_(PAYEE, KEPT)).order_by(RevenueLine.id)
    if contributor_id:
        stmt = stmt.where(RevenueLine.contributor_id == contributor_id)
    shares: list[dict] = []
    first: dict[tuple[int, int], dict] = {}
    kept: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for line, entry, head in db.execute(stmt).all():
        key = (entry.id, line.contributor_id)
        if head.stage == "from_share":
            kept[key] += Decimal(line.amount)
        else:
            share = {"line": line, "entry": entry, "head": head, "contributor_id": line.contributor_id,
                     "currency": entry.currency, "share": Decimal(line.amount), "kept": Decimal("0")}
            shares.append(share)
            first.setdefault(key, share)
    for key, amount in kept.items():
        if key in first:
            first[key]["kept"] += amount
    paid_status = dict(db.execute(
        select(PayoutLine.revenue_line_id, Payout.status).join(Payout, Payout.id == PayoutLine.payout_id)
        .where(PayoutLine.revenue_line_id.in_([s["line"].id for s in shares] or [0]))).all())
    for share in shares:
        share["net"] = share["share"] - share["kept"]
        share["payout_status"] = paid_status.get(share["line"].id)
    return shares


def balances(db: Session) -> list[dict]:
    """Per person and currency, a running balance: earned (their shares, less what was kept back),
    in a payout waiting (requested or approved), paid, and owed = earned - waiting - paid.

    Only share-of-sales payouts count; project and workshop fees are paid apart from sales. Added up by
    the database, so it stays quick however many sales there are."""
    first_share = (_live_lines(RevenueLine.entry_id, RevenueLine.contributor_id,
                               func.min(RevenueLine.id).label("line_id"))
                   .where(PAYEE).group_by(RevenueLine.entry_id, RevenueLine.contributor_id).subquery())
    shares = (_live_lines(RevenueLine.contributor_id, RevenueEntry.currency, func.sum(RevenueLine.amount))
              .where(PAYEE).group_by(RevenueLine.contributor_id, RevenueEntry.currency))
    # what was kept back counts against the person's share in the same sale, as in payee_lines
    kept = (_live_lines(RevenueLine.contributor_id, RevenueEntry.currency, -func.sum(RevenueLine.amount))
            .where(KEPT)
            .join(first_share, and_(first_share.c.entry_id == RevenueLine.entry_id,
                                    first_share.c.contributor_id == RevenueLine.contributor_id))
            .group_by(RevenueLine.contributor_id, RevenueEntry.currency))
    payouts = (select(Payout.contributor_id, Payout.currency,
                      func.sum(case((Payout.status == "paid", Payout.amount), else_=0)),
                      func.sum(case((Payout.status.in_(("requested", "approved")), Payout.amount), else_=0)))
               .where(Payout.kind == "sales_share").group_by(Payout.contributor_id, Payout.currency))
    totals: dict[tuple[int, str], dict] = {}

    def row(contributor_id: int, currency: str) -> dict:
        return totals.setdefault((contributor_id, currency), {
            "contributor_id": contributor_id, "currency": currency, "earned": Decimal("0"),
            "waiting": Decimal("0"), "paid": Decimal("0"), "owed": Decimal("0")})

    for contributor_id, currency, amount in [*db.execute(shares).all(), *db.execute(kept).all()]:
        row(contributor_id, currency)["earned"] += Decimal(amount or 0)
    for contributor_id, currency, paid, waiting in db.execute(payouts).all():
        if not paid and not waiting:  # only cancelled payouts
            continue
        entry = row(contributor_id, currency)
        entry["paid"] += Decimal(paid or 0)
        entry["waiting"] += Decimal(waiting or 0)
    for key, entry in list(totals.items()):
        entry["owed"] = entry["earned"] - entry["waiting"] - entry["paid"]
        if not (entry["earned"] or entry["waiting"] or entry["paid"]):  # credited on a split at 0%
            del totals[key]
    names = dict(db.execute(select(Contributor.id, Contributor.display_name)
                            .where(Contributor.id.in_([k[0] for k in totals] or [0]))).all())
    rows = sorted(totals.values(), key=lambda r: (-r["owed"], names.get(r["contributor_id"], "")))
    for entry in rows:
        entry["name"] = names.get(entry["contributor_id"], "?")
    return rows


def balance(db: Session, contributor_id: int, currency: str) -> dict | None:
    return next((b for b in balances(db) if b["contributor_id"] == contributor_id and b["currency"] == currency),
                None)


def unpaid_shares(db: Session, contributor_id: int, currency: str | None = None,
                  year: int | None = None) -> list[dict]:
    """A person's shares not in a payout yet; with year, only sales in that financial year."""
    shares = [s for s in payee_lines(db, contributor_id) if s["payout_status"] in (None, "cancelled")]
    if currency:
        shares = [s for s in shares if s["currency"] == currency]
    if year is not None:
        shares = [s for s in shares if fy_start(s["entry"].created_at) == year]
    if shares:
        details = {r[0]: (r[1], r[2]) for r in db.execute(
            select(RevenueEntry.id, Order, Item).join(OrderItem, OrderItem.id == RevenueEntry.order_item_id)
            .join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id)
            .where(RevenueEntry.id.in_([s["entry"].id for s in shares]))).all()}
        for share in shares:
            share["order"], share["item"] = details.get(share["entry"].id, (None, None))
    return sorted(shares, key=lambda s: s["entry"].created_at)


def unpaid_years(db: Session, contributor_id: int, currency: str) -> list[tuple[int, Decimal]]:
    """The financial years with shares not in a payout yet, newest first, with what they add up to."""
    years: dict[int, Decimal] = defaultdict(Decimal)
    for share in unpaid_shares(db, contributor_id, currency):
        years[fy_start(share["entry"].created_at)] += share["net"]
    return sorted(years.items(), reverse=True)


def set_shares_from(db: Session, actor: Account, person: Contributor, day: date | None) -> None:
    """The day from which the person's shares of sales count as earned; None for all of them."""
    before = person.shares_from
    person.shares_from = day
    audit(db, actor, "contributor.shares_from", "contributor", person.id,
          before={"shares_from": before}, after={"shares_from": day})
    db.commit()


# ---------- payouts ----------

def default_bank(db: Session, contributor_id: int) -> BankAccount | None:
    return db.execute(select(BankAccount).where(BankAccount.contributor_id == contributor_id,
                                                BankAccount.is_active.is_(True))
                      .order_by(BankAccount.is_verified.desc(), BankAccount.id.desc())).scalars().first()


def request_payout(db: Session, actor: Account, contributor_id: int, currency: str, line_ids: list[int],
                   remarks: str | None, year: int | None = None) -> Payout:
    person = db.get(Contributor, contributor_id)
    if person is not None and person.is_in_house:
        raise ValidationError("This is the platform's own production credit (in-house); it is never paid.")
    if not line_ids:
        raise ValidationError("Tick the sales this payout is for.")
    shares = {s["line"].id: s for s in unpaid_shares(db, contributor_id, currency, year)}
    chosen = [shares[i] for i in line_ids if i in shares]
    if len(chosen) != len(set(line_ids)):
        raise ValidationError("Some of those sales are already in another payout, or are not this person's. "
                              "Reload the page and try again.")
    amount = sum((s["net"] for s in chosen), Decimal("0"))
    if amount <= 0:
        raise ValidationError("Those sales add up to nothing to pay.")
    bank = default_bank(db, contributor_id)
    period = fy_range(year) if year is not None else (None, None)
    payout = Payout(contributor_id=contributor_id, bank_account_id=bank.id if bank else None, kind="sales_share",
                    period_from=period[0], period_to=period[1],
                    amount=amount, currency=currency, status="requested", requested_by=actor.id,
                    remarks=(remarks or "").strip()[:500] or None, created_at=datetime.utcnow())
    db.add(payout)
    db.flush()
    for share in chosen:
        # a cancelled payout's lines are deleted on cancel, so the unique key is free again
        db.add(PayoutLine(payout_id=payout.id, revenue_line_id=share["line"].id, amount=share["net"]))
    audit(db, actor, "payout.request", "payout", payout.id,
          after={"contributor_id": contributor_id, "amount": amount, "currency": currency, "sales": len(chosen),
                 "year": fy_label(year) if year is not None else None})
    db.commit()
    return payout


def request_project_fee(db: Session, actor: Account, contributor_id: int | None, project_id: int | None,
                        amount: Decimal | None, currency: str, remarks: str | None) -> Payout:
    if not contributor_id or db.get(Contributor, contributor_id) is None:
        raise ValidationError("Choose who is being paid.")
    project = db.get(Collection, project_id) if project_id else None
    if project is None or project.kind != "project":
        raise ValidationError("Choose the project this fee is for.")
    if amount is None or amount <= 0:
        raise ValidationError("Enter the fee, more than zero.")
    if not (remarks or "").strip():
        raise ValidationError("Say what the fee is for, for the record.")
    bank = default_bank(db, contributor_id)
    payout = Payout(contributor_id=contributor_id, bank_account_id=bank.id if bank else None, kind="project_fee",
                    project_item_id=project.item_id, amount=amount, currency=currency, status="requested",
                    requested_by=actor.id, remarks=remarks.strip()[:500], created_at=datetime.utcnow())
    db.add(payout)
    db.flush()
    db.add(PayoutLine(payout_id=payout.id, revenue_line_id=None, amount=amount))
    audit(db, actor, "payout.request_project_fee", "payout", payout.id,
          after={"contributor_id": contributor_id, "project": project_id, "amount": amount, "currency": currency})
    db.commit()
    return payout


def approve(db: Session, actor: Account, payout: Payout) -> None:
    if payout.status != "requested":
        raise ValidationError("Only a payout waiting for approval can be approved.")
    if payout.requested_by == actor.id:
        raise ValidationError("You requested this payout, so someone else must approve it.")
    payout.status, payout.approved_by, payout.approved_at = "approved", actor.id, datetime.utcnow()
    audit(db, actor, "payout.approve", "payout", payout.id)
    db.commit()


def mark_paid(db: Session, actor: Account, payout: Payout, paid_on: date | None, reference: str | None) -> None:
    if payout.status != "approved":
        raise ValidationError("A payout must be approved before it is paid.")
    if not (reference or "").strip():
        raise ValidationError("Enter the bank's payment reference.")
    payout.status, payout.paid_on = "paid", paid_on or datetime.utcnow().date()
    payout.payment_reference = reference.strip()[:100]
    audit(db, actor, "payout.paid", "payout", payout.id, after={"paid_on": payout.paid_on, "reference": reference})
    db.commit()


def cancel(db: Session, actor: Account, payout: Payout, reason: str | None) -> None:
    if payout.status not in ("requested", "approved"):
        raise ValidationError("A paid or cancelled payout can't be cancelled.")
    if not (reason or "").strip():
        raise ValidationError("Say why the payout is cancelled.")
    payout.status = "cancelled"
    payout.remarks = ((payout.remarks or "") + f" | Cancelled: {reason.strip()}")[:500]
    for line in db.execute(select(PayoutLine).where(PayoutLine.payout_id == payout.id,
                                                    PayoutLine.revenue_line_id.is_not(None))).scalars():
        db.delete(line)
    audit(db, actor, "payout.cancel", "payout", payout.id, after={"reason": reason.strip()[:200]})
    db.commit()


def payout_lines(db: Session, payout_id: int) -> list[tuple]:
    return [tuple(r) for r in db.execute(
        select(PayoutLine, RevenueLine, RevenueEntry, OrderItem, Order, Item)
        .outerjoin(RevenueLine, RevenueLine.id == PayoutLine.revenue_line_id)
        .outerjoin(RevenueEntry, RevenueEntry.id == RevenueLine.entry_id)
        .outerjoin(OrderItem, OrderItem.id == RevenueEntry.order_item_id)
        .outerjoin(Order, Order.id == OrderItem.order_id)
        .outerjoin(Item, Item.id == OrderItem.item_id)
        .where(PayoutLine.payout_id == payout_id).order_by(PayoutLine.id)).all()]


def payouts_query(status: str = "", contributor_id: int | None = None):
    stmt = select(Payout, Contributor).join(Contributor, Contributor.id == Payout.contributor_id)
    if status:
        stmt = stmt.where(Payout.status == status)
    if contributor_id:
        stmt = stmt.where(Payout.contributor_id == contributor_id)
    return stmt.order_by(Payout.created_at.desc(), Payout.id.desc())


def rules_query(item_id: int | None = None, active: str = "1"):
    stmt = select(SplitRule, Item).join(Item, Item.id == SplitRule.item_id)
    if item_id:
        stmt = stmt.where(SplitRule.item_id == item_id)
    if active == "1":
        stmt = stmt.where(SplitRule.is_active.is_(True))
    return stmt.order_by(Item.title, SplitRule.valid_from.desc())


def no_rule_items(db: Session) -> list[Item]:
    """Live classes with no active rule for today."""
    today = datetime.utcnow().date()
    covered = select(SplitRule.item_id).where(SplitRule.is_active.is_(True), SplitRule.valid_from <= today,
                                              or_(SplitRule.valid_to.is_(None), SplitRule.valid_to >= today))
    return list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        and_(Collection.kind == "programme", Item.status == "published", Item.deleted_at.is_(None),
             Item.id.not_in(covered))).order_by(Item.title)).scalars())
