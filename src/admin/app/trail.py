"""Where you came from: the back link at the top of a page and "Save and go back".

The session keeps a short trail of the pages opened, such as Latest > a class > one of its videos.
Each page is placed after the page its link was clicked on (the browser's Referer, same site
only), so using the browser's Back button, or several browser tabs, does not mix the trail up:
opening a page from Dance classes always makes Dance classes its way back. The tabs of one page
(and a save on it) are one step: the step keeps the tab last open. A page in the sidebar starts
a new trail.

A page with no known way back (opened from a bookmark or typed in) shows its usual link instead.
"""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, urlparse

from fastapi import Request

SESSION_KEY = "trail"
LONGEST = 6  # steps kept; the cookie holds the session
SKIP = ("/login", "/confirm", "/logout")


def _key(url: str) -> str:
    return urlparse(url).path.rstrip("/") or "/"


def _same_site_referer(request: Request) -> str | None:
    referer = request.headers.get("referer") or ""
    parsed = urlparse(referer)
    if not parsed.path or (parsed.netloc and parsed.netloc != request.url.netloc):
        return None
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def _label(title: str, url: str) -> str:
    title = unescape(re.sub(r"\s+", " ", title)).strip()[:70] or "Back"
    q = (parse_qs(urlparse(url).query).get("q") or [""])[0].strip()
    return f"{title} (search: {q[:30]})" if q else title


def step(request: Request, top_level: set[str]) -> tuple[list, tuple[str, str] | None]:
    """The trail with this page as its last step (still to be labelled), and the step before it."""
    url = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    here = _key(url)
    trail = [list(s) for s in request.session.get(SESSION_KEY, []) if isinstance(s, list) and len(s) == 2]
    came_from = _same_site_referer(request)
    if here in top_level or any(here.startswith(s) for s in SKIP):
        trail = []
    elif came_from is None:
        trail = []
    else:
        keys = [_key(u) for u, _ in trail]
        origin = _key(came_from)
        trail = trail[:len(keys) - keys[::-1].index(origin)] if origin in keys else []
    keys = [_key(u) for u, _ in trail]
    if here in keys:  # this page, or one of its tabs, again
        trail = trail[:keys.index(here) + 1]
        trail[-1][0] = url
    else:
        trail.append([url, ""])
    trail = trail[-LONGEST:]
    back = tuple(trail[-2]) if len(trail) >= 2 and trail[-2][1] else None
    return trail, back


def remember(request: Request, trail: list, html: str) -> None:
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    name = (title.group(1) if title else "").split("·")[0]
    trail[-1][1] = _label(name, trail[-1][0])
    request.session[SESSION_KEY] = [[u[:400], label] for u, label in trail]


def origin(request: Request, default: str) -> str:
    """For a POST: the page before the one the form is on, or default."""
    came_from = _same_site_referer(request)
    if came_from:
        trail = request.session.get(SESSION_KEY, [])
        keys = [_key(u) for u, _ in trail]
        here = _key(came_from)
        if here in keys and keys.index(here) > 0:
            return trail[keys.index(here) - 1][0]
    return default
