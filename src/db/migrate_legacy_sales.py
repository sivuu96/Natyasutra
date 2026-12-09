"""The third legacy load: the old site's business history, from its full export (8 December 2026).

migrate_legacy.py and migrate_legacy_rest.py load the catalogue, the people and the customers. This
loads what the first export did not have:

- Bank details of gurus and other artists (tb_guru_bank), encrypted as the admin encrypts them.
- Delivery addresses (tb_delivery_address).
- Orders (tb_purchase_new) and their lines (tb_purchase_items), with the access each paid line gave
  (txn_entitlement), each payment (txn_payment, with the PayPal log's reference) and each order's
  status history (tb_transaction_log).
- Shipments of products (tb_shipping_details, tb_delivery_details).
- Revenue: each sale's split as the old site worked it out (tb_revenue_generate 's' and its lines),
  and the payments made to gurus (tb_revenue_generate 'i').
- Certificates downloaded (tb_certificate_download).
- The classes and albums the old site's cleanup removed but customers bought: restored into the
  export by db/legacy_restore_sold.py, loaded by the first two loads, and marked removed here.

Business answers (2026-12-08), see legacy_rules.py and studio/docs/open-questions.md:
- Staff test accounts (legacy_rules.INTERNAL_EMAIL_DOMAINS) are left out, with their orders.
- One email registered twice is one account, with the orders of both.
- A foreign customer (pp) paid in dollars, through PayPal or Razorpay; everyone else in rupees.
- A checkout never paid is an abandoned checkout (closed, kept, off the main Orders list); a failed
  payment is failed. The old status 5 loads as abandoned, its code kept: the business is checking it.
- Dance As An Education was a free workshop: its ~880 sign-ups are paid orders of nothing, gateway 'free'.
- Gurus are paid once a year, per financial year. The old site's payments (2020 to 2023) are kept, and
  each one marks that guru's oldest unpaid sales as paid, up to its amount: what is owed is always what
  was earned less what was paid. A payment marked Workshop is a workshop fee, apart from sales.
- A guru's share counts from the old site's revenue_from day, where it has one (Pali Chandra,
  1 April 2022): earlier shares are kept as history, not owed.

Usage (from the src/ folder, after migrate_legacy_rest.py, with the admin's settings loaded so bank
numbers are encrypted with the admin's BANK_DATA_KEY):
    LEGACY_DATABASE_URL=mysql+pymysql://user:pass@host/legacy_db \\
    DATABASE_URL=mysql+pymysql://user:pass@host/natyasutra \\
    python db/migrate_legacy_sales.py --report migration-report-sales.json

Safety, as in the other loads: refuses to run before them, and refuses to run twice; one transaction;
the report lists every row not loaded, and every row a person should look at.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "admin"))
import legacy_rules as r  # noqa: E402
from migrate_legacy import Report, insert, rows  # noqa: E402
from migrate_legacy_rest import (  # noqa: E402
    Context, _file_key, _int, _text, attach_students, load_context, old_site_account,
)

RESTORED = "zz_restored_for_orders"  # db/legacy_restore_sold.py
LOG_STATUS = {"1": "initiated", "2": "at_gateway", "3": "paid", "4": "failed", "5": "abandoned", "6": "refunded"}
PAYMENT_STATUS = {"paid": "completed", "refunded": "refunded", "failed": "failed"}
PRICE_TABLES = {"1": "tb_cost_package", "4": "tb_music_package", "5": "tb_product_cost"}


def _money(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _start(value) -> datetime | None:
    day = r.legacy_date(value)
    return datetime.combine(day, time.min) if day else None


class Sales:
    """What the load needs to look up, built once."""

    def __init__(self, legacy: Connection, target: Connection, ctx: Context):
        self.ctx = ctx
        self.merged = dict(target.execute(text(
            "SELECT id, merged_into_id FROM usr_contributors WHERE merged_into_id IS NOT NULL")).all())
        # legacy tb_coupon id -> (discount id, code id); migrate_legacy_rest.py loads coupons as discounts (031)
        self.coupons = {int(li): (d, c) for li, d, c in target.execute(text(
            "SELECT d.legacy_coupon_id, d.id, MIN(dc.id) FROM txn_discount d "
            "JOIN txn_discount_code dc ON dc.discount_id = d.id "
            "WHERE d.legacy_coupon_id IS NOT NULL GROUP BY d.legacy_coupon_id, d.id"))}
        self.price_kind = dict(target.execute(text("SELECT id, price_kind FROM cnt_price")).all())
        self.heads = {int(li): (hid, stage, bool(payee)) for li, hid, stage, payee in target.execute(text(
            "SELECT legacy_id, id, stage, is_payee_line FROM rev_deduction_head WHERE legacy_id IS NOT NULL"))}
        self.rule_lines = {int(li): (lid, rule) for li, lid, rule in target.execute(text(
            "SELECT legacy_id, id, rule_id FROM rev_split_rule_line WHERE legacy_id IS NOT NULL"))}
        self.banks: dict[int, int] = {}
        self.addresses: dict[int, int] = {}
        self.orders: dict[int, tuple[int, str, str]] = {}      # legacy id -> (order id, status, currency)
        self.order_items: dict[int, tuple[int, int]] = {}      # legacy id -> (order item id, legacy order id)

    def person(self, table: str, legacy_id) -> int | None:
        """A contributor, followed to the record it was merged into (catalogue_review step 13)."""
        found = self.ctx.person(table, legacy_id)
        seen = set()
        while found in self.merged and found not in seen:
            seen.add(found)
            found = self.merged[found]
        return found

    def guru(self, legacy_id) -> int | None:
        return self.person("tb_guru_basics", legacy_id) if _int(legacy_id) else None


def already_loaded(target: Connection) -> bool:
    return bool(target.execute(text("SELECT COUNT(*) FROM txn_order WHERE legacy_id IS NOT NULL")).scalar())


def check_schema(target: Connection) -> None:
    kind = target.execute(text("SELECT column_type FROM information_schema.columns WHERE table_schema = DATABASE() "
                               "AND table_name = 'txn_order' AND column_name = 'status'")).scalar() or ""
    if "abandoned" not in kind:
        raise RuntimeError("txn_order has no 'abandoned' status. Run db/migrate.py first (026).")
    if not target.execute(text("SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() "
                               "AND table_name = 'usr_contributors' AND column_name = 'is_in_house'")).first():
        raise RuntimeError("usr_contributors has no is_in_house. Run db/migrate.py first (027).")


# --------------------------------------------------------------------------
# Bank details and addresses
# --------------------------------------------------------------------------

def load_banks(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    banks = rows(legacy, "SELECT * FROM tb_guru_bank ORDER BY id")
    if not banks:
        return
    from app.security import bank_key_available, encrypt_account_number  # the admin's own encryption
    if not bank_key_available():
        raise RuntimeError("Bank details can't be encrypted: BANK_DATA_KEY is not set or not valid. Load the "
                           "admin's settings (/etc/natyasutra-admin.env) before this load.")
    for b in banks:
        table = "tb_other_artist" if b["is_other_artist"] == "y" else "tb_guru_basics"
        person = sales.person(table, b["guru_id"])
        number = "".join(str(b["account_number"] or "").split())
        if person is None or not number:
            rep.exclude("tb_guru_bank", b["id"], "person not loaded" if person is None else "no account number")
            continue
        deleted = r.legacy_datetime(b["deleted_on"]) is not None or str(b["status"]) != "1"
        sales.banks[int(b["id"])] = insert(
            target,
            "INSERT INTO usr_bank_accounts (contributor_id, holder_name, bank_name, branch_name, ifsc, "
            "account_number_enc, account_last4, is_other_artist, is_verified, is_active, legacy_id, created_at) "
            "VALUES (:c, :h, :b, :br, :i, :n, :l4, :o, 0, :a, :li, COALESCE(:ca, CURRENT_TIMESTAMP))",
            c=person, h=_text(b["guru_name"], 255) or "(not given)", b=_text(b["name"], 255),
            br=_text(b["branch_name"], 255), i=(_text(b["ifscode"], 20) or "").replace(" ", "") or None,
            n=encrypt_account_number(number), l4=number[-4:], o=1 if b["is_other_artist"] == "y" else 0,
            a=0 if deleted else 1, li=int(b["id"]), ca=r.legacy_datetime(b["added_on"]))
        rep.counts["bank_account"] += 1
    rep.flag("tb_guru_bank", None, "bank details are loaded unverified: check each before the first payout")


def load_addresses(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    ctx = sales.ctx
    for a in rows(legacy, "SELECT * FROM tb_delivery_address ORDER BY id"):
        account = ctx.student(a["student_id"])
        if account is None:
            rep.exclude("tb_delivery_address", a["id"], ctx.why_no_student(a["student_id"]))
            continue
        code = _text(a["countrycode"], 8)
        sales.addresses[int(a["id"])] = insert(
            target,
            "INSERT INTO txn_delivery_address (account_id, recipient_name, phone_country_code, phone, alternate_phone, "
            "address_line, landmark, city, country_id, state_text, pincode, is_active, legacy_id, created_at) "
            "VALUES (:a, :n, :cc, :ph, :alt, :ad, :lm, :city, :co, :st, :pin, :act, :li, COALESCE(:ca, CURRENT_TIMESTAMP))",
            a=account, n=_text(a["name"], 255) or "(not given)", cc=None if code == "0" else code,
            ph=_text(a["mobile_number"], 20), alt=_text(a["alternate_phone"], 20),
            ad=_text(a["address"], 500) or "(not given)", lm=_text(a["landmark"], 255), city=_text(a["city"], 120),
            co=ctx.countries.get(_int(a["country_id"]) or -1), st=_text(a["state_text"], 120),
            pin=_text(a["pincode"], 12),
            act=1 if str(a["status"]) == "1" and r.legacy_datetime(a["deleted_on"]) is None else 0,
            li=int(a["id"]), ca=r.legacy_datetime(a["added_on"]))
        rep.counts["delivery_address"] += 1


# --------------------------------------------------------------------------
# Orders, lines, access, payments, status history
# --------------------------------------------------------------------------

def load_orders(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    ctx = sales.ctx
    lines_by_order: dict[int, list[dict]] = defaultdict(list)
    for line in rows(legacy, "SELECT * FROM tb_purchase_items ORDER BY id"):
        lines_by_order[int(line["purchase_id"])].append(line)
    # PayPal's log, by order number; an order's first row is its payment, and every other row is reported
    paypal_rows: dict[str, list[dict]] = defaultdict(list)
    for p in rows(legacy, "SELECT * FROM payment ORDER BY id"):
        paypal_rows[str(p["item_number"])].append(p)
    paypal = {number: found[0] for number, found in paypal_rows.items()}
    address_of = {int(d["purchase_id"]): sales.addresses.get(_int(d["delivery_id"]) or -1)
                  for d in rows(legacy, "SELECT purchase_id, delivery_id FROM tb_product_delivery")}
    now = datetime.utcnow()
    used_paypal: set[str] = set()

    for o in rows(legacy, "SELECT * FROM tb_purchase_new ORDER BY id"):
        oid, lines = int(o["id"]), lines_by_order.pop(int(o["id"]), [])
        account = ctx.student(o["student_id"])
        if account is None:
            rep.exclude("tb_purchase_new", oid, f"{ctx.why_no_student(o['student_id'])} ({len(lines)} lines)")
            continue
        status = r.order_status(o["transaction_status"])
        if status is None:
            rep.hold("tb_purchase_new", oid, f"unknown status {o['transaction_status']!r}")
            continue
        currency, gateway = r.order_currency(o["payment_gateway"]), r.order_gateway(o["payment_gateway"],
                                                                                  o["exact_payment_gateway"])
        created = r.legacy_datetime(o["added_on"]) or now
        refund = _money(o["refund_amount"]) if status == "refunded" else None
        number = (_text(o["transaction_number"], 40) or f"OLD-{oid}")
        order_id = insert(
            target,
            "INSERT INTO txn_order (account_id, order_number, status, currency, subtotal_inr, subtotal_usd, "
            "discount_inr, discount_usd, total_inr, total_usd, refunded_inr, refunded_usd, "
            "delivery_address_id, legacy_status_code, legacy_id, created_at, updated_at) VALUES (:a, :n, :s, :c, "
            ":si, :su, :di, :du, :ti, :tu, :ri, :ru, :da, :lc, :li, :ca, :ua)",
            a=account, n=number, s=status, c=currency,
            si=_money(o["actual_amount_inr"]) if o["actual_amount_inr"] is not None else _money(o["total_payable_amount"]),
            su=_money(o["actual_amount_usd"]) if o["actual_amount_usd"] is not None else _money(o["total_payable_amount_usd"]),
            di=_money(o["offer_amount_inr"]) or 0, du=_money(o["offer_amount_usd"]),
            ti=_money(o["total_payable_amount"]) or 0, tu=_money(o["total_payable_amount_usd"]),
            ri=refund if refund and currency == "INR" else 0, ru=refund if refund and currency == "USD" else None,
            da=address_of.get(oid),
            lc=_int(o["transaction_status"]), li=oid, ca=created,
            ua=r.legacy_datetime(o["refund_entered_on"]) or r.legacy_datetime(o["last_updated_on"]) or created)
        sales.orders[oid] = (order_id, status, currency)
        rep.counts[f"order_{status}"] += 1
        if gateway == "free":
            rep.counts[f"order_{status}_free"] += 1
        if str(o["transaction_status"]) == "5":
            rep.counts["order_status_5_kept_as_abandoned"] += 1
        coupon = sales.coupons.get(_int(o["coupon_id"]) or -1)
        if coupon:
            # The order used the coupon. A paid order counts as a use of it; a refunded order's use is reversed.
            discount_id, code_id = coupon
            redemption = None
            if status in ("paid", "refunded"):
                redemption = insert(
                    target,
                    "INSERT INTO txn_discount_redemption (discount_id, code_id, order_id, account_id, amount_inr, "
                    "amount_usd, status, created_at) VALUES (:d, :c, :o, :a, :i, :u, :s, :ca)",
                    d=discount_id, c=code_id, o=order_id, a=account, i=_money(o["offer_amount_inr"]) or 0,
                    u=_money(o["offer_amount_usd"]), s="reversed" if status == "refunded" else "applied", ca=created)
            target.execute(text(
                "INSERT INTO txn_order_discount (order_id, discount_id, redemption_id, amount_inr, amount_usd) "
                "VALUES (:o, :d, :r, :i, :u)"),
                {"o": order_id, "d": discount_id, "r": redemption, "i": _money(o["offer_amount_inr"]) or 0,
                 "u": _money(o["offer_amount_usd"])})
            rep.counts["order_discount"] += 1
        elif _int(o["coupon_id"]):
            rep.flag("tb_purchase_new", oid, f"coupon {o['coupon_id']} was not loaded; the discount is kept")

        loaded_lines = 0
        for line in lines:
            table = r.PURCHASE_ITEM_TABLES.get(str(line["item_type"]))
            item = ctx.item(table, line["item_id"]) if table else None
            if item is None:
                rep.exclude("tb_purchase_items", line["id"], f"{table or 'item type ' + str(line['item_type'])} "
                                                             f"{line['item_id']} not loaded")
                rep.flag("tb_purchase_new", oid, f"line {line['id']} could not be loaded: the order's lines "
                                                 "don't add up to its total")
                continue
            price = None
            if PRICE_TABLES.get(str(line["item_type"])) and _int(line["cost_package_id"]):
                price = ctx.prices.get((PRICE_TABLES[str(line["item_type"])], _int(line["cost_package_id"])))
            if price is None and table == "tb_programme":
                price = ctx.prices.get(("tb_programme", _int(line["item_id"])))  # a free workshop's price
            kind = sales.price_kind.get(price) or ("renewal" if _int(line["parent_id"]) else "fresh")
            validity = r.package_validity(_int(line["valid_type"]), _int(line["valid_days"]))
            line_id = insert(
                target,
                "INSERT INTO txn_order_item (order_id, item_id, price_id, price_kind, quantity, unit_price_inr, "
                "unit_price_usd, line_total_inr, line_total_usd, validity_value, validity_unit, legacy_id) VALUES "
                "(:o, :i, :p, :k, :q, :ui, :uu, :li_, :lu, :vv, :vu, :li)",
                o=order_id, i=item, p=price, k=kind, q=_int(line["quantity"]) or 1,
                ui=_money(line["actual_price_inr"]) if line["actual_price_inr"] is not None else _money(line["actual_price"]),
                uu=_money(line["actual_price_usd"]), li_=_money(line["payable_amount_inr"]) or 0,
                lu=_money(line["payable_amount_usd"]),
                vv=validity[0] if validity else None, vu=validity[1] if validity else None, li=int(line["id"]))
            sales.order_items[int(line["id"])] = (line_id, oid)
            loaded_lines += 1
            rep.counts["order_line"] += 1

            # Access: what a paid line gave, from the old site's own dates. A refunded order's access was taken.
            active_on_old_site = str(line["status"]) == "1"
            if status in ("paid", "refunded"):
                start = _start(line["valid_from"]) or created
                end = _start(line["valid_to"])
                if status == "refunded":
                    state = "revoked"
                elif not active_on_old_site:
                    state = "revoked"
                    rep.flag("tb_purchase_items", line["id"], "paid, but its access was off on the old site")
                else:
                    state = "expired" if end and end < now else "active"
                target.execute(text(
                    "INSERT INTO txn_entitlement (account_id, item_id, order_item_id, access_start, access_end, status, "
                    "created_at) VALUES (:a, :i, :oi, :s, :e, :st, :ca)"),
                    {"a": account, "i": item, "oi": line_id, "s": start, "e": end, "st": state, "ca": created})
                rep.counts[f"access_{state}"] += 1
            elif active_on_old_site:
                rep.flag("tb_purchase_items", line["id"], f"access was on at the old site, but the order is {status} "
                                                          "(not paid): no access is given. Check it")
        if lines and not loaded_lines:
            rep.flag("tb_purchase_new", oid, "none of its lines could be loaded")

        # Payment: the attempt that paid, failed or was refunded. Free registrations and abandoned
        # checkouts have none. PayPal's log gives its reference.
        pp = paypal.get(str(o["transaction_number"]))
        if pp:
            used_paypal.add(str(o["transaction_number"]))
        if pp and status in ("abandoned",):
            rep.flag("tb_purchase_new", oid, f"PayPal recorded a {pp['payment_status']} payment of "
                                             f"{pp['payment_amount']} {pp['payment_currency']}, but the old site never "
                                             "marked the order paid. Check it")
        if status in PAYMENT_STATUS and gateway != "free":
            amount = _money(pp["payment_amount"]) if pp else _money(
                o["total_payable_amount_usd"] if currency == "USD" else o["total_payable_amount"])
            target.execute(text(
                "INSERT INTO txn_payment (order_id, gateway, gateway_order_id, gateway_payment_id, status, amount, "
                "currency, legacy_gateway_status, legacy_id, created_at) VALUES (:o, :g, :go, :gp, :s, :a, :c, :lg, "
                ":li, :ca)"),
                {"o": order_id, "g": gateway, "go": _text(o["razorpay_order_id"], 100),
                 "gp": _text(pp["txn_id"], 100) if pp else None, "s": PAYMENT_STATUS[status], "a": amount or 0,
                 "c": (pp["payment_currency"] if pp else currency)[:3], "lg": _text(pp["payment_status"], 40) if pp else None,
                 "li": int(pp["id"]) if pp else None, "ca": r.legacy_datetime(pp["create_at"]) if pp else created})
            rep.counts["payment"] += 1
            if pp and pp["payment_currency"] != currency:
                rep.flag("tb_purchase_new", oid, f"PayPal took {pp['payment_currency']}, the order is in {currency}")

    for oid, lines in lines_by_order.items():
        for line in lines:
            rep.exclude("tb_purchase_items", line["id"], f"its order ({oid}) is not in the export")
    for number, found in paypal_rows.items():
        for i, p in enumerate(found):
            what = f"PayPal payment {p['item_name']!r} of {p['payment_amount']} {p['payment_currency']}"
            if number not in used_paypal:
                rep.exclude("payment", p["id"], f"{what} matches no loaded order")
            elif i and p["txn_id"] == found[0]["txn_id"]:
                # PayPal sends its notice again until the site answers; in late 2020 the old site
                # did not, so one payment was logged up to 16 times. Loaded once.
                rep.exclude("payment", p["id"], f"{what}: PayPal's notice repeated for order {number}, "
                                                "same transaction, loaded once")
            elif i:
                rep.flag("payment", p["id"], f"{what}: a second PayPal transaction ({p['txn_id']}) for order "
                                             f"{number}, not loaded. Check whether the customer paid twice")

    # Status history, from the old log, then the close of the checkouts that were never paid.
    history: dict[int, list[dict]] = defaultdict(list)
    for entry in rows(legacy, "SELECT * FROM tb_transaction_log ORDER BY purchase_id, log_date_time, id"):
        history[int(entry["purchase_id"])].append(entry)
    batch = []
    for oid, entries in history.items():
        if oid not in sales.orders:
            for entry in entries:
                rep.exclude("tb_transaction_log", entry["id"], f"order {oid} not loaded")
            continue
        order_id, status, _ = sales.orders[oid]
        before = None
        for entry in entries:
            to = LOG_STATUS.get(str(entry["transaction_status"]))
            when = r.legacy_datetime(entry["log_date_time"])
            if to is None or when is None:
                rep.exclude("tb_transaction_log", entry["id"], "unknown status or no date")
                continue
            batch.append({"o": order_id, "f": before, "t": to, "li": int(entry["id"]), "ca": when})
            before = to
    if batch:
        target.execute(text("INSERT INTO log_order_status (order_id, from_status, to_status, legacy_id, created_at) "
                            "VALUES (:o, :f, :t, :li, :ca)"), batch)
    rep.counts["order_status_history"] = len(batch)
    closed = [{"o": order_id, "ca": now} for order_id, status, _ in sales.orders.values() if status == "abandoned"]
    if closed:
        target.execute(text("INSERT INTO log_order_status (order_id, from_status, to_status, created_at) "
                            "VALUES (:o, NULL, 'abandoned', :ca)"), closed)
    rep.counts["order_closed_as_abandoned"] = len(closed)


def load_shipments(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    delivered = {int(d["purchase_id"]): d for d in rows(legacy, "SELECT * FROM tb_delivery_details ORDER BY id")}
    shipped: dict[int, list[dict]] = defaultdict(list)
    for s in rows(legacy, "SELECT * FROM tb_shipping_details ORDER BY id"):
        shipped[int(s["purchase_id"])].append(s)
    for oid in sorted(set(delivered) | set(shipped)):
        if oid not in sales.orders:
            rep.exclude("tb_shipping_details", None, f"shipment of order {oid}, which is not loaded")
            continue
        order_id, status, _ = sales.orders[oid]
        address = target.execute(text("SELECT delivery_address_id FROM txn_order WHERE id = :o"), {"o": order_id}).scalar()
        parcels = shipped.get(oid) or [None]
        for n, s in enumerate(parcels):
            d = delivered.get(oid) if n == len(parcels) - 1 else None
            on = r.legacy_date(d["delivery_date"]) if d else None
            target.execute(text(
                "INSERT INTO txn_shipment (order_id, address_id, shipped_on, tracking_number, delivered_on, "
                "proof_image_key, status, legacy_id) VALUES (:o, :a, :so, :tn, :do, :img, :st, :li)"),
                {"o": order_id, "a": address, "so": r.legacy_date(s["shipping_date"]) if s else None,
                 "tn": _text(s["shipping_number"], 100) if s else None, "do": on,
                 "img": _file_key("delivery", d["drv_img"]) if d else None,
                 "st": "delivered" if on else ("shipped" if s else "preparing"), "li": int(s["id"]) if s else None})
            rep.counts["shipment"] += 1
        if status != "paid":
            rep.flag("tb_purchase_new", oid, f"a parcel was recorded, but the order is {status}. Check it")


# --------------------------------------------------------------------------
# Revenue and payouts
# --------------------------------------------------------------------------

def load_revenue(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    subs: dict[int, list[dict]] = defaultdict(list)
    for s in rows(legacy, "SELECT * FROM tb_revenue_generate_sub ORDER BY revenue_generate_id, id"):
        subs[int(s["revenue_generate_id"])].append(s)
    done: set[int] = set()
    batch = []
    for g in rows(legacy, "SELECT * FROM tb_revenue_generate WHERE amount_from = 's' ORDER BY id"):
        gid, parts = int(g["id"]), subs.get(int(g["id"]), [])
        found = sales.order_items.get(_int(g["purchase_item_table_id"]) or -1)
        if found is None:
            rep.exclude("tb_revenue_generate", gid, "its order line is not loaded (a staff test account's, or missing)")
            continue
        line_id, oid = found
        status = sales.orders[oid][1]
        if status != "paid":
            rep.exclude("tb_revenue_generate", gid, f"its order is {status}, not paid")
            rep.flag("tb_purchase_new", oid, f"the old site split a sale for it, but the order is {status}")
            continue
        if line_id in done:
            rep.exclude("tb_revenue_generate", gid, "a second split of the same order line; the first is kept")
            continue
        done.add(line_id)
        rule = next((sales.rule_lines[_int(p["revenue_settings_id"])][1] for p in parts
                     if _int(p["revenue_settings_id"]) in sales.rule_lines), None)
        entry = insert(
            target,
            "INSERT INTO rev_revenue_entry (order_item_id, rule_id, gross_amount, currency, status, legacy_id, created_at) "
            "VALUES (:oi, :r, :g, 'INR', 'calculated', :li, :ca)",
            oi=line_id, r=rule, g=_money(g["total_amount"]) or 0, li=gid, ca=r.legacy_datetime(g["added_on"]) or datetime.utcnow())
        rep.counts["revenue_entry"] += 1
        # The old site wrote a guru's line after TDS, with TDS as a line of its own: every split's lines,
        # TDS included, add up to the sale (all 3,880). The admin keeps a payee's whole share on their
        # line and TDS as kept back from it. So the TDS goes back onto the guru's first share line.
        kept_back: dict = defaultdict(Decimal)
        for p in parts:
            head = sales.heads.get(_int(p["ded_id"]))
            if head and head[1] == "from_share" and _int(p["guru_id"]):
                kept_back[_int(p["guru_id"])] += _money(p["amount"]) or 0
        for p in parts:
            head = sales.heads.get(_int(p["ded_id"]))
            if head is None:
                rep.exclude("tb_revenue_generate_sub", p["id"], f"deduction head {p['ded_id']} not loaded")
                continue
            person = sales.guru(p["guru_id"])
            if _int(p["guru_id"]) and person is None:
                rep.flag("tb_revenue_generate_sub", p["id"], f"guru {p['guru_id']} not loaded; the line has no payee")
            rule_line = sales.rule_lines.get(_int(p["revenue_settings_id"]) or -1)
            amount = _money(p["amount"]) or 0
            if head[2] and head[1] != "from_share" and _int(p["guru_id"]) in kept_back:
                amount += kept_back.pop(_int(p["guru_id"]))
            batch.append({"e": entry, "h": head[0], "c": person, "a": amount,
                          "rl": rule_line[0] if rule_line else None, "li": int(p["id"])})
    if batch:
        target.execute(text("INSERT INTO rev_revenue_line (entry_id, head_id, contributor_id, amount, rule_line_id, legacy_id) "
                            "VALUES (:e, :h, :c, :a, :rl, :li)"), batch)
    rep.counts["revenue_line"] = len(batch)


def shares_from(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    for g in rows(legacy, "SELECT id, revenue_from FROM tb_guru_basics WHERE revenue_from IS NOT NULL"):
        day, person = r.legacy_date(g["revenue_from"]), sales.guru(g["id"])
        if day and person:
            target.execute(text("UPDATE usr_contributors SET shares_from = :d WHERE id = :c"), {"d": day, "c": person})
            rep.counts["shares_from_set"] += 1


def mark_in_house(target: Connection, sales: Sales, rep: Report) -> None:
    """The platform's own production credit (legacy_rules.IN_HOUSE_CONTRIBUTORS): kept on its work,
    never owed, off the site's artists list."""
    for table, legacy_id in sorted(r.IN_HOUSE_CONTRIBUTORS):
        person = sales.ctx.person(table, legacy_id)
        if person is None:
            rep.flag(table, legacy_id, "the in-house production credit is not loaded")
            continue
        target.execute(text("UPDATE usr_contributors SET is_in_house = 1, profile_status = 'draft', "
                            "published_from = NULL WHERE id = :c"), {"c": person})
        rep.counts["contributor_in_house"] += 1


def split_recent_sales(legacy: Connection, target: Connection, rep: Report) -> None:
    """The old site stopped working out splits on its last run (24 October 2026). The paid sales from
    that day on are split here with the old site's own split settings, as the admin splits a sale, so
    what gurus are owed is complete (business answer, 2026-12-08). As the old site did, a sale paid in
    dollars is split in rupees, on its rupee price. Older sales the old site never split stay unsplit:
    it never counted them towards anyone's share."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app import revenue
    from app.models import Order, OrderItem, RevenueEntry, RevenueLine

    last = legacy.execute(text("SELECT MAX(added_on) FROM tb_revenue_generate WHERE amount_from = 's'")).scalar()
    since = r.legacy_datetime(last)
    if since is None:
        return
    since = datetime.combine(since.date(), time.min)
    db = Session(bind=target)
    try:
        has_entry = {row[0] for row in db.execute(text("SELECT order_item_id FROM rev_revenue_entry"))}
        found = db.execute(
            select(OrderItem, Order).join(Order, Order.id == OrderItem.order_id)
            .where(Order.status == "paid", Order.created_at >= since, OrderItem.line_total_inr > 0)
            .order_by(Order.created_at, OrderItem.id)).all()
        for line, order in found:
            if line.id in has_entry:
                continue
            rule = revenue.find_rule(db, line.item_id, line.price_id, order.created_at.date())
            if rule is None:
                rep.flag("txn_order_item", line.id, f"sale of {order.created_at:%d %b %Y} ({order.order_number}) has "
                                                    "no split setting for its item; finance can split it later")
                continue
            entry = RevenueEntry(order_item_id=line.id, rule_id=rule.id, gross_amount=Decimal(line.line_total_inr),
                                 currency="INR", status="calculated", created_at=order.created_at)
            db.add(entry)
            db.flush()
            for part in revenue.split(entry.gross_amount, revenue.rule_lines(db, rule.id)):
                db.add(RevenueLine(entry_id=entry.id, head_id=part["head"].id, contributor_id=part["contributor_id"],
                                   amount=part["amount"], rule_line_id=part["line"].id))
            db.flush()
            rep.counts["revenue_entry_worked_out_for_recent_sales"] += 1
    finally:
        db.close()


def unpaid_shares(target: Connection, contributor: int) -> list[dict]:
    """A contributor's payee shares, oldest first, net of what was kept back (TDS) in the same sale,
    from their shares_from day. As revenue.payee_lines in the admin."""
    since = target.execute(text("SELECT shares_from FROM usr_contributors WHERE id = :c"), {"c": contributor}).scalar()
    found = target.execute(text(
        "SELECT l.id, l.entry_id, l.amount, h.stage, e.created_at FROM rev_revenue_line l "
        "JOIN rev_revenue_entry e ON e.id = l.entry_id JOIN rev_deduction_head h ON h.id = l.head_id "
        "WHERE l.contributor_id = :c AND e.status = 'calculated' AND (h.stage = 'from_share' OR h.is_payee_line = 1) "
        "AND l.id NOT IN (SELECT revenue_line_id FROM rev_payout_line WHERE revenue_line_id IS NOT NULL) "
        "ORDER BY e.created_at, l.id"), {"c": contributor}).mappings().all()
    shares, first, kept = [], {}, defaultdict(Decimal)
    for row in found:
        if since and row["created_at"].date() < since:
            continue
        if row["stage"] == "from_share":
            kept[row["entry_id"]] += Decimal(row["amount"])
            continue
        share = {"id": row["id"], "entry": row["entry_id"], "when": row["created_at"], "net": Decimal(row["amount"])}
        shares.append(share)
        first.setdefault(row["entry_id"], share)
    for entry, amount in kept.items():
        if entry in first:
            first[entry]["net"] -= amount
    return shares


def load_payouts(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    payments = rows(legacy, "SELECT * FROM tb_revenue_generate WHERE amount_from = 'i' ORDER BY added_on, id")
    if not payments:
        return
    approver = old_site_account(target)
    by_person: dict[int, list[tuple[int, dict]]] = defaultdict(list)
    for p in payments:
        person = sales.guru(p["guru_id"])
        if person is None:
            rep.exclude("tb_revenue_generate", p["id"], f"payment to guru {p['guru_id']}, who is not loaded")
            continue
        kind = r.payout_kind(p["return_type"])
        paid = r.legacy_datetime(p["added_on"])
        bank = sales.banks.get(_int(p["bank_id"]) or -1)
        if _int(p["bank_id"]) and bank is None:
            rep.flag("tb_revenue_generate", p["id"], f"bank account {p['bank_id']} not loaded")
        payout = insert(
            target,
            "INSERT INTO rev_payout (contributor_id, bank_account_id, kind, amount, currency, status, requested_by, "
            "approved_by, approved_at, paid_on, payment_reference, remarks, legacy_id, created_at) VALUES (:c, :b, :k, "
            ":a, 'INR', 'paid', :rb, :ab, :at, :po, :ref, :rm, :li, :ca)",
            c=person, b=bank, k=kind, a=_money(p["total_amount"]) or 0, rb=sales.ctx.superadmin, ab=approver, at=paid,
            po=paid.date() if paid else None, ref=_text(p["pyment_ref_no"], 100),
            rm="Paid through the old site, which had no approval step."
               + (" A workshop fee, apart from the share of online sales." if kind == "workshop_fee" else ""),
            li=int(p["id"]), ca=paid or datetime.utcnow())
        rep.counts[f"payout_{kind}"] += 1
        if kind == "workshop_fee":
            target.execute(text("INSERT INTO rev_payout_line (payout_id, revenue_line_id, amount) VALUES (:p, NULL, :a)"),
                           {"p": payout, "a": _money(p["total_amount"]) or 0})
        else:
            by_person[person].append((payout, p))

    # Each payment marks the guru's oldest unpaid sales, before its day, as paid, up to its amount. What a
    # payment can't cover is carried to the next. What is owed is still exactly earned less paid.
    for person, paid_list in by_person.items():
        shares = unpaid_shares(target, person)
        room, used = Decimal("0"), 0
        for payout, p in paid_list:
            room += _money(p["total_amount"]) or 0
            day = r.legacy_datetime(p["added_on"])
            covered = []
            while used < len(shares) and shares[used]["when"] <= day and shares[used]["net"] <= room:
                covered.append(shares[used])
                room -= shares[used]["net"]
                used += 1
            if covered:
                target.execute(text("INSERT INTO rev_payout_line (payout_id, revenue_line_id, amount) VALUES (:p, :l, :a)"),
                               [{"p": payout, "l": s["id"], "a": s["net"]} for s in covered])
            rep.counts["payout_sales_marked_paid"] += len(covered)
        if room:
            rep.flag("usr_contributors", person, f"paid Rs {room} more than the sales its payments could be matched "
                                                 "to (oldest first, before each payment)")


# --------------------------------------------------------------------------
# Certificates, and the items restored for their orders
# --------------------------------------------------------------------------

def load_certificates(legacy: Connection, target: Connection, sales: Sales, rep: Report) -> None:
    ctx, batch = sales.ctx, []
    for c in rows(legacy, "SELECT * FROM tb_certificate_download ORDER BY id"):
        account, when = ctx.student(c["student_id"]), r.legacy_datetime(c["downloaded_on"])
        if account is None or when is None:
            rep.exclude("tb_certificate_download", c["id"], ctx.why_no_student(c["student_id"]) if account is None
                        else "no date")
            continue
        batch.append({"a": account, "n": _text(c["student_name"], 255) or "(not given)", "d": when, "li": int(c["id"])})
    if batch:
        target.execute(text("INSERT INTO eng_certificate_download (account_id, order_id, name_on_certificate, "
                            "downloaded_at, legacy_id) VALUES (:a, NULL, :n, :d, :li)"), batch)
        rep.flag("tb_certificate_download", None, "the old site's purchase_id on a certificate matches none of the "
                                                  "student's orders (1 of 618), so certificates are loaded without "
                                                  "their order")
    rep.counts["certificate_download"] = len(batch)


def remove_restored(legacy: Connection, target: Connection, rep: Report) -> None:
    if not legacy.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() "
                               f"AND table_name = '{RESTORED}'")).first():
        return
    for table, legacy_id in legacy.execute(text(f"SELECT legacy_table, legacy_id FROM {RESTORED} ORDER BY 1, 2")):
        item = target.execute(text("SELECT id FROM cnt_item WHERE legacy_table = :t AND legacy_id = :i"),
                              {"t": table, "i": legacy_id}).scalar()
        if item is None:
            rep.flag(table, legacy_id, "restored for its orders, but not loaded")
            continue
        target.execute(text("UPDATE cnt_item SET status = 'archived', visibility = 'hidden' WHERE id = :i"), {"i": item})
        target.execute(text("UPDATE cnt_price SET is_active = 0 WHERE item_id = :i"), {"i": item})
        target.execute(text("DELETE FROM cnt_latest WHERE item_id = :i"), {"i": item})
        rep.counts[f"removed_item_kept_for_orders_{table}"] += 1


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def run(legacy_url: str, target_url: str) -> Report:
    rep = Report()
    with create_engine(legacy_url).connect() as legacy, create_engine(target_url).begin() as target:
        legacy.execute(text("SET SESSION sql_mode = 'NO_AUTO_VALUE_ON_ZERO'"))
        if not target.execute(text("SELECT COUNT(*) FROM txn_discount WHERE legacy_coupon_id IS NOT NULL")).scalar() and \
                not target.execute(text("SELECT COUNT(*) FROM rev_split_rule WHERE legacy_id IS NOT NULL")).scalar():
            raise RuntimeError("Run migrate_legacy.py and migrate_legacy_rest.py first.")
        if already_loaded(target):
            raise RuntimeError("This load has already run (orders from the old site are present). "
                               "Restore the database from before it to run it again.")
        check_schema(target)
        ctx = load_context(target)
        attach_students(legacy, ctx)
        sales = Sales(legacy, target, ctx)
        load_banks(legacy, target, sales, rep)
        load_addresses(legacy, target, sales, rep)
        load_orders(legacy, target, sales, rep)
        # Each code's use count, from the paid orders that used it (capped at the code's own limit).
        target.execute(text(
            "UPDATE txn_discount_code dc JOIN (SELECT code_id, COUNT(*) AS uses FROM txn_discount_redemption "
            "WHERE status = 'applied' GROUP BY code_id) u ON u.code_id = dc.id "
            "SET dc.times_used = LEAST(u.uses, COALESCE(dc.max_uses, u.uses))"))
        load_shipments(legacy, target, sales, rep)
        load_revenue(legacy, target, sales, rep)
        shares_from(legacy, target, sales, rep)
        mark_in_house(target, sales, rep)
        split_recent_sales(legacy, target, rep)
        load_payouts(legacy, target, sales, rep)
        load_certificates(legacy, target, sales, rep)
        remove_restored(legacy, target, rep)
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", default="migration-report-sales.json", help="where to write the report")
    args = parser.parse_args()
    legacy_url, target_url = os.environ.get("LEGACY_DATABASE_URL"), os.environ.get("DATABASE_URL")
    if not legacy_url or not target_url:
        print("Set LEGACY_DATABASE_URL and DATABASE_URL", file=sys.stderr)
        return 2
    rep = run(legacy_url, target_url)
    Path(args.report).write_text(json.dumps({
        "counts": dict(rep.counts), "excluded": rep.excluded, "held": rep.held, "review": rep.review,
    }, indent=2, default=str), encoding="utf-8")
    print(f"Done. {sum(v for k, v in rep.counts.items() if not k.startswith('order_status_5'))} rows loaded. "
          f"Report: {args.report}")
    print(f"Excluded: {len(rep.excluded)}  Held: {len(rep.held)}  To review: {len(rep.review)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
