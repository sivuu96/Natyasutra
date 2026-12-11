"""Move revenue sharing onto layers (business decision, 2026-12-11), once, on the day the business switches.

The old site gave every class a full rule for each price and date: gateway, GST, marketing, TDS and both
shares. 778 rules for 163 classes held about six patterns, and one change in the gateway charge meant
re-entering 109 of them. From the switch day (--cutover, default today):

1. Site rates start (SITE_RATES): gateway 5.5%, GST 18%, marketing 20%, TDS 10%, and the standard guru
   share 40%. These are what the recent sales used (274 of them since the gateway went to 5.5% on
   2 June 2026). Rules still carrying the old 4% gateway or 7.5% TDS were on classes that had not sold
   since; the business chose to move them to the site rates.
2. A guru whose share is not the standard on every old rule of the classes they mainly teach gets
   that as their own share: 0% (not paid by sales), or any share agreed on two classes or more. When
   their classes disagree, or a special share is on one class only, they get the standard share and
   the odd classes get exceptions: for example 0% for an artist who is not paid by sales, and Invis (in-house).
3. A class whose old rule differs from what the layers give, in marketing or in who is paid what,
   gets a class exception with exactly the old numbers, so nobody's earnings change without a decision
   (business answer: keep them as they are). Gateway, GST and TDS always come from the site rates.
   Only live classes: one that isn't live can't be sold, and if it comes back it uses the rates.
4. The old rules in use on the switch day end the day before it. They stay as history: past sales
   point at them.
5. Checked: for every live class with an old rule in use, the new split's marketing and shares are the old
   rule's. The report lists what moved to the site rates (old 4% gateway, 7.5% TDS) and any class
   whose old rules differed between its prices. The split is the class's, the same for a first-time
   buyer and a renewal (business answer, 2026-12-11), so the class follows its main price: the one on
   sale that sold most, a first-time price before a renewal.

Past sales are not touched: they keep the lines they were worked out with.
Runs once: if any rate exists already, it stops. Without --apply it is a dry run (nothing is saved).

    DATABASE_URL=... python db/revenue_layers.py [--cutover YYYY-MM-DD] [--report out.json]
    DATABASE_URL=... python db/revenue_layers.py --apply --by admin@example.org [--cutover YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "admin"))

SITE_RATES = {  # head code: percent (business answer, 2026-12-11)
    "payment_gateway_charge": Decimal("5.5"),
    "gst": Decimal("18"),
    "marketing_expense": Decimal("20"),
    "tds": Decimal("10"),
    "guru_s_revenue": Decimal("40"),
}
NOTE = "From the old site's rules (switch to rates)"


def _pcts(lines) -> dict:
    """An old rule's lines as: off-the-top head id -> percent, payee contributor -> percent, and the
    platform's share."""
    top, payees, platform = {}, defaultdict(Decimal), Decimal(0)
    for line, head, _ in lines:
        if head.stage == "off_the_top":
            top[head.id] = Decimal(line.percent)
        elif head.is_payee_line and line.contributor_id:
            payees[line.contributor_id] += Decimal(line.percent)
        elif head.stage == "share" and not head.is_payee_line:
            platform += Decimal(line.percent)
    return {"top": top, "payees": dict(payees), "platform": platform}


def _paid(payees: dict) -> dict:
    """Who is actually paid something: a 0% line pays nothing either way."""
    return {who: pct for who, pct in payees.items() if pct}


def run(db: Session, cutover: date, actor, apply: bool) -> dict:
    from app import revenue
    from app.models import Contributor, DeductionHead, Item, Order, OrderItem, Price, Rate, SplitRule, SplitRuleLine

    report: dict = {"cutover": cutover.isoformat(), "site_rates": {}, "own_shares": [], "exceptions": [],
                    "moved_to_site_rates": Counter(), "prices_differ": [], "ended_rules": 0, "switched_off_rules": 0,
                    "check_failed": [], "classes_checked": 0, "platform_share_differs": []}
    if db.execute(select(func.count()).select_from(Rate)).scalar():
        report["stopped"] = "Rates exist already: this has been done."
        return report
    heads = {h.code: h for h in db.execute(select(DeductionHead)).scalars()}
    missing = [code for code in SITE_RATES if code not in heads]
    if missing:
        raise RuntimeError(f"These deduction heads are missing: {missing}")
    marketing, payee = heads["marketing_expense"], heads["guru_s_revenue"]

    # The old rules in use on the switch day, and the one to follow per class.
    in_use = list(db.execute(select(SplitRule).where(
        SplitRule.kind == "full", SplitRule.is_active.is_(True), SplitRule.valid_from <= cutover,
        (SplitRule.valid_to.is_(None)) | (SplitRule.valid_to >= cutover))).scalars())
    later = list(db.execute(select(SplitRule).where(SplitRule.kind == "full", SplitRule.is_active.is_(True),
                                                    SplitRule.valid_from > cutover)).scalars())
    sold = dict(db.execute(select(OrderItem.price_id, func.count()).join(Order, Order.id == OrderItem.order_id)
                           .where(Order.status == "paid").group_by(OrderItem.price_id)).all())
    by_item = defaultdict(list)
    for rule in in_use:
        by_item[rule.item_id].append(rule)
    current: dict[int, SplitRule] = {}
    old_pcts: dict[int, dict] = {}
    for item_id, rules in by_item.items():
        def weight(rule):  # the class's main price: on sale, sold most, a first-time price
            price = db.get(Price, rule.price_id) if rule.price_id else None
            return (bool(price is None or price.is_active), sold.get(rule.price_id, 0),
                    price is None or price.price_kind == "fresh", rule.valid_from, rule.id)
        rules.sort(key=weight, reverse=True)
        current[item_id] = rules[0]
        old_pcts[item_id] = _pcts(revenue.rule_lines(db, rules[0].id))
        shapes = {json.dumps({"m": str(_pcts(revenue.rule_lines(db, r.id))["top"].get(marketing.id)),
                              "p": {str(k): str(v) for k, v in sorted(_paid(_pcts(revenue.rule_lines(db, r.id))["payees"]).items())}})
                  for r in rules}
        if len(shapes) > 1:
            report["prices_differ"].append({"item": db.get(Item, item_id).title, "rules": [r.id for r in rules],
                                            "followed": rules[0].id})
        for line, head, _ in revenue.rule_lines(db, rules[0].id):
            want = SITE_RATES.get(head.code)
            if head.code in ("payment_gateway_charge", "gst", "tds") and want is not None and Decimal(line.percent) != want:
                if not (head.code == "tds" and not _paid(old_pcts[item_id]["payees"])):  # TDS on no share is nothing
                    report["moved_to_site_rates"][f"{head.code} {Decimal(line.percent):g}% -> {want:g}%"] += 1

    # 1. Site rates.
    for code, pct in SITE_RATES.items():
        report["site_rates"][code] = str(pct)
        if apply:
            revenue.set_rate(db, actor, heads[code].id, pct, cutover, note=NOTE, allow_past=True)

    # 2. Gurus' own shares: what their old rules gave them on the classes they mainly teach.
    seen = defaultdict(Counter)
    for item_id, pcts in old_pcts.items():
        teacher = revenue.main_teacher_id(db, item_id)
        if teacher is not None and teacher in pcts["payees"] and len(pcts["payees"]) == 1:
            seen[teacher][pcts["payees"][teacher]] += 1
    own: dict[int, Decimal] = {}
    for who, counts in seen.items():
        if len(counts) != 1:  # their classes disagree: the standard share, and the odd classes get exceptions
            continue
        pct = next(iter(counts))
        if pct and counts[pct] < 2:  # a special share on one class is that class's deal, not theirs
            continue
        if pct != SITE_RATES["guru_s_revenue"]:
            own[who] = pct
            person = db.get(Contributor, who)
            report["own_shares"].append({"person": person.display_name, "percent": f"{pct:g}",
                                         "classes": dict((f"{k:g}", v) for k, v in counts.items())})
            if apply:
                revenue.set_rate(db, actor, payee.id, pct, cutover, contributor_id=who, note=NOTE, allow_past=True)

    # 3. Class exceptions where the layers would differ from the old rule: live classes only. A class
    #    that isn't live can't be sold; if it comes back, it uses the rates (or gets an exception then).
    standard = SITE_RATES["guru_s_revenue"]
    live = {item_id for item_id in old_pcts
            if (lambda it: it.status == "published" and it.deleted_at is None)(db.get(Item, item_id))}
    report["not_live_classes_to_rates"] = len(old_pcts) - len(live)
    for item_id, pcts in sorted(old_pcts.items()):
        if item_id not in live:
            continue
        teacher = revenue.main_teacher_id(db, item_id)
        layered_payees = {teacher: own.get(teacher, standard)} if teacher is not None else {}
        lines = []
        old_marketing = pcts["top"].get(marketing.id, Decimal(0))
        if old_marketing != SITE_RATES["marketing_expense"]:
            lines.append((marketing.id, None, old_marketing))
        if _paid(pcts["payees"]) != _paid(layered_payees) or (teacher is None and pcts["payees"]):
            # The old rule's shares, exactly. A rule that paid nobody says so: the main teacher at 0%.
            olds = pcts["payees"] or ({teacher: Decimal(0)} if teacher is not None else {})
            lines += [(payee.id, who, pct) for who, pct in olds.items()]
        if pcts["platform"] != 100 - sum(pcts["payees"].values()) and old_marketing < 100:
            report["platform_share_differs"].append({  # the layers give the platform what is left
                "item": db.get(Item, item_id).title, "platform": f"{pcts['platform']:g}",
                "shares": f"{sum(pcts['payees'].values()):g}"})
        if not lines:
            continue
        item = db.get(Item, item_id)
        report["exceptions"].append({"item": item.title, "from_rule": current[item_id].id,
                                     "marketing": f"{old_marketing:g}" if lines[0][0] == marketing.id else None,
                                     "shares": {db.get(Contributor, who).display_name: f"{pct:g}"
                                                for h, who, pct in lines if h == payee.id}})
        if apply:
            rule = revenue.create_rule(db, actor, item_id, None, cutover, None, kind="exception")
            for head_id, who, pct in lines:
                db.add(SplitRuleLine(rule_id=rule.id, head_id=head_id, contributor_id=who, percent=pct, is_active=True))
            db.commit()

    # 4. The old rules end the day before.
    for rule in in_use + later:
        if rule.valid_from >= cutover:
            report["switched_off_rules"] += 1
            if apply:
                rule.is_active = False
        else:
            report["ended_rules"] += 1
            if apply:
                rule.valid_to = cutover - timedelta(days=1)
    if apply:
        db.commit()

    # 5. Check: the layers give each class its old marketing and shares.
    if apply:
        for item_id, pcts in old_pcts.items():
            if item_id not in live:
                continue
            report["classes_checked"] += 1
            found = revenue.resolve(db, item_id, current[item_id].price_id, cutover)
            if found is None:
                if _paid(pcts["payees"]):
                    report["check_failed"].append({"item": db.get(Item, item_id).title, "why": "can't be split"})
                continue
            _, parts = found
            new_marketing = next((p.percent for p in parts if p.head.id == marketing.id), Decimal(0))
            new_payees = defaultdict(Decimal)
            for p in parts:
                if p.head.is_payee_line and p.contributor_id:
                    new_payees[p.contributor_id] += p.percent
            if new_marketing != pcts["top"].get(marketing.id, Decimal(0)) or _paid(new_payees) != _paid(pcts["payees"]):
                report["check_failed"].append({"item": db.get(Item, item_id).title,
                                               "old": {"marketing": str(pcts["top"].get(marketing.id)),
                                                       "shares": {str(k): str(v) for k, v in pcts["payees"].items()}},
                                               "new": {"marketing": str(new_marketing),
                                                       "shares": {str(k): str(v) for k, v in new_payees.items()}}})
    report["moved_to_site_rates"] = dict(report["moved_to_site_rates"])
    report["classes_with_old_rules"] = len(old_pcts)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cutover", help="the switch day, YYYY-MM-DD (default today)")
    parser.add_argument("--apply", action="store_true", help="save (without it, a dry run)")
    parser.add_argument("--by", help="the admin's email, recorded as who made the change (needed with --apply)")
    parser.add_argument("--report", help="write the report here (JSON)")
    args = parser.parse_args()
    url = os.environ.get("MIGRATE_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        print("Set MIGRATE_DATABASE_URL (or DATABASE_URL).", file=sys.stderr)
        return 2
    if args.apply and not (args.by or "").strip():
        print("With --apply, give --by the email of an admin account.", file=sys.stderr)
        return 2
    cutover = date.fromisoformat(args.cutover) if args.cutover else datetime.utcnow().date()
    from app.models import Account
    db = Session(bind=create_engine(url))
    try:
        actor = None
        if args.apply:
            actor = db.execute(select(Account).where(Account.email == (args.by or "").strip().lower())).scalars().first()
            if actor is None:
                print("With --apply, give --by the email of an admin account.", file=sys.stderr)
                return 2
        report = run(db, cutover, actor, apply=args.apply)
        if not args.apply:
            db.rollback()
    finally:
        db.close()
    if "stopped" in report:
        print(report["stopped"])
        return 0
    summary = {"site rates": len(report["site_rates"]), "own shares": len(report["own_shares"]),
               "class exceptions": len(report["exceptions"]), "old rules ended": report["ended_rules"],
               "old rules switched off": report["switched_off_rules"],
               "moved to site rates": sum(report["moved_to_site_rates"].values()),
               "classes whose prices differed": len(report["prices_differ"]),
               "classes not live, left to the rates": report.get("not_live_classes_to_rates", 0),
               "check failed": len(report["check_failed"]) if args.apply else "not run in a dry run"}
    print(("Done" if args.apply else "Dry run, would do") + f" (switch day {report['cutover']}): {summary}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"Report: {args.report}")
    return 1 if report["check_failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
