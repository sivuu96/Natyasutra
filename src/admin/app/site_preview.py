"""The admin's view of the public site, through the site API (src/api, step 2 of the page composer).

The page layout screens show what the site builds from them: GET /api/compose for one page, and GET /api/sitemap
to find a page of each subject to preview. The API is read over HTTP (SITE_API_URL), never imported, so the admin
sees exactly what the website gets. Without a preview link it answers with what was published, with no visitor: a
draft or a page that is switched off is a 404 there, which the preview says. With PREVIEW_SECRET set, the admin
signs a preview link (app/preview_token.py) and the API shows drafts too, now or at a chosen moment; the same link
opens the website in preview mode.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app import preview_token
from app.config import get_settings

TIMEOUT = 8


@dataclass
class Answer:
    ok: bool
    status: int | None = None
    data: Any = None
    error: str = ""              # for the editor, when not ok


def _get(path: str, params: dict[str, str]) -> Answer:
    """GET a site API address. Replaced in tests."""
    base = get_settings().site_api_url.rstrip("/")
    if not base:
        return Answer(False, error="The preview is off: SITE_API_URL is not set for the admin.")
    url = f"{base}{path}?{urllib.parse.urlencode(params)}" if params else f"{base}{path}"
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            return Answer(True, r.status, json.loads(r.read().decode("utf-8")))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            if params.get("preview"):
                return Answer(False, 404, error="The site has no page at this address, even with drafts (deleted, "
                                                "archived, or no such page).")
            return Answer(False, 404, error="The site has no page at this address now (not live, switched off, "
                                            "or no such page).")
        if e.code == 401:
            return Answer(False, 401, error=f"The site API refused the preview link: {_detail(e)} Check that "
                                            "SITE_API_PREVIEW_SECRET on the site API is the admin's PREVIEW_SECRET.")
        return Answer(False, e.code, error=f"The site API answered {e.code}.")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return Answer(False, error=f"The site API could not be reached ({getattr(e, 'reason', e)}).")


def _detail(e: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(e.read().decode("utf-8")).get("detail") or "")
    except Exception:
        return ""


def compose(path: str, token: str | None = None) -> Answer:
    """The page as the site API builds it; with a preview token, drafts included."""
    return _get("/api/compose", {"path": path, **({"preview": token} if token else {})})


# ---------- previews with drafts (signed links, app/preview_token.py) ----------

def drafts_on() -> bool:
    return preview_token.usable(get_settings().preview_secret)


def token_for(account_id: int, at: datetime | None = None) -> str | None:
    """A preview link's token for the person signed in, or None when previews with drafts are off."""
    if not drafts_on():
        return None
    return preview_token.make(get_settings().preview_secret, account_id, at=at)


def preview_url(path: str, token: str) -> str:
    """The website's address that turns preview on for this browser, then opens the page."""
    return get_settings().site_url.rstrip("/") + "/preview?" + urllib.parse.urlencode({"path": path, "token": token})


def sitemap() -> Answer:
    return _get("/api/sitemap", {})


def example_path(subject: str | None, fixed_path: str | None) -> str | None:
    """A page to preview a template on: a fixed page's own address, or the first live page of the subject in the
    site's sitemap (None if there is none, or the API can't be reached)."""
    if fixed_path:
        return fixed_path
    answer = sitemap()
    if not answer.ok:
        return None
    for p in answer.data.get("pages", []):
        if p.get("subject") == subject:
            return p["path"]
    return None


def website_url(path: str) -> str:
    return get_settings().site_url.rstrip("/") + path


# ---------------------------------------------------------------------------------------------------------------
# The composed page, in words
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class BlockOutline:
    placement_id: int
    zone: str
    block: str
    variant: str | None
    heading: str | None
    slots: list[tuple[str, str]] = field(default_factory=list)
    listing: str = ""


def _short(text: str, n: int = 90) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def describe(value: Any) -> str:
    """One slot's value as a line an editor can read: the words, a button, a picture, or the cards it lists."""
    if value is None:
        return "(empty)"
    if isinstance(value, str):
        return _short(value)
    if isinstance(value, list):
        if not value:
            return "(none)"
        names = [describe(v) for v in value[:4]]
        more = f" and {len(value) - 4} more" if len(value) > 4 else ""
        return f"{len(value)}: " + "; ".join(names) + more
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "cta":
            return f"Button “{value.get('label')}” → {value.get('url')}"
        if kind == "media":
            return f"{'Picture' if value.get('type') == 'image' else 'Video'}: {value.get('key') or value.get('url')}"
        if kind == "testimonial":
            return f"{value.get('rating')}★ {value.get('author')}: {_short(value.get('text', ''), 50)}"
        if kind in ("card", "part", "gallery_media"):
            return _short(value.get("title", ""), 50)
        return _short(json.dumps(value, ensure_ascii=False))
    return _short(str(value))


def outline(data: dict) -> list[BlockOutline]:
    out = []
    for b in data.get("blocks", []):
        listing = b.get("listing")
        out.append(BlockOutline(
            placement_id=b["placement_id"], zone=b["zone"], block=b["block_slug"], variant=b.get("variant"),
            heading=b.get("heading"), slots=[(k, describe(v)) for k, v in b.get("slots", {}).items()],
            listing=f"{listing['total']} in all, {listing['page_size']} a page" if listing else ""))
    return out
