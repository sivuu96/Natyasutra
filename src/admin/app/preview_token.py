"""Signed preview links: let the team see drafts on the real website (page composer, step 6a).

The admin makes a token for the person who is signed in; the website passes it to the site API, which checks it and
then composes the page with drafts and switched-off pages shown (site_api.content.previewing). Nobody else can make
one: it is signed (HMAC-SHA256) with a secret that only the admin (PREVIEW_SECRET) and the site API
(SITE_API_PREVIEW_SECRET) know, and it expires after a while.

A token may also carry a moment ("at", India time as stored, like publish dates), to see the site as it will be
then, with scheduled blocks and content.

Shape: ``v1.<payload>.<signature>``, both parts base64url without padding. The payload is JSON:
``{"by": account id, "exp": unix seconds, "at": "2027-01-01T09:00" or absent}``.
This module is shared by the admin and the site API, so the two can't disagree about it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import datetime

VERSION = "v1"
MIN_SECRET = 32           # characters
DEFAULT_SECONDS = 2 * 3600
MAX_SECONDS = 24 * 3600
MAX_LENGTH = 1000


class BadToken(ValueError):
    """The token can't be used; the message says why, in words a person can act on."""


@dataclass(frozen=True)
class Grant:
    account_id: int
    expires: int                  # unix seconds
    at: datetime | None = None    # the moment to show the site at; None: now


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, body: str) -> str:
    return _b64(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())


def usable(secret: str | None) -> bool:
    return bool(secret) and len(secret) >= MIN_SECRET


def make(secret: str, account_id: int, *, seconds: int = DEFAULT_SECONDS, at: datetime | None = None,
         now: float | None = None) -> str:
    if not usable(secret):
        raise ValueError(f"the preview secret must be at least {MIN_SECRET} characters")
    if not 0 < seconds <= MAX_SECONDS:
        raise ValueError("a preview link lasts from a second to a day")
    payload = {"by": int(account_id), "exp": int((now if now is not None else time.time()) + seconds)}
    if at is not None:
        payload["at"] = at.replace(second=0, microsecond=0, tzinfo=None).isoformat(timespec="minutes")
    body = f"{VERSION}.{_b64(json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8'))}"
    return f"{body}.{_sign(secret, body)}"


def read(secret: str, token: str | None, *, now: float | None = None) -> Grant:
    """The grant in a token, or BadToken."""
    if not usable(secret):
        raise BadToken("Previews are not set up on this server.")
    token = (token or "").strip()
    parts = token.split(".")
    if len(token) > MAX_LENGTH or len(parts) != 3 or parts[0] != VERSION:
        raise BadToken("This is not a preview link.")
    body = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(_sign(secret, body), parts[2]):
        raise BadToken("This preview link is not valid.")
    try:
        payload = json.loads(_unb64(parts[1]))
        account_id, expires = int(payload["by"]), int(payload["exp"])
        at = datetime.fromisoformat(payload["at"]) if payload.get("at") else None
    except (ValueError, KeyError, TypeError):
        raise BadToken("This is not a preview link.") from None
    if expires <= (now if now is not None else time.time()):
        raise BadToken("This preview link has expired. Open a new one from the admin.")
    return Grant(account_id, expires, at)
