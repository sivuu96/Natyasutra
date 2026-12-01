"""Pure mapping rules from the legacy CodeIgniter schema to the new content and auth model.

Every rule here is a decision recorded in studio/docs/content-model.md (section 12) or
studio/docs/adr-log.md. Nothing in this module touches a database, so the rules can be
tested on their own (see db/tests/test_legacy_rules.py).
"""

from __future__ import annotations

import re
from datetime import date, datetime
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
    if value is None:
        return None
    if isinstance(value, datetime):
        return None if value.year < 1900 else value
    if not value:
        return None
    text = str(value).strip("'")
    if text.startswith("0000") or text in LEGACY_EMPTY_DATES:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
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
