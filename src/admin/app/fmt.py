"""How values are shown: money, dates and plain-word labels. Used by templates and CSV exports."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal


def _amount(value, places: int = 0) -> str:
    amount = Decimal(value or 0)
    if places == 0 and amount != amount.to_integral_value():
        places = 2
    return f"{amount:,.{places}f}"


def inr(value, places: int = 0) -> str:
    return "₹" + _amount(value, places)


def usd(value, places: int = 0) -> str:
    return "$" + _amount(value, places)


def cur(value, currency: str | None, places: int = 0) -> str:
    return usd(value, places) if (currency or "INR").upper() == "USD" else inr(value, places)


def when(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y, %H:%M")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return str(value)


def day(value) -> str:
    if value is None:
        return "—"
    return value.strftime("%d %b %Y")


# When something happened (a log line, an order, a sign-in): the admin saves these in UTC, and they are
# shown in India time. Times copied from the old site, all before the new admin started saving on
# 2026-12-08, are shown as they were kept (review, 2026-12-12). Publish dates and workshop dates are
# typed in India time and saved that way, so they use when and day, not these.
NEW_ADMIN_FROM = datetime(2026, 12, 8)
INDIA_OFFSET = timedelta(hours=5, minutes=30)


def india(value):
    """A saved moment in India time."""
    if isinstance(value, datetime) and value >= NEW_ADMIN_FROM:
        return value + INDIA_OFFSET
    return value


def at(value) -> str:
    return when(india(value))


def at_day(value) -> str:
    return day(india(value))


def iso(value) -> str:
    """For <input type=date> and <input type=datetime-local>."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    return value.isoformat()


ORDER_STATUS = {  # five kept (db/ddl/051_order_statuses.sql), four shown (review, 2026-12-13): a checkout still
    # open ('initiated') reads Unpaid like an abandoned one, the only unpaid kind there is
    "initiated": "Unpaid",
    "paid": "Paid",
    "refunded": "Refunded",
    "failed": "Payment failed",
    "abandoned": "Unpaid",
}
# the Orders list's tabs: everything, then one per status shown
ORDER_TABS = {"": "All", "paid": "Paid", "free": "Free", "unpaid": "Unpaid", "refunded": "Refunded",
              "failed": "Payment failed"}


def order_status(order) -> str:
    """An order's status as shown: a completed order that came to nothing reads Free (review, 2026-12-13)."""
    from app.sales import is_free
    return "Free" if is_free(order) else ORDER_STATUS.get(order.status, order.status)
# an order's history keeps the steps as they were, some from before the five
ORDER_STEP = {**ORDER_STATUS, "initiated": "Checkout started", "abandoned": "Unpaid (checkout not completed)",
              "at_gateway": "At the payment page", "cancelled": "Cancelled"}
PAYOUT_KINDS = {"sales_share": "Share of sales", "project_fee": "Project fee", "workshop_fee": "Workshop fee"}
PAYMENT_STATUS = {"pending": "Pending", "completed": "Completed", "failed": "Failed", "refunded": "Refunded"}
ENTITLEMENT_STATUS = {"active": "Active", "expired": "Ended", "revoked": "Taken away"}
ACCOUNT_STATUS = {"pending": "Not verified yet", "active": "Active", "suspended": "Suspended", "closed": "Closed"}
DISCOUNT_STATUS = {"draft": "Not ready", "active": "Can be used", "paused": "Paused", "archived": "Removed"}
SHIPMENT_STATUS = {"preparing": "To send", "shipped": "Sent", "delivered": "Delivered", "returned": "Returned"}
# payments are recorded once made (055); requested and approved are only on payouts from before that
PAYOUT_STATUS = {"paid": "Paid", "cancelled": "Cancelled", "requested": "Not paid yet", "approved": "Not paid yet"}
REVIEW_STATUS = {"pending": "Waiting", "approved": "Shown on the site", "rejected": "Rejected"}
FEEDBACK_STATUS = {"new": "New", "replied": "Replied", "closed": "Closed", "deleted": "Deleted"}
CART_STATUS = {"open": "Open", "checked_out": "Checked out", "abandoned": "Abandoned"}
CONTRIBUTOR_TYPES = {"guru": "Guru", "artist": "Artist", "producer": "Producer"}
MEDIA_TYPES = {"video": "Video", "track": "Music track", "photo": "Photo", "document": "Document", "audio": "Audio"}
MEDIA_SOURCES = {"youtube": "YouTube", "vimeo": "Vimeo", "embed": "Embed code or player link",
                 "external": "Link to a file", "upload": "Uploaded file", "instagram": "Instagram"}
IMAGE_ROLES = {"cover": "Cover", "thumbnail": "Thumbnail", "share": "Social share", "banner": "Banner",
               "home": "Thumbnail (card picture)", "profile": "Profile", "audio": "Audio file", "video": "Video",
               "trailer": "Trailer", "gallery": "Extra image"}
# On a class, the card picture is the class thumbnail (the old site's home_page_image), and the old
# music section's own thumbnail keeps its name so the two are told apart.
CLASS_IMAGE_ROLES = {**IMAGE_ROLES, "home": "Class thumbnail", "thumbnail": "Thumbnail (old music section)"}
# What kind of media file each role holds. Anything not listed is a photo.
ROLE_MEDIA_TYPES = {"audio": "audio", "video": "video", "trailer": "video"}
HEAD_STAGES = {"off_the_top": "Taken off the top", "share": "A share of what is left",
               "from_share": "Taken from a share (for example TDS)"}
COLLECTION_KINDS = {"programme": "Class", "album": "Music album", "playlist": "Customer playlist",
                    "video_playlist": "Free video playlist",
                    "photo_gallery": "Photo gallery section", "video_gallery": "Video gallery section", "collection": "Collection", "project": "Project",
                    "category": "Art form or topic page"}


def label(mapping: dict, value) -> str:
    return mapping.get(value, value if value is not None else "—")


def mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return email or "—"
    name, domain = email.split("@", 1)
    return (name[:2] + "•••@" + domain) if len(name) > 2 else ("•••@" + domain)


def pct(value) -> str:
    """A percentage as people write it: 5.5%, 40%, 84.7%."""
    if value is None:
        return "—"
    text = format(Decimal(str(value)).normalize(), "f")
    return f"{text}%"


def length(seconds) -> str:
    """A track's or album's length: 4:35, or 1:02:09 from an hour."""
    if seconds is None:
        return "—"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_length(text: str | None) -> int | None:
    """What was typed as a length (4:35, 1:02:09, or plain seconds) in seconds; None if empty.
    ValueError if it can't be read."""
    text = (text or "").strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) > 3 or not all(p.strip().isdigit() for p in parts):
        raise ValueError(text)
    numbers = [int(p) for p in parts]
    if any(n >= 60 for n in numbers[1:]):
        raise ValueError(text)
    total = 0
    for n in numbers:
        total = total * 60 + n
    return total


FILTERS = {"duration": length, "inr": inr, "usd": usd, "when": when, "day": day, "at": at, "at_day": at_day, "iso": iso, "pct": pct}
GLOBALS = {
    "cur": cur, "label": label, "mask_email": mask_email,
    "ORDER_STATUS": ORDER_STATUS, "ORDER_TABS": ORDER_TABS, "order_status": order_status, "ORDER_STEP": ORDER_STEP, "PAYOUT_KINDS": PAYOUT_KINDS, "PAYMENT_STATUS": PAYMENT_STATUS, "ENTITLEMENT_STATUS": ENTITLEMENT_STATUS,
    "ACCOUNT_STATUS": ACCOUNT_STATUS, "DISCOUNT_STATUS": DISCOUNT_STATUS, "SHIPMENT_STATUS": SHIPMENT_STATUS,
    "PAYOUT_STATUS": PAYOUT_STATUS, "REVIEW_STATUS": REVIEW_STATUS, "FEEDBACK_STATUS": FEEDBACK_STATUS,
    "CART_STATUS": CART_STATUS, "CONTRIBUTOR_TYPES": CONTRIBUTOR_TYPES, "MEDIA_TYPES": MEDIA_TYPES,
    "MEDIA_SOURCES": MEDIA_SOURCES, "IMAGE_ROLES": IMAGE_ROLES, "HEAD_STAGES": HEAD_STAGES,
    "COLLECTION_KINDS": COLLECTION_KINDS,
}
