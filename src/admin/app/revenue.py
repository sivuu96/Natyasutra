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

Where the percentages come from (layers, 2026-12-11; rev_rate), as they stood on the
day of the sale, most specific first:
  1. A class exception (a rule of kind 'exception'): only what differs for that class, such as its
     marketing, or who is paid what share (co-teachers, a special agreement). A group exception does the
     same for several classes at once (for example a guru's classes launched before a date, ticked by
     hand; 054). A class's own exception comes before a group's.
  2. The guru's own share (rev_rate with a contributor): for the class's main teacher.
  3. The site rates (rev_rate with no contributor): gateway, GST, marketing, TDS, and the standard
     guru share (40%). The platform's share is what is left after the payee shares.
  Without an exception, only the main teacher is paid. TDS is one site rate for everyone.
  A 'full' rule (the old site's, every line given) still splits the sales in its dates, as before.
Changes are forward only: rates, shares and exceptions start today or later, and anything a sale has
used is locked. Each revenue line keeps the percentage it used, so worked-out sales never move. A
mistake in a past sale is put right with a correction, not by changing the rule behind it.

One revenue entry per paid order line, worked out when the order is paid (open question 22). Sales
that can't be split (no rates yet, or no one to pay) are listed on the Revenue page, so finance can
put that right and work them out later.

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
  - A payment is recorded once it is made, with the day it was paid, which can be in the past: no request
    or approval step (review, 2026-12-13: "we don't request, we pay"; 055). Cancelling a recorded
    payment (a mistake) frees its lines to be paid again; the old site's payments can't be cancelled.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.content import ValidationError
from app.models import (
    Account, BankAccount, Collection, Contributor, DeductionHead, DimRole, Item, ItemContributor, Order, OrderItem,
    Payout, PayoutLine, Rate, RevenueEntry, RevenueLine, SplitRule, SplitRuleItem, SplitRuleLine,
)
from app.web import audit

CENT = Decimal("0.01")
OPEN_PAYOUT = ("requested", "approved", "paid")


def r2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------- heads ----------

def today() -> date:
    return datetime.utcnow().date()


def _memo(db: Session, key: tuple, compute):
    """A lookup kept for the length of a check that asks it again and again (no_rule_items). Outside one,
    nothing is kept, so a change made in the same request is always seen."""
    memo = db.info.get("revenue_memo")
    if memo is None:
        return compute()
    if key not in memo:
        memo[key] = compute()
    return memo[key]


def heads(db: Session, active_only: bool = False) -> list[DeductionHead]:
    def compute():
        stmt = select(DeductionHead)
        if active_only:
            stmt = stmt.where(DeductionHead.is_active.is_(True))
        return list(db.execute(stmt.order_by(DeductionHead.sort_order, DeductionHead.title)).scalars())
    return _memo(db, ("heads", active_only), compute)


def payee_head(db: Session) -> DeductionHead | None:
    """The head that pays a guru their share (the first share that pays a person)."""
    return next((h for h in heads(db, active_only=True) if h.stage == "share" and h.is_payee_line), None)


def platform_head(db: Session) -> DeductionHead | None:
    """The platform's share: what is left after the shares that pay people."""
    return next((h for h in heads(db, active_only=True) if h.stage == "share" and not h.is_payee_line), None)


def site_rate_heads(db: Session) -> list[DeductionHead]:
    """What a site rate can be set for: what comes off the top, what is kept back from a share (TDS),
    and the standard share of a guru. The platform's share has none: it is what is left."""
    return [h for h in heads(db, active_only=True) if h.stage in ("off_the_top", "from_share") or h.is_payee_line]


def exception_heads(db: Session) -> list[DeductionHead]:
    """What a class exception can set: what comes off the top (such as marketing) and who is paid what
    share. TDS is one rate for everyone, and the platform's share is what is left."""
    return [h for h in heads(db, active_only=True) if h.stage == "off_the_top" or h.is_payee_line]


# ---------- rates: the site's, and a person's own share ----------

def _rate_at(db: Session, head_id: int, contributor_id: int | None, on: date) -> Rate | None:
    who = Rate.contributor_id.is_(None) if contributor_id is None else Rate.contributor_id == contributor_id
    return _memo(db, ("rate", head_id, contributor_id, on), lambda: db.execute(
        select(Rate).where(Rate.head_id == head_id, who, Rate.valid_from <= on)
        .order_by(Rate.valid_from.desc(), Rate.id.desc())).scalars().first())


def site_rates(db: Session, on: date) -> dict[int, Rate]:
    """Each head's site rate on a day."""
    found = {}
    for head in heads(db, active_only=True):
        rate = _rate_at(db, head.id, None, on)
        if rate is not None:
            found[head.id] = rate
    return found


def person_share(db: Session, contributor_id: int, head_id: int, on: date) -> Rate | None:
    """Where a person's share comes from on a day: their own rate, else the site's standard share."""
    own = _rate_at(db, head_id, contributor_id, on)
    if own is not None and own.percent is not None:
        return own
    return _rate_at(db, head_id, None, on)


def site_rate_rows(db: Session) -> list[tuple[Rate, DeductionHead]]:
    return [tuple(r) for r in db.execute(
        select(Rate, DeductionHead).join(DeductionHead, DeductionHead.id == Rate.head_id)
        .where(Rate.contributor_id.is_(None)).order_by(DeductionHead.sort_order, Rate.valid_from.desc())).all()]


def own_share_rows(db: Session, contributor_id: int | None = None) -> list[tuple[Rate, DeductionHead, Contributor]]:
    """People's own shares, newest first."""
    stmt = (select(Rate, DeductionHead, Contributor).join(DeductionHead, DeductionHead.id == Rate.head_id)
            .join(Contributor, Contributor.id == Rate.contributor_id))
    if contributor_id:
        stmt = stmt.where(Rate.contributor_id == contributor_id)
    return [tuple(r) for r in db.execute(stmt.order_by(Contributor.display_name, Rate.valid_from.desc())).all()]


def rate_used(db: Session, rate_id: int) -> bool:
    return db.execute(select(RevenueLine.id).where(RevenueLine.rate_id == rate_id).limit(1)).first() is not None


def set_rate(db: Session, actor: Account, head_id: int | None, percent: Decimal | None, valid_from: date | None,
             contributor_id: int | None = None, note: str | None = None, allow_past: bool = False) -> Rate:
    """A site rate (no contributor) or a person's own share, from a date. For a person, percent None
    means back to the site's standard share from that date. Forward only: today or later."""
    head = db.get(DeductionHead, head_id) if head_id else None
    if head is None or not head.is_active:
        raise ValidationError("Choose what the rate is for.")
    person = db.get(Contributor, contributor_id) if contributor_id else None
    if contributor_id and person is None:
        raise ValidationError("Choose the person.")
    if person is None:
        if head not in site_rate_heads(db):
            raise ValidationError(f"“{head.title}” is what is left after the shares, so it has no rate of its own.")
        if percent is None:
            raise ValidationError("Enter a percentage between 0 and 100.")
    elif not head.is_payee_line:
        raise ValidationError("A person's own rate can only be their share of a sale.")
    if percent is not None and (percent < 0 or percent > 100):
        raise ValidationError("Enter a percentage between 0 and 100.")
    if valid_from is None:
        raise ValidationError("Enter the date it starts.")
    if not allow_past and valid_from < today():
        raise ValidationError("A change starts today or later. Sales before then keep what they were worked out with.")
    who = Rate.contributor_id.is_(None) if person is None else Rate.contributor_id == person.id
    rate = db.execute(select(Rate).where(Rate.head_id == head.id, who, Rate.valid_from == valid_from)).scalars().first()
    before = None
    if rate is not None:
        if rate_used(db, rate.id):
            raise ValidationError("Sales have already used the rate from that day. Start the change on a later day.")
        before = {"percent": rate.percent}
        rate.percent, rate.note = percent, note
    else:
        rate = Rate(head_id=head.id, contributor_id=person.id if person else None, percent=percent,
                    valid_from=valid_from, note=note, created_by=actor.id, created_at=datetime.utcnow())
        db.add(rate)
    db.flush()
    audit(db, actor, "rate.set", "rate", rate.id, before=before,
          after={"head": head.title, "person": person.display_name if person else None,
                 "percent": percent if percent is not None else "standard", "from": valid_from})
    db.commit()
    return rate


def rate_locked(db: Session, rate: Rate) -> bool:
    """Started before today, or used by a sale: it stays as it is."""
    return rate.valid_from < today() or rate_used(db, rate.id)


def share_summary(db: Session, contributor_id: int) -> dict | None:
    """A person's share of sales today: their own, or the site's standard; and their own rows."""
    head = payee_head(db)
    if head is None:
        return None
    on = today()
    own = _rate_at(db, head.id, contributor_id, on)
    rows = own_share_rows(db, contributor_id)
    return {"head": head, "own": own if own is not None and own.percent is not None else None,
            "standard": _rate_at(db, head.id, None, on), "rows": rows,
            "locked": {r.id for r, _, _ in rows if rate_locked(db, r)}}


def delete_rate(db: Session, actor: Account, rate: Rate) -> None:
    """Take back a change that hasn't been used and hasn't started before today."""
    if rate_used(db, rate.id):
        raise ValidationError("Sales have used this rate, so it stays. Start a new change on a later day instead.")
    if rate.valid_from < today():
        raise ValidationError("Only a change that starts today or later can be taken back.")
    audit(db, actor, "rate.delete", "rate", rate.id,
          before={"head_id": rate.head_id, "contributor_id": rate.contributor_id, "percent": rate.percent,
                  "from": rate.valid_from})
    db.delete(rate)
    db.commit()


# ---------- what a sale is split by ----------

@dataclass
class Part:
    """One line of a split before it is worked out: a head, a percentage, who it pays, and where the
    percentage came from (a rule line, a rate, or neither: the platform's share is what is left)."""
    head: DeductionHead
    percent: Decimal
    contributor_id: int | None = None
    rule_line: SplitRuleLine | None = None
    rate_id: int | None = None


def _as_parts(lines) -> list[Part]:
    """Rule lines (line, head, person) or parts, as parts."""
    return [l if isinstance(l, Part) else
            Part(head=l[1], percent=Decimal(l[0].percent), contributor_id=l[0].contributor_id, rule_line=l[0])
            for l in lines]


def rule_lines(db: Session, rule_id: int, active_only: bool = True) -> list[tuple[SplitRuleLine, DeductionHead, Contributor | None]]:
    stmt = (select(SplitRuleLine, DeductionHead, Contributor)
            .join(DeductionHead, DeductionHead.id == SplitRuleLine.head_id)
            .outerjoin(Contributor, Contributor.id == SplitRuleLine.contributor_id)
            .where(SplitRuleLine.rule_id == rule_id))
    if active_only:
        stmt = stmt.where(SplitRuleLine.is_active.is_(True))
    return _memo(db, ("rule_lines", rule_id, active_only), lambda: [
        tuple(r) for r in db.execute(stmt.order_by(DeductionHead.sort_order, SplitRuleLine.id)).all()])


def _main_teachers(item_ids=None):
    stmt = (select(ItemContributor.item_id, ItemContributor.contributor_id)
            .join(DimRole, DimRole.id == ItemContributor.role_id).where(DimRole.code == "primary"))
    if item_ids is not None:
        stmt = stmt.where(ItemContributor.item_id.in_(item_ids))
    return stmt.order_by(ItemContributor.item_id, ItemContributor.display_order, ItemContributor.contributor_id)


def main_teacher_id(db: Session, item_id: int) -> int | None:
    return _memo(db, ("main_teacher", item_id), lambda: next(
        (cid for _, cid in db.execute(_main_teachers([item_id])).all()), None))


def find_rule(db: Session, item_id: int, price_id: int | None, on: date) -> SplitRule | None:
    """The rule covering a sale: a class exception first, then an old site rule (one for the sale's price
    before one for any price)."""
    in_force = select(SplitRule).where(
        SplitRule.is_active.is_(True), SplitRule.valid_from <= on,
        or_(SplitRule.valid_to.is_(None), SplitRule.valid_to >= on),
        or_(SplitRule.price_id.is_(None), SplitRule.price_id == price_id))
    key = ("find_rule", item_id, price_id, on)
    memo = db.info.get("revenue_memo")
    if memo is not None and key in memo:
        return memo[key]
    in_group = SplitRule.id.in_(select(SplitRuleItem.rule_id).where(SplitRuleItem.item_id == item_id))
    for kind, covers in (("exception", SplitRule.item_id == item_id), ("exception", in_group),
                         ("full", SplitRule.item_id == item_id)):
        rule = db.execute(in_force.where(SplitRule.kind == kind, covers).order_by(
            SplitRule.price_id.is_(None), SplitRule.valid_from.desc(), SplitRule.id.desc())).scalars().first()
        if rule is not None:
            return rule
    return None


def rule_items(db: Session, rule: SplitRule) -> list[Item]:
    """The classes a rule covers: its own class, or a group exception's classes (A to Z)."""
    if rule.item_id is not None:
        item = db.get(Item, rule.item_id)
        return [item] if item else []
    return list(db.execute(select(Item).join(SplitRuleItem, SplitRuleItem.item_id == Item.id)
                           .where(SplitRuleItem.rule_id == rule.id).order_by(Item.title)).scalars())


def rule_title(db: Session, rule: SplitRule) -> str:
    if rule.item_id is None:
        return rule.name or "Group exception"
    item = db.get(Item, rule.item_id)
    return item.title if item else "A class"


def layered_parts(db: Session, item_id: int, on: date, exception: SplitRule | None = None) -> list[Part] | None:
    """The parts from the layers: the exception's own lines, else the rates. None when there are no
    site rates on that day, or nobody to pay (no exception shares and no main teacher)."""
    site = site_rates(db, on)
    if not site:
        return None
    own_top: dict[int, Part] = {}
    payees: list[Part] = []
    if exception is not None:
        for line, head, _ in rule_lines(db, exception.id):
            part = Part(head=head, percent=Decimal(line.percent), contributor_id=line.contributor_id, rule_line=line)
            if head.is_payee_line:
                payees.append(part)
            elif head.stage == "off_the_top":
                own_top[head.id] = part
    active = heads(db, active_only=True)
    parts = []
    for head in active:
        if head.stage != "off_the_top":
            continue
        if head.id in own_top:
            parts.append(own_top[head.id])
        elif head.id in site:
            parts.append(Part(head=head, percent=Decimal(site[head.id].percent), rate_id=site[head.id].id))
    if not payees:
        head, teacher = payee_head(db), main_teacher_id(db, item_id)
        if head is None or teacher is None:
            return None
        rate = person_share(db, teacher, head.id, on)
        if rate is None or rate.percent is None:
            return None
        payees.append(Part(head=head, percent=Decimal(rate.percent), contributor_id=teacher, rate_id=rate.id))
    parts.extend(payees)
    rest = platform_head(db)
    if rest is not None:
        parts.append(Part(head=rest, percent=max(Decimal(100) - sum(p.percent for p in payees), Decimal(0))))
    for head in active:
        if head.stage == "from_share" and head.id in site:
            parts.append(Part(head=head, percent=Decimal(site[head.id].percent), rate_id=site[head.id].id))
    return parts


def resolve(db: Session, item_id: int, price_id: int | None, on: date) -> tuple[SplitRule | None, list[Part]] | None:
    """What a sale of this item on this day is split by, and the rule behind it (None when the rates
    alone give it). None when it can't be split."""
    rule = find_rule(db, item_id, price_id, on)
    if rule is not None and rule.kind == "full":
        return rule, _as_parts(rule_lines(db, rule.id))
    parts = layered_parts(db, item_id, on, rule)
    return None if parts is None else (rule, parts)


def split(gross: Decimal, lines) -> list[dict]:
    """The amounts for a sale. Pure arithmetic, so it is easy to test and to preview. lines: parts, or
    rule lines (line, head, person)."""
    gross = Decimal(gross)
    parts = _as_parts(lines)
    result = []

    def add(part: Part, contributor_id, amount):
        entry = {"line": part.rule_line, "head": part.head, "contributor_id": contributor_id, "amount": amount,
                 "percent": part.percent, "rate_id": part.rate_id}
        result.append(entry)
        return entry

    left = gross
    for part in (p for p in parts if p.head.stage == "off_the_top"):  # one after another, each from what is left
        amount = r2(left * part.percent / 100)
        left -= amount
        add(part, part.contributor_id, amount)
    payee_shares = []
    for part in (p for p in parts if p.head.stage == "share"):
        entry = add(part, part.contributor_id, r2(left * part.percent / 100))
        if part.head.is_payee_line and part.contributor_id:
            payee_shares.append(entry)
    for part in (p for p in parts if p.head.stage == "from_share"):
        for target in payee_shares:
            if not part.contributor_id or target["contributor_id"] == part.contributor_id:
                add(part, target["contributor_id"], r2(target["amount"] * part.percent / 100))
    return result


def check_rule(lines) -> list[str]:
    """Problems a finance person should see before the split is used."""
    parts = _as_parts(lines)
    problems = []
    shares = sum(p.percent for p in parts if p.head.stage == "share")
    for part in parts:
        if part.head.stage == "off_the_top" and part.percent >= 100:
            problems.append(f"“{part.head.title}” takes {part.percent:g}% off the top, which leaves nothing to share.")
    if shares > 100:
        problems.append(f"The shares add up to {shares:g}%, more than everything that is left.")
    elif parts and shares < 100:
        problems.append(f"The shares add up to {shares:g}%. The other {100 - shares:g}% is not given to anyone.")
    for part in parts:
        if part.head.is_payee_line and not part.contributor_id:
            problems.append(f"“{part.head.title}” pays a person, but no person is chosen.")
    if not any(p.head.is_payee_line for p in parts):
        problems.append("No line pays a guru or artist.")
    return problems


def split_today(db: Session, item_id: int) -> tuple[SplitRule | None, list[Part]] | None:
    """How a sale of the item made today would be split."""
    return resolve(db, item_id, None, today())


# ---------- class exceptions (and the old site's rules, kept as history) ----------

def rule_used(db: Session, rule_id: int) -> bool:
    return db.execute(select(RevenueEntry.id).where(RevenueEntry.rule_id == rule_id).limit(1)).first() is not None


def _editable(db: Session, rule: SplitRule) -> None:
    if rule.kind != "exception":
        raise ValidationError("This is one of the old site's rules. It is kept as the history of past sales and "
                              "can't be changed.")
    if rule_used(db, rule.id):
        raise ValidationError("Sales have used this exception, so it can't change now. To change it for later sales, "
                              "use Change from a date.")


def create_rule(db: Session, actor: Account, item_id: int | None, price_id: int | None, valid_from: date | None,
                valid_to: date | None, kind: str = "exception") -> SplitRule:
    """A class exception (the admin makes only these). kind 'full' is for loads and tests."""
    item = db.get(Item, item_id) if item_id else None
    if item is None:
        raise ValidationError("Choose the class this exception is for.")
    if valid_from is None:
        raise ValidationError("Enter the date it starts.")
    if kind == "exception" and valid_from < today():
        raise ValidationError("An exception starts today or later. Sales before then keep what they were worked out with.")
    if valid_to and valid_to < valid_from:
        raise ValidationError("The end date must be on or after the start date.")
    rule = SplitRule(item_id=item.id, price_id=price_id, kind=kind, valid_from=valid_from, valid_to=valid_to,
                     is_active=True, created_by=actor.id, created_at=datetime.utcnow())
    db.add(rule)
    db.flush()
    audit(db, actor, "split_rule.create", "split_rule", rule.id,
          after={"item": item.title, "kind": kind, "from": valid_from, "to": valid_to})
    db.commit()
    return rule


def group_choices(db: Session, guru_id: int | None = None, launched_from: date | None = None,
                  launched_before: date | None = None) -> list[tuple[Item, Contributor | None]]:
    """Classes for a group exception, with their main teacher: live and draft classes (not removed or
    deleted), narrowed by main teacher and launch date (the class's Published date). A class with no
    launch date yet is left out when a date is given."""
    teacher = (select(ItemContributor.item_id, func.min(ItemContributor.contributor_id).label("cid"))
               .join(DimRole, DimRole.id == ItemContributor.role_id).where(DimRole.code == "primary")
               .group_by(ItemContributor.item_id).subquery())
    stmt = (select(Item, Contributor).join(Collection, Collection.item_id == Item.id)
            .outerjoin(teacher, teacher.c.item_id == Item.id)
            .outerjoin(Contributor, Contributor.id == teacher.c.cid)
            .where(Collection.kind == "programme", Item.deleted_at.is_(None), Item.status != "archived"))
    if guru_id:
        stmt = stmt.where(teacher.c.cid == guru_id)
    if launched_from:
        stmt = stmt.where(Item.published_from >= datetime.combine(launched_from, datetime.min.time()))
    if launched_before:
        stmt = stmt.where(Item.published_from < datetime.combine(launched_before, datetime.min.time()))
    return [tuple(r) for r in db.execute(stmt.order_by(Item.published_from.is_(None), Item.published_from,
                                                       Item.title)).all()]


def main_teachers(db: Session) -> list[Contributor]:
    """Everyone who is the main teacher of a class, A to Z."""
    return list(db.execute(select(Contributor).where(Contributor.id.in_(
        select(ItemContributor.contributor_id).join(DimRole, DimRole.id == ItemContributor.role_id)
        .join(Collection, Collection.item_id == ItemContributor.item_id)
        .where(DimRole.code == "primary", Collection.kind == "programme")))
        .order_by(Contributor.display_name)).scalars())


def _class_ids(db: Session, item_ids: list[int]) -> list[int]:
    ids = sorted(set(item_ids))
    found = set(db.execute(select(Collection.item_id).where(Collection.item_id.in_(ids or [0]),
                                                            Collection.kind == "programme")).scalars())
    if not ids:
        raise ValidationError("Tick the classes this exception is for.")
    if found != set(ids):
        raise ValidationError("Some of the ticked classes were not found. Reload the page and try again.")
    return ids


def create_group_rule(db: Session, actor: Account, name: str, item_ids: list[int], valid_from: date | None,
                      valid_to: date | None) -> SplitRule:
    """One exception for several classes (review, 2026-12-13), for example a guru's classes launched before
    a date. Changing it changes it for all of them."""
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the exception a name, for example “Guru's classes before April 2024”.")
    ids = _class_ids(db, item_ids)
    if valid_from is None:
        raise ValidationError("Enter the date it starts.")
    if valid_from < today():
        raise ValidationError("An exception starts today or later. Sales before then keep what they were worked out with.")
    if valid_to and valid_to < valid_from:
        raise ValidationError("The end date must be on or after the start date.")
    rule = SplitRule(item_id=None, name=name[:160], kind="exception", valid_from=valid_from, valid_to=valid_to,
                     is_active=True, created_by=actor.id, created_at=datetime.utcnow())
    db.add(rule)
    db.flush()
    for item_id in ids:
        db.add(SplitRuleItem(rule_id=rule.id, item_id=item_id))
    audit(db, actor, "split_rule.create", "split_rule", rule.id,
          after={"name": rule.name, "classes": ids, "kind": "exception", "from": valid_from, "to": valid_to})
    db.commit()
    return rule


def set_group_items(db: Session, actor: Account, rule: SplitRule, item_ids: list[int], name: str | None = None) -> None:
    """Which classes a group exception covers, and its name. A class taken out is split by the rates (or its
    own exception) from its next sale; sales already worked out keep what they used."""
    if rule.kind != "exception" or rule.item_id is not None:
        raise ValidationError("Only a group exception has a list of classes.")
    ids = _class_ids(db, item_ids)
    before = [i.id for i in rule_items(db, rule)]
    for link in db.execute(select(SplitRuleItem).where(SplitRuleItem.rule_id == rule.id)).scalars().all():
        if link.item_id not in ids:
            db.delete(link)
    for item_id in ids:
        if item_id not in before:
            db.add(SplitRuleItem(rule_id=rule.id, item_id=item_id))
    if (name or "").strip():
        rule.name = name.strip()[:160]
    audit(db, actor, "split_rule.classes", "split_rule", rule.id, before={"classes": before},
          after={"classes": ids, "name": rule.name})
    db.commit()


def copy_rule(db: Session, actor: Account, rule: SplitRule, valid_from: date | None) -> SplitRule:
    """Close this exception the day before valid_from and start a copy of it on valid_from."""
    if rule.kind != "exception":
        raise ValidationError("This is one of the old site's rules, kept as history. Make a class exception instead.")
    if valid_from is None or valid_from <= rule.valid_from:
        raise ValidationError("The new version must start after this one starts.")
    if valid_from < today():
        raise ValidationError("A change starts today or later. Sales before then keep what they were worked out with.")
    new = SplitRule(item_id=rule.item_id, name=rule.name, price_id=rule.price_id, kind="exception",
                    valid_from=valid_from, valid_to=rule.valid_to, is_active=True, created_by=actor.id,
                    created_at=datetime.utcnow())
    rule.valid_to = valid_from - timedelta(days=1)
    db.add(new)
    db.flush()
    for link in db.execute(select(SplitRuleItem).where(SplitRuleItem.rule_id == rule.id)).scalars().all():
        db.add(SplitRuleItem(rule_id=new.id, item_id=link.item_id))
    for line, _, _ in rule_lines(db, rule.id):
        db.add(SplitRuleLine(rule_id=new.id, head_id=line.head_id, contributor_id=line.contributor_id,
                             percent=line.percent, is_active=True))
    audit(db, actor, "split_rule.copy", "split_rule", new.id, after={"copied_from": rule.id, "from": valid_from})
    db.commit()
    return new


def add_rule_line(db: Session, actor: Account, rule: SplitRule, head_id: int | None, contributor_id: int | None,
                  percent: Decimal | None) -> None:
    _editable(db, rule)
    head = db.get(DeductionHead, head_id) if head_id else None
    if head is None or head not in exception_heads(db):
        raise ValidationError("Choose what the line is for: something taken off the top, or a person's share.")
    if percent is None or percent < 0 or percent > 100:
        raise ValidationError("Enter a percentage between 0 and 100.")
    if head.is_payee_line and not contributor_id:
        raise ValidationError(f"“{head.title}” pays a person. Choose who.")
    if not head.is_payee_line:
        contributor_id = None  # taken off the top: nobody's
    lines = rule_lines(db, rule.id)
    if any(l.head_id == head.id and l.contributor_id == contributor_id for l, _, _ in lines):
        raise ValidationError("The exception already has that line. Remove it first to change it.")
    if head.is_payee_line and sum(Decimal(l.percent) for l, h, _ in lines if h.is_payee_line) + percent > 100:
        raise ValidationError("The shares would add up to more than 100%.")
    db.add(SplitRuleLine(rule_id=rule.id, head_id=head.id, contributor_id=contributor_id or None, percent=percent,
                         is_active=True))
    audit(db, actor, "split_rule.add_line", "split_rule", rule.id,
          after={"head": head.title, "percent": percent, "contributor_id": contributor_id})
    db.commit()


def remove_rule_line(db: Session, actor: Account, rule: SplitRule, line_id: int) -> None:
    _editable(db, rule)
    line = db.get(SplitRuleLine, line_id)
    if line is None or line.rule_id != rule.id:
        raise ValidationError("That line is not on this exception.")
    db.delete(line)
    audit(db, actor, "split_rule.remove_line", "split_rule", rule.id, before={"line": line_id})
    db.commit()


def set_rule_dates(db: Session, actor: Account, rule: SplitRule, valid_to: date | None, is_active: bool) -> None:
    if rule.kind != "exception":
        raise ValidationError("This is one of the old site's rules, kept as history. It can't be changed.")
    if valid_to and valid_to < max(rule.valid_from, today()):
        raise ValidationError("The end date must be today or later, and on or after the start date.")
    if not is_active and rule.is_active and rule_used(db, rule.id):
        raise ValidationError("Sales have used this exception, so it stays in use for them. Set an end date instead.")
    audit(db, actor, "split_rule.update", "split_rule", rule.id, before={"to": rule.valid_to, "active": rule.is_active},
          after={"to": valid_to, "active": is_active})
    rule.valid_to, rule.is_active = valid_to, is_active
    db.commit()


def exception_parts(db: Session, rule: SplitRule) -> list[Part] | None:
    """How a sale would be split under this exception, on the later of its start and today."""
    covered = rule_items(db, rule)
    if not covered:
        return None
    # a group's example uses its first class (the shares listed are the same for all of them)
    return layered_parts(db, covered[0].id, max(rule.valid_from, today()), rule)


def check_exception(db: Session, rule: SplitRule) -> list[str]:
    lines = rule_lines(db, rule.id)
    problems = []
    if not any(h.is_payee_line for _, h, _ in lines):
        without = [i.title for i in rule_items(db, rule) if main_teacher_id(db, i.id) is None]
        if without and rule.item_id is not None:
            problems.append("The class has no main teacher, so nobody is paid. Add who is paid what share, or set "
                            "the main teacher on the class.")
        elif without:
            problems.append(f"{len(without)} of its classes have no main teacher, so nobody is paid for them: "
                            f"{', '.join(without[:5])}{' and more' if len(without) > 5 else ''}. Add who is paid "
                            "what share, or set the main teacher on those classes.")
    if rule.item_id is None and not rule_items(db, rule):
        problems.append("It covers no classes yet. Choose its classes.")
    if not site_rates(db, max(rule.valid_from, today())):
        problems.append("There are no site rates yet. Set them under Money > Rates.")
    return problems


# ---------- revenue entries ----------

def gross_for(line: OrderItem, order: Order) -> Decimal:
    value = line.line_total_usd if order.currency == "USD" else line.line_total_inr
    return Decimal(value or 0)


def calculate_entry(db: Session, line: OrderItem, order: Order) -> RevenueEntry | None:
    if db.execute(select(RevenueEntry.id).where(RevenueEntry.order_item_id == line.id)).first():
        return None
    if not Decimal(order.total_inr or 0) and not Decimal(order.total_usd or 0):
        return None   # a free sign-up: nothing to split, and not a sale for anyone's figures
    from app import bundles
    if bundles.is_bundle_kind(db, line.item_id):
        return _bundle_entry(db, line, order)
    found = resolve(db, line.item_id, line.price_id, order.created_at.date())
    if found is None:
        return None
    rule, parts = found
    entry = RevenueEntry(order_item_id=line.id, rule_id=rule.id if rule else None, gross_amount=gross_for(line, order),
                         currency=order.currency, status="calculated", created_at=datetime.utcnow())
    db.add(entry)
    db.flush()
    write_lines(db, entry, parts)
    return entry


def _bundle_entry(db: Session, line: OrderItem, order: Order) -> RevenueEntry | None:
    """A bundle sale: one entry, with each class's part split by that class's own share. Nothing is
    written unless every class can be split, and the parts add up to 100."""
    from app import bundles
    if bundles.problems(db, line.item_id):
        return None
    gross, on = gross_for(line, order), order.created_at.date()
    worked = []
    for item, percent, amount in bundles.portions(db, line.item_id, gross):
        found = resolve(db, item.id, None, on)
        if found is None:
            return None
        worked.append((item, percent, amount, found[1]))
    entry = RevenueEntry(order_item_id=line.id, rule_id=None, gross_amount=gross, currency=order.currency,
                         status="calculated", created_at=datetime.utcnow())
    db.add(entry)
    db.flush()
    for item, percent, amount, parts in worked:
        write_lines(db, entry, parts, amount, item.id, percent)
    return entry


def write_lines(db: Session, entry: RevenueEntry, parts, gross: Decimal | None = None, item_id: int | None = None,
                item_percent: Decimal | None = None) -> None:
    """The entry's lines, each with the percentage it used and where it came from, so it never moves.
    For a class in a bundle: its amount of the sale, the class, and its part of the bundle."""
    for part in split(entry.gross_amount if gross is None else gross, parts):
        db.add(RevenueLine(entry_id=entry.id, item_id=item_id, item_percent=item_percent, head_id=part["head"].id,
                           contributor_id=part["contributor_id"], amount=part["amount"], percent=part["percent"],
                           rule_line_id=part["line"].id if part["line"] is not None else None,
                           rate_id=part["rate_id"]))
    db.flush()


def sales_without_revenue(db: Session, limit: int = 200) -> list[tuple[OrderItem, Order, Item]]:
    """Paid sales not split yet. A free sign-up (an order that came to nothing) has nothing to split."""
    from app.sales import came_to_nothing
    has_entry = select(RevenueEntry.order_item_id)
    return [tuple(r) for r in db.execute(
        select(OrderItem, Order, Item).join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id)
        .where(Order.status == "paid", OrderItem.id.not_in(has_entry), ~came_to_nothing())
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
            .order_by(RevenueLine.item_id, DeductionHead.sort_order, RevenueLine.id)).all():
        lines[row[0].entry_id].append(tuple(row))
    return [(entry, lines[entry.id]) for entry in entries]


def class_titles(db: Session, entries: list[tuple[RevenueEntry, list]]) -> dict[int, str]:
    """The classes named on bundle sales' lines, by id."""
    ids = {rl.item_id for _, lines in entries for rl, _, _ in lines if rl.item_id}
    return dict(db.execute(select(Item.id, Item.title).where(Item.id.in_(ids or {0}))).all())


def entries_query(contributor_id: int | None = None, item_id: int | None = None, date_from: date | None = None,
                  date_to: date | None = None):
    stmt = (select(RevenueEntry, OrderItem, Order, Item).join(OrderItem, OrderItem.id == RevenueEntry.order_item_id)
            .join(Order, Order.id == OrderItem.order_id).join(Item, Item.id == OrderItem.item_id))
    if contributor_id:
        stmt = stmt.where(RevenueEntry.id.in_(select(RevenueLine.entry_id)
                                              .where(RevenueLine.contributor_id == contributor_id)))
    if item_id:  # sold on its own, or as a class in a bundle
        stmt = stmt.where(or_(OrderItem.item_id == item_id,
                              RevenueEntry.id.in_(select(RevenueLine.entry_id).where(RevenueLine.item_id == item_id))))
    if date_from:
        stmt = stmt.where(Order.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        from datetime import timedelta
        stmt = stmt.where(Order.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    return stmt.order_by(Order.created_at.desc(), RevenueEntry.id.desc())


# ---------- one person's sales as a whole (review, 2026-12-13) ----------

# fixed colours by what a slice is, never by its size (dataviz palette, categorical order)
WHEEL_COLOURS = {"own": "#257de0", "tds": "#f47230", "others": "#00b894", "platform": "#f2a600"}
WHEEL_TOP_COLOURS = ("#ee7fac", "#008a17", "#6a4ce2", "#ec4647")


def person_slices(db: Session, contributor_id: int, date_from: date | None, date_to: date | None) -> list[list]:
    """The lines of each sale of a person's classes in the dates, per class in it (a bundle sale has lines
    for each of its classes), kept only where the person has a share. Each line is (line, currency, head,
    sold item id, price kind); line has entry_id, item_id, contributor_id and amount. Only those columns
    are read, and each head once, so a long stretch of dates stays quick. Pass them to person_wheel and
    person_classes to show both without reading them twice."""
    entries = entries_query(contributor_id, None, date_from, date_to).where(RevenueEntry.status == "calculated")
    entry_ids = select(entries.with_only_columns(RevenueEntry.id).order_by(None).subquery().c.id)
    by_id = {head.id: head for head in heads(db)}
    rows = db.execute(select(RevenueLine.entry_id, RevenueLine.item_id, RevenueLine.contributor_id,
                             RevenueLine.amount, RevenueLine.head_id, RevenueEntry.currency,
                             OrderItem.item_id.label("sold_id"), OrderItem.price_kind)
                      .join(RevenueEntry, RevenueEntry.id == RevenueLine.entry_id)
                      .join(OrderItem, OrderItem.id == RevenueEntry.order_item_id)
                      .where(RevenueLine.entry_id.in_(entry_ids))).all()
    slices: dict[tuple[int, int | None], list] = defaultdict(list)
    for row in rows:
        slices[(row[0], row[1])].append((row, row[5], by_id[row[4]], row[6], row[7]))
    return [lines for lines in slices.values()
            if any(line.contributor_id == contributor_id and head.is_payee_line for line, _, head, _, _ in lines)]


def person_wheel(db: Session, contributor_id: int, date_from: date | None = None,
                 date_to: date | None = None, slices: list | None = None) -> list[dict]:
    """How the sales of a person's classes were split, all added up, one wheel per currency: what came off
    the top (gateway, GST, marketing), their share after TDS, the TDS kept, other gurus' and artists'
    shares, and the platform's share. For a bundle, only the part of the sale for their class counts.
    Reversed (refunded) sales are left out. The slices add up to the total."""
    wheels: dict[str, dict] = {}
    for lines in slices if slices is not None else person_slices(db, contributor_id, date_from, date_to):
        currency = lines[0][1]
        wheel = wheels.setdefault(currency, {"currency": currency, "sales": set(), "total": Decimal(0),
                                             "top": {}, "own": Decimal(0), "tds": Decimal(0),
                                             "others": Decimal(0), "platform": Decimal(0)})
        wheel["sales"].add(lines[0][0].entry_id)
        for line, _, head, _, _ in lines:
            amount = Decimal(line.amount or 0)
            if head.stage == "from_share":
                if line.contributor_id in (None, contributor_id):
                    # kept back from their share: it is still part of the share's slice, shown apart
                    wheel["tds"] += amount
                    wheel["own"] -= amount
                continue
            wheel["total"] += amount
            if head.stage == "off_the_top":
                wheel["top"][head] = wheel["top"].get(head, Decimal(0)) + amount
            elif head.is_payee_line and line.contributor_id == contributor_id:
                wheel["own"] += amount
            elif head.is_payee_line:
                wheel["others"] += amount
            else:
                wheel["platform"] += amount
    result = []
    for currency in sorted(wheels):
        wheel = wheels[currency]
        tops = sorted(wheel["top"].items(), key=lambda pair: (pair[0].sort_order or 0, pair[0].id))
        parts = [("Their share, after TDS", wheel["own"], WHEEL_COLOURS["own"]),
                 ("TDS kept from their share", wheel["tds"], WHEEL_COLOURS["tds"]),
                 ("Other gurus' and artists' shares", wheel["others"], WHEEL_COLOURS["others"]),
                 ("The platform's share", wheel["platform"], WHEEL_COLOURS["platform"])]
        parts += [(head.title, amount, WHEEL_TOP_COLOURS[n % len(WHEEL_TOP_COLOURS)])
                  for n, (head, amount) in enumerate(tops)]
        total = wheel["total"]
        result.append({"currency": currency, "total": total, "sales": len(wheel["sales"]),
                       "slices": [{"label": label, "amount": amount, "colour": colour,
                                   "percent": (amount * 100 / total) if total else Decimal(0)}
                                  for label, amount, colour in parts if amount > 0]})
    return result


def person_classes(db: Session, contributor_id: int, date_from: date | None = None,
                   date_to: date | None = None, slices: list | None = None) -> list[dict]:
    """Each of a person's classes sold in the dates (thirteenth review, 2026-12-13): how many sales (new and
    renewals, and how many of them in a bundle), what those sales came to, and their share after TDS, in
    rupees and dollars. Counted as person_wheel counts, so the columns add up to the wheel's total and
    their share. For a bundle, only the part of the sale for the class counts."""
    classes: dict[int, dict] = {}
    for lines in slices if slices is not None else person_slices(db, contributor_id, date_from, date_to):
        first, currency, _, sold_id, kind = lines[0]
        part_id = first[1]
        cur = "usd" if currency == "USD" else "inr"
        row = classes.setdefault(part_id or sold_id, {
            "sales": 0, "new": 0, "renewal": 0, "in_bundle": 0, "takings_inr": Decimal(0),
            "takings_usd": Decimal(0), "own_inr": Decimal(0), "own_usd": Decimal(0)})
        row["sales"] += 1
        row["new" if kind == "fresh" else "renewal"] += 1
        if part_id and part_id != sold_id:
            row["in_bundle"] += 1
        for line, _, head, _, _ in lines:
            amount = Decimal(line.amount or 0)
            if head.stage == "from_share":
                if line.contributor_id in (None, contributor_id):
                    row["own_" + cur] -= amount
                continue
            row["takings_" + cur] += amount
            if head.is_payee_line and line.contributor_id == contributor_id:
                row["own_" + cur] += amount
    items = {i.id: i for i in db.execute(select(Item).where(Item.id.in_(list(classes) or [0]))).scalars()}
    result = [{"item": items[item_id], **row} for item_id, row in classes.items() if item_id in items]
    return sorted(result, key=lambda r: (-r["own_inr"], -r["own_usd"], -r["sales"], r["item"].title))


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
    return years_of(unpaid_shares(db, contributor_id, currency))


def years_of(shares: list[dict]) -> list[tuple[int, Decimal]]:
    """The financial years of some shares, newest first, with what they add up to."""
    years: dict[int, Decimal] = defaultdict(Decimal)
    for share in shares:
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


def _paid_day(paid_on: date | None) -> date:
    if paid_on is None:
        raise ValidationError("Enter the day it was paid.")
    if paid_on > today():
        raise ValidationError("The day it was paid can't be in the future. Record a payment once it is made.")
    return paid_on


def record_payment(db: Session, actor: Account, contributor_id: int, currency: str, line_ids: list[int],
                   remarks: str | None, year: int | None = None, paid_on: date | None = None,
                   reference: str | None = None) -> Payout:
    """A payment made to a guru or artist for the ticked sales, recorded as paid on the day given."""
    paid_on = _paid_day(paid_on)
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
                    period_from=period[0], period_to=period[1], amount=amount, currency=currency, status="paid",
                    requested_by=actor.id, paid_on=paid_on, payment_reference=(reference or "").strip()[:100] or None,
                    remarks=(remarks or "").strip()[:500] or None, created_at=datetime.utcnow())
    db.add(payout)
    db.flush()
    for share in chosen:
        # a cancelled payout's lines are deleted on cancel, so the unique key is free again
        db.add(PayoutLine(payout_id=payout.id, revenue_line_id=share["line"].id, amount=share["net"]))
    audit(db, actor, "payout.record", "payout", payout.id,
          after={"contributor_id": contributor_id, "amount": amount, "currency": currency, "sales": len(chosen),
                 "year": fy_label(year) if year is not None else None, "paid_on": paid_on})
    db.commit()
    return payout


def record_project_fee(db: Session, actor: Account, contributor_id: int | None, project_id: int | None,
                       amount: Decimal | None, currency: str, remarks: str | None, paid_on: date | None = None,
                       reference: str | None = None) -> Payout:
    if not contributor_id or db.get(Contributor, contributor_id) is None:
        raise ValidationError("Choose who is being paid.")
    # the project is optional (review, 2026-12-13): "What it is for" says what the fee was for
    project = db.get(Collection, project_id) if project_id else None
    if project_id and (project is None or project.kind != "project"):
        raise ValidationError("That project was not found. Choose another, or none.")
    if amount is None or amount <= 0:
        raise ValidationError("Enter the fee, more than zero.")
    if not (remarks or "").strip():
        raise ValidationError("Say what the fee is for, for the record.")
    paid_on = _paid_day(paid_on)
    bank = default_bank(db, contributor_id)
    payout = Payout(contributor_id=contributor_id, bank_account_id=bank.id if bank else None, kind="project_fee",
                    project_item_id=project.item_id if project else None, amount=amount, currency=currency, status="paid",
                    requested_by=actor.id, paid_on=paid_on, payment_reference=(reference or "").strip()[:100] or None,
                    remarks=remarks.strip()[:500], created_at=datetime.utcnow())
    db.add(payout)
    db.flush()
    db.add(PayoutLine(payout_id=payout.id, revenue_line_id=None, amount=amount))
    audit(db, actor, "payout.record_project_fee", "payout", payout.id,
          after={"contributor_id": contributor_id, "project": project_id, "amount": amount, "currency": currency,
                 "paid_on": paid_on})
    db.commit()
    return payout


def mark_paid(db: Session, actor: Account, payout: Payout, paid_on: date | None, reference: str | None) -> None:
    """A payout requested before payments were simply recorded (055): record that it was paid."""
    if payout.status not in ("requested", "approved"):
        raise ValidationError("This payment is recorded already.")
    payout.status, payout.paid_on = "paid", _paid_day(paid_on)
    payout.payment_reference = (reference or "").strip()[:100] or None
    audit(db, actor, "payout.paid", "payout", payout.id, after={"paid_on": payout.paid_on, "reference": reference})
    db.commit()


def cancel(db: Session, actor: Account, payout: Payout, reason: str | None) -> None:
    """Take back a payment recorded by mistake. Its sales can then be paid again."""
    if payout.status == "cancelled":
        raise ValidationError("This payment is cancelled already.")
    if payout.legacy_id is not None:
        raise ValidationError("This payment was made through the old site. It is kept as it was.")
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


def rules_query(item_id: int | None = None, active: str = "1", kind: str = "exception"):
    """(rule, its class) rows; a group exception has no class of its own (None), and shows its name."""
    stmt = select(SplitRule, Item).outerjoin(Item, Item.id == SplitRule.item_id)
    if kind in ("exception", "full"):
        stmt = stmt.where(SplitRule.kind == kind)
    if item_id:
        stmt = stmt.where(or_(SplitRule.item_id == item_id, SplitRule.id.in_(
            select(SplitRuleItem.rule_id).where(SplitRuleItem.item_id == item_id))))
    if active == "1":
        today_ = today()
        stmt = stmt.where(SplitRule.is_active.is_(True), or_(SplitRule.valid_to.is_(None), SplitRule.valid_to >= today_))
    return stmt.order_by(func.coalesce(Item.title, SplitRule.name), SplitRule.valid_from.desc())


def no_rule_items(db: Session) -> list[Item]:
    """Live classes whose sales made today couldn't be split: no site rates, or nobody to pay.
    The same split_today check, with what every class shares (rates, heads, rules in force, main
    teachers) read once for all of them rather than once a class."""
    live = list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        and_(Collection.kind == "programme", Item.status == "published", Item.deleted_at.is_(None)))
        .order_by(Item.title)).scalars())
    ids = [item.id for item in live]
    on = today()
    memo = db.info["revenue_memo"] = {}
    try:
        teachers: dict[int, int] = {}
        for item_id, cid in db.execute(_main_teachers(ids)).all():
            teachers.setdefault(item_id, cid)
        # find_rule for a sale at no particular price: rules in force for any price, newest first.
        rules = list(db.execute(select(SplitRule).where(
            SplitRule.is_active.is_(True), SplitRule.valid_from <= on,
            or_(SplitRule.valid_to.is_(None), SplitRule.valid_to >= on), SplitRule.price_id.is_(None))
            .order_by(SplitRule.valid_from.desc(), SplitRule.id.desc())).scalars())
        groups: dict[int, set[int]] = {}
        for rule_id, item_id in db.execute(select(SplitRuleItem.rule_id, SplitRuleItem.item_id).where(
                SplitRuleItem.rule_id.in_([r.id for r in rules]))).all():
            groups.setdefault(item_id, set()).add(rule_id)
        for item_id in ids:
            memo[("main_teacher", item_id)] = teachers.get(item_id)
            in_group = groups.get(item_id, set())
            memo[("find_rule", item_id, None, on)] = next(
                (r for test in (lambda r: r.kind == "exception" and r.item_id == item_id,
                                lambda r: r.kind == "exception" and r.id in in_group,
                                lambda r: r.kind == "full" and r.item_id == item_id)
                 for r in rules if test(r)), None)
        return [item for item in live if resolve(db, item.id, None, on) is None]
    finally:
        db.info.pop("revenue_memo", None)
