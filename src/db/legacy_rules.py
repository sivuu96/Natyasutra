"""Pure mapping rules from the legacy CodeIgniter schema to the new content and auth model.

Every rule here is a decision recorded in studio/docs/content-model.md (section 12) or
studio/docs/adr-log.md. Nothing in this module touches a database, so the rules can be
tested on their own (see db/tests/test_legacy_rules.py).
"""

from __future__ import annotations

import re
from datetime import date, datetime, time
from difflib import SequenceMatcher
from html import unescape

# ---- Test data, excluded from the load (business answers, content-model 12.4) ----

# Programmes that are test entries. 96 is "test prepubication", which is deleted.
TEST_PROGRAMME_IDS = {35, 38, 64, 92, 96, 121, 122}

# Videos that are test entries: blank, "ghgfhgf", "Test" and "tttttttt".
TEST_VIDEO_IDS = {1, 2, 3, 4}

# Packages that price test videos (5 and 20 INR) are excluded with them.
TEST_PACKAGE_ITEM_IDS = {1, 2, 96}

# Free-class test row ("test title", decision 19).
TEST_FREECLASS_IDS = {1}

# ---- Status (content-model 6.9, decision 17) ----

def item_status(legacy_status: int | str | None) -> tuple[str, str, bool]:
    """Return (status, visibility, is_deleted) for a legacy status code.

    0 = private  -> draft, hidden
    1 = public   -> published, public
    2 = deleted  -> archived, hidden, deleted
    """
    code = str(legacy_status)
    if code == "1":
        return ("published", "public", False)
    if code == "2":
        return ("archived", "hidden", True)
    return ("draft", "hidden", False)  # 0, and anything unexpected, stays hidden


# ---- Access and pricing (decisions 9 and 17) ----

def programme_access_model(cost_type: str | int | None) -> str | None:
    """Programme cost_type: 1 free, 2 paid (time-limited, subscription), 3 one-time."""
    return {"1": "free", "2": "subscription", "3": "purchase"}.get(str(cost_type))


def package_price_kind(cost_type: str | None) -> str:
    """Package cost_type: f is a fresh purchase, r is a renewal price."""
    return "renewal" if cost_type == "r" else "fresh"


def package_validity(valid_type: int | None, valid_days: int | None) -> tuple[int, str] | None:
    """Map the package validity to (value, unit), or None when the row must be held.

    valid_type 0 and 1 are days, 2 is months, 3 is years. A zero or missing count
    is a data error, so the row is held, not priced.
    """
    if valid_type is None or valid_days in (None, 0):
        return None
    unit = {0: "days", 1: "days", 2: "months", 3: "years"}.get(int(valid_type))
    if unit is None:
        return None
    return (int(valid_days), unit)


def package_is_active(status: int | str | None) -> tuple[bool, bool]:
    """Return (is_active, should_load) for a package status.

    1 public -> active. 0 private -> inactive, kept. 3 deleted -> not loaded.
    """
    code = str(status)
    if code == "1":
        return (True, True)
    if code == "0":
        return (False, True)
    return (False, False)


def money(value: str | int | float | None) -> float | None:
    """Legacy money columns use 0 for 'no price'. Return None for zero or blank."""
    if value in (None, "", "NULL"):
        return None
    number = float(value)
    return number if number > 0 else None


# ---- Dates ----

LEGACY_EMPTY_DATES = {"0000-00-00", "0000-00-00 00:00:00", "1970-01-01"}


def legacy_date(value) -> date | None:
    """Parse a legacy date, treating zero dates and the 1970 placeholder as missing.

    Accepts the date and datetime objects MySQL returns, and plain text from the dump.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return None if value.isoformat() in LEGACY_EMPTY_DATES or value.year < 1900 else value
    if not value or str(value).strip("'") in LEGACY_EMPTY_DATES:
        return None
    text = str(value).strip("'")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.date()
        except ValueError:
            continue
    return None


def legacy_datetime(value) -> datetime | None:
    """A legacy date and time. A plain date (a DATE column, such as a workshop's day) is midnight."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return None if value.year < 1900 else value
    if isinstance(value, date):
        day = legacy_date(value)
        return datetime(day.year, day.month, day.day) if day else None
    if not value:
        return None
    text = str(value).strip("'")
    if text.startswith("0000") or text in LEGACY_EMPTY_DATES:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def legacy_clock(text) -> time | None:
    """A time typed on the old site, such as '07:00 PM' or '19:00'."""
    text = (str(text or "")).strip().upper().replace(".", "")
    for fmt in ("%I:%M %p", "%I:%M%p", "%I %p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


# ---- Text and slugs ----

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str, fallback: str) -> str:
    """Lowercase ASCII slug. Falls back to the given value when the text has no letters."""
    cleaned = _SLUG_RE.sub("-", unescape(text or "").lower()).strip("-")
    return cleaned or fallback


def unique_slug(base: str, legacy_id: int | str, taken: set[str]) -> str:
    """Return base, or base-<legacy id> when base is already used in this kind."""
    slug = base
    if slug in taken:
        slug = f"{base}-{legacy_id}"
    taken.add(slug)
    return slug


def clean_html(value: str | None) -> str:
    """Legacy long text is HTML. Strip the editor's 'xss="removed"' markers only.

    The full sanitiser runs at write time in the admin app. This keeps the text as
    written, with the markers the old editor left behind removed.
    """
    if not value or value in ("NULL", "''"):
        return ""
    text = value
    if text.startswith("'") and text.endswith("'"):
        text = text[1:-1]
    text = text.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")
    text = re.sub(r'\s*xss="removed"', "", text)
    return text.strip()


def plain_text(value: str | None, limit: int = 500) -> str | None:
    """Short text for card summaries. Tags removed, whitespace collapsed, cut at limit."""
    html = clean_html(value)
    if not html:
        return None
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", unescape(text)).strip()
    if not text:
        return None
    return text[:limit]


# ---- Video sources ----

_SRC_RE = re.compile(r'src=\\?"([^"\\]+)\\?"')


def video_source(embed: str | None) -> tuple[str, str | None]:
    """Return (source, external_ref) from the legacy embed markup.

    youtube and vimeo embeds keep the player URL. Anything else is kept as an
    embed with no reference, and goes into the report for review.
    """
    if not embed or embed in ("NULL", "''"):
        return ("external", None)
    text = clean_html(embed)
    match = _SRC_RE.search(text)
    url = match.group(1) if match else None
    if url and "youtube" in url:
        return ("youtube", url)
    if url and "vimeo" in url:
        return ("vimeo", url)
    if url:
        return ("embed", url)
    return ("embed", None)


# ---- Languages (legacy tb_language names to BCP 47) ----

LANGUAGE_CODES = {
    "english": "en", "french": "fr", "hindi": "hi", "malayalam": "ml",
    "german": "de", "arabic": "ar", "italian": "it", "japanese": "ja",
    "portuguese": "pt", "russian": "ru", "spanish": "es", "sanskrit": "sa",
}


def language_code(name: str) -> str:
    return LANGUAGE_CODES.get((name or "").strip().lower(), slugify(name, "und"))


# ---- Contributor roles on items ----

def role_for_programme_guru() -> str:
    return "primary"


def role_for_programme_artist() -> str:
    return "co_teacher"


# ======================================================================
# The second load (migrate_legacy_rest.py): music, galleries, products, projects,
# free classes, people's profiles, coupons, revenue rules and engagement.
# ======================================================================

# Test rows, excluded from the load (content-model 6.3 and 6.7).
TEST_PRODUCT_IDS = {3, 4, 5}          # "test", "testing", "test31"
TEST_PROJECT_IDS = {1}                # "Test Project"
TEST_COUPON_IDS = {1}                 # "test coupon"
TEST_GURU_IDS = {29, 30}              # "test guru 28-12-2022", "tes test"

# "Invis": the platform's own production credit (guru and music artist 20), kept as an in-house
# producer, never owed money and off the site's artists list (business answer, 2026-12-08).
IN_HOUSE_CONTRIBUTORS = {("tb_guru_basics", 20), ("tb_music_artist", 20)}


def url_source(url: str | None) -> tuple[str, str | None]:
    """Return (source, external_ref) for a plain URL or for embed markup, escaped or not."""
    if not url or url in ("NULL", "''"):
        return ("external", None)
    text = unescape(url).strip()
    if "<iframe" in text:
        return video_source(text)
    lowered = text.lower()
    if "youtube" in lowered or "youtu.be" in lowered:
        return ("youtube", text)
    if "vimeo" in lowered:
        return ("vimeo", text)
    if lowered.startswith("http"):
        return ("external", text)
    return ("external", None)


def bare_file_name(url: str | None) -> str | None:
    """A plain file name such as 'Sivoham.mp3' (a file on the old server), else None.

    tb_music.url holds these for almost every row; a web link or embed markup is not one."""
    if not url:
        return None
    name = unescape(url).strip()
    if not name or name in ("NULL", "''") or "://" in name or "<" in name or "/" in name or "\\" in name:
        return None
    return name if "." in name else None


# tb_guru_social_links.social_type, read from the URLs in the dump.
SOCIAL_TYPES = {"1": "youtube", "2": "facebook", "3": "x", "5": "instagram"}


def social_type(code) -> str:
    return SOCIAL_TYPES.get(str(code), "other")


# tb_revenue_deduction_heads.after_total_deduction: n is taken from the sale first, y is a share
# of what is left, g is taken from the guru's share (TDS).
HEAD_STAGES = {"n": "off_the_top", "y": "share", "g": "from_share"}


def head_stage(after_total_deduction) -> str | None:
    return HEAD_STAGES.get(str(after_total_deduction or "").strip().lower())


def head_code(title: str, legacy_id) -> str:
    """A short code from the legacy title: "Payment Gateway Charge" -> payment_gateway_charge."""
    return slugify(title, f"head-{legacy_id}").replace("-", "_")[:40]


def head_pays_contributor(title: str, stage: str) -> bool:
    """The guru's revenue is the line that pays a person. The admin's share stays with NatyaSutra."""
    return stage == "share" and "guru" in (title or "").lower()


def coupon_discount_type(code) -> str | None:
    """tb_coupon.discount_type: 1 is a percent of the price (with a cap), 2 a fixed amount."""
    return {"1": "percent", "2": "amount"}.get(str(code))


def coupon_status(code) -> str:
    """tb_coupon.status follows decision 17: 1 public, 0 private, 2 deleted."""
    return {"1": "active", "0": "paused", "2": "archived"}.get(str(code), "paused")


def discount_status(code) -> str:
    """The same mapping, in the discount vocabulary: active, paused, archived."""
    return coupon_status(code)


def coupon_code(legacy_code: str | None, legacy_id) -> tuple[str, bool]:
    """Return (code, was_made_up). Every legacy coupon has a blank code (the old site applied
    them without one), but the new model needs a unique code to type at checkout."""
    code = re.sub(r"[^A-Z0-9]", "", (legacy_code or "").upper())
    if code:
        return code[:40], False
    return f"LEGACY{legacy_id}", True


def limit_or_none(value) -> int | None:
    """Legacy usage limits use 0 for 'no limit'."""
    return int(value) if str(value or "").isdigit() and int(value) > 0 else None


def review_moderation(admin_approval) -> str:
    """tb_rating_review.admin_approval: a approved and shown, p pending, r rejected (ADR-005)."""
    return {"a": "approved", "r": "rejected"}.get(str(admin_approval or "").lower(), "pending")


def music_package_validity(duration, duration_type) -> tuple[str, int | None, str | None]:
    """Return (access_model, validity_value, validity_unit) for a tb_music_package row.

    A duration of 0 is a one-time purchase, kept for life. Otherwise duration_type 1 is days,
    2 months and 3 years, as in tb_cost_package (content-model 6.6)."""
    count = int(duration) if str(duration or "").isdigit() else 0
    if count <= 0:
        return ("purchase", None, "lifetime")
    unit = {"0": "days", "1": "days", "2": "months", "3": "years"}.get(str(duration_type))
    if unit is None:
        return ("purchase", None, "lifetime")
    return ("subscription", count, unit)


def millimetres(value, unit_code) -> int | None:
    """tb_product dimensions. dimention_in 1 is centimetres (the planner is 21 x 14, an A5 page)."""
    if not str(value or "").isdigit() or int(value) <= 0:
        return None
    factor = {"1": 10, "2": 1, "3": 25}.get(str(unit_code), 10)   # 2 millimetres, 3 inches (rounded)
    return int(value) * factor


def grams(value, unit_code) -> int | None:
    """tb_product weight. weight_in 1 is grams (the planner weighs 320); 2 is kilograms."""
    if not str(value or "").isdigit() or int(value) <= 0:
        return None
    return int(value) * (1000 if str(unit_code) == "2" else 1)


def feedback_status(deleted_on, reply_text) -> str:
    if legacy_datetime(deleted_on):
        return "deleted"
    if reply_text and str(reply_text).strip() not in ("", "NULL"):
        return "replied"
    return "new"


def project_payment_status(status) -> str:
    """tb_class_music_payment.status: 1 is a payment made, 2 one deleted in the old admin."""
    return "paid" if str(status) == "1" else "cancelled"


_TITLES = {"dr", "guru", "smt", "sri", "shri", "vidushi", "pandit", "kalamandalam"}


def name_key(name: str | None) -> str:
    """A loose key for matching a typed name to a record: "Dr. Rajashree Warrier" and
    "Dr Rajashree Warrier" give the same key. Titles and punctuation are ignored."""
    words = re.findall(r"[a-z0-9]+", unescape(name or "").lower())
    return " ".join(w for w in words if w not in _TITLES)


def typed_names(text: str | None) -> list[str]:
    """The names in a typed teacher field, as typed: "A, B and C" gives three."""
    # KNOWN BUG (2026-12-07, not fixed yet): the pattern below holds backspace characters where a word boundary
    # (backslash b) was meant, so it never splits on "and". See studio/docs/open-questions.md, "Legacy data", part D.
    parts = re.split(r",|&|/|;|and", unescape(text or ""), flags=re.I)
    return [" ".join(part.split()) for part in parts if name_key(part)]


def closest_name(key: str, known: list[str], cutoff: float = 0.9) -> tuple[str | None, bool]:
    """The known name key a typed one refers to, and whether it was a near miss.

    Exact first. Otherwise the one known name that is nearly the same spelling ("deepti omcherry
    bhalla" for "deepti omchery bhalla"), or None when none is close or two are equally close."""
    if key in known:
        return key, False
    scored = sorted(((SequenceMatcher(None, key, k).ratio(), k) for k in known), reverse=True)
    if not scored or scored[0][0] < cutoff or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None, False
    return scored[0][1], True


def split_problem(off_the_top: float, shares: float) -> str | None:
    """Why a legacy split setting needs a person to look at it, or None.

    Some settings take more than 100% off the top (for example "Marketing Expense" at 100% on top
    of the gateway charge and GST), or share nothing out. The new model takes each off-the-top
    percent from the full price, so these leave nothing for anyone. Whether the old site applied
    them one after another is a business question, so they load as they were and are listed."""
    if off_the_top >= 100:
        return f"takes {off_the_top:g}% off the top, which leaves nothing to share"
    if round(shares, 3) != 100:
        return f"the shares add up to {shares:g}%, not 100%"
    return None


# ---- The old site's business history (the full export of 2026-12-08) ----

# Staff test accounts, left out with everything they did (business answer, 2026-12-08): the 40
# accounts on the company's own domain and two typos of it. Their 16 paid orders come to Rs 329.
INTERNAL_EMAIL_DOMAINS = ("invis.in", "invis1.in", "invis.innn")


def is_internal_email(email: str | None) -> bool:
    domain = (email or "").strip().lower().rpartition("@")[2]
    return domain in INTERNAL_EMAIL_DOMAINS


def student_aliases(students: list[dict]) -> dict[int, int]:
    """Map every tb_student id to the id of the record its account is made from.

    The old site let one email register more than once. The business decided they become one
    account, with the orders, access and reviews of both (2026-12-08). The record added last is
    kept, so the account has the newest profile. Every other id points at it; a kept id points at
    itself. Needs each row's id, email and added_on."""
    groups: dict[str, list[dict]] = {}
    for row in students:
        email = (row.get("email") or "").strip().lower()
        groups.setdefault(email or f"#{row['id']}", []).append(row)
    aliases: dict[int, int] = {}
    for rows_ in groups.values():
        kept = max(rows_, key=lambda r: (legacy_datetime(r.get("added_on")) or datetime.min, int(r["id"])))
        for row in rows_:
            aliases[int(row["id"])] = int(kept["id"])
    return aliases


# tb_purchase_new.transaction_status. 1 initiated, 2 sent to the gateway, 3 paid, 4 failed, 6 refunded,
# and 5, which the old site does not explain (sent to the gateway, never paid; the business is
# checking it). A checkout that was never paid is an abandoned checkout, as on most shops: kept,
# closed, and off the main Orders list (business answer, 2026-12-08).
ORDER_STATUS = {"1": "abandoned", "2": "abandoned", "3": "paid", "4": "failed", "5": "abandoned", "6": "refunded"}


def order_status(code) -> str | None:
    return ORDER_STATUS.get(str(code))


def order_gateway(code, exact) -> str:
    """Which gateway took the payment. payment_gateway is pm (PayUmoney, then Razorpay in rupees),
    pp (PayPal, then Razorpay in dollars) or BT (bank transfer); exact_payment_gateway, kept from
    2023, is 1 PayUmoney, 2 PayPal, 3 Razorpay, 4 bank transfer. Empty is a free registration."""
    exact_name = {"1": "payumoney", "2": "paypal", "3": "razorpay", "4": "bank_transfer"}.get(str(exact))
    if exact_name:
        return exact_name
    return {"pm": "payumoney", "pp": "paypal", "bt": "bank_transfer"}.get(str(code or "").strip().lower(), "free")


def order_currency(code) -> str:
    """The old site wrote every order as rupees (currency_type 1). A foreign customer (pp) paid in dollars:
    the PayPal log matches the dollar total of every PayPal order, and the business confirmed that the
    ones paid through Razorpay were in dollars too (2026-12-08). Everyone else paid in rupees."""
    return "USD" if str(code or "").strip().lower() == "pp" else "INR"


# tb_purchase_items.item_type: what the line bought, and the legacy table it comes from.
PURCHASE_ITEM_TABLES = {"1": "tb_programme", "2": "tb_video", "4": "tb_music_album", "5": "tb_product"}

# tb_revenue_generate.amount_from: 's' is a sale's split; 'i' a payment made to a guru (with the bank
# account and the bank's reference). return_type: 0 lesson, 1 webinar, 2 workshop. A payment for a
# workshop is a fee, apart from the share of online sales (business answer, 2026-12-08).
def payout_kind(return_type) -> str:
    return "workshop_fee" if str(return_type) == "2" else "sales_share"
