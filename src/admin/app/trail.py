"""Where you came from: the back link at the top of a page and "Save and go back".

The session keeps a short trail of the pages opened, such as Latest > a class > one of its videos.
Each page is placed after the page its link was clicked on (the browser's Referer, same site
only), so using the browser's Back button, or several browser tabs, does not mix the trail up:
opening a page from Dance classes always makes Dance classes its way back. The tabs of one page
(and a save on it) are one step: the step keeps the tab last open. A page in the sidebar starts
a new trail.

Only pages you choose to open are steps. A page the app sends you to by itself (signing in,
"Confirm it's you", an error page) is passed through: it is never a step and never a way back, and
it leaves the trail as it was. So going back from it, by its own link or the browser's Back button,
lands where you would have been without it, and the back link can never lead into a loop: the trail
holds each page once, and only pages you chose. A form shown again with a mistake keeps the back
link it had.

An "Add" form (its address ends in /new) is used up once something is added with it: the new page
takes its place, so the new page goes back to the list it was added from, and so do "Save and go
back" and deleting it, never to an empty Add form.

A page with no known way back (opened from a bookmark or typed in) shows its usual link instead.
"""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, urlparse

from fastapi import Request

SESSION_KEY = "trail"
LONGEST = 6  # steps kept; the cookie holds the session
PASSING = ("/login", "/confirm", "/logout")  # pages the app sends you to by itself
USED_KEY = "trail_used"  # the Add form just sent, to be replaced by the page it added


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


def _passing(key: str) -> bool:
    return any(key == p or key.startswith(p + "/") for p in PASSING)


def _stored(request: Request) -> list:
    """The trail as kept, without anything that is not a step (also from before this rule)."""
    return [list(s) for s in request.session.get(SESSION_KEY, [])
            if isinstance(s, list) and len(s) == 2 and not _passing(_key(s[0]))]


def step(request: Request, top_level: set[str]) -> tuple[list | None, tuple[str, str] | None]:
    """The trail with this page as its last step (still to be labelled), and the step before it.
    Sign-in and "Confirm it's you" are passed through, not steps: (None, None), the trail unchanged."""
    url = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    here = _key(url)
    trail = _stored(request)
    if _passing(here):  # never a step: going back to it would only ask again, then return here (a loop)
        return None, None
    came_from = _same_site_referer(request)
    if here in top_level:
        trail = []
    elif came_from is not None and _passing(_key(came_from)):
        pass  # after "Confirm it's you": the trail goes on from the page that asked for it
    elif came_from is None:
        trail = []
    else:
        keys = [_key(u) for u, _ in trail]
        origin = _key(came_from)
        trail = trail[:len(keys) - keys[::-1].index(origin)] if origin in keys else []
    used = request.session.pop(USED_KEY, None)
    if used and came_from is not None and _key(came_from) == used and here != used:
        trail = [s for s in trail if _key(s[0]) != used]  # the Add form is used up: this page replaces it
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


def sent(request: Request) -> None:
    """Every POST: note an Add form being sent, so the page it leads to takes its place."""
    came_from = _same_site_referer(request)
    if came_from and _key(came_from).endswith("/new"):
        request.session[USED_KEY] = _key(came_from)


def came_from(request: Request) -> tuple[str, str] | None:
    """For an error page: the page whose link led here (url, its name if known), so it is not a dead end."""
    url = _same_site_referer(request)
    if not url or _passing(_key(url)) or _key(url) == _key(request.url.path):
        return None
    named = {_key(u): label for u, label in _stored(request) if label}
    return url, named.get(_key(url), "the page you were on")


def before(request: Request) -> tuple[str, str] | None:
    """For a POST: the step before the page the form is on (url, label), or None."""
    came_from = _same_site_referer(request)
    if came_from:
        trail = _stored(request)
        keys = [_key(u) for u, _ in trail]
        here = _key(came_from)
        if here in keys and keys.index(here) > 0 and trail[keys.index(here) - 1][1]:
            return tuple(trail[keys.index(here) - 1])
    return None


def origin(request: Request, default: str) -> str:
    """For a POST: the page before the one the form is on, or default."""
    step_before = before(request)
    return step_before[0] if step_before else default
