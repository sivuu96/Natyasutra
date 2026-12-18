"""What every page shares: templates, messages, CSRF, the signed-in admin, permission checks,
paging and the audit log."""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import auth, content, fmt, perms, publishing, trail, uploads
from app import classes as classes_svc
from app.db import get_db
from app.forms import as_text
from app.items import section_text, text_from_html as items_text_from_html
from app.models import Account, AdminAction
from app.security import csrf_matches, new_csrf_token

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
# A missing value prints nothing, not the word "None". Set before any template is compiled.
templates.env.finalize = lambda value: "" if value is None else value


def _static_url(name: str) -> str:
    """/static/<name>?v=<content hash>. nginx lets browsers keep static files for a week, so the
    hash in the URL is what makes a browser fetch a changed stylesheet after a deploy."""
    digest = hashlib.sha256((HERE / "static" / name).read_bytes()).hexdigest()[:10]
    return f"/static/{name}?v={digest}"


templates.env.globals["admin_css"] = _static_url("admin.css")
templates.env.globals["admin_js"] = _static_url("admin.js")
templates.env.globals.update(
    pub_state=lambda item: publishing.state(item.status, item.published_from, item.published_to),
    PUBLISH_LABELS=publishing.STATE_LABELS,
    status_label=content.label_for_status,
    kind_label=content.label_for_kind,
    STATUS_LABELS=content.STATUS_LABELS,
    VISIBILITY_LABELS=content.VISIBILITY_LABELS,
    KIND_LABELS=content.KIND_LABELS,
    price_text=classes_svc.price_text,
    FORMAT_LABELS=classes_svc.FORMAT_LABELS,
    MODE_LABELS=classes_svc.MODE_LABELS,
    WHEN_LABELS=classes_svc.WHEN_LABELS,
    as_text=as_text,
    uploads_on=uploads.enabled,
    india_today=lambda: publishing.india_now().date(),  # the latest day a "this happened on" date can be
    picture_view=uploads.view_url,
    text_from_html=items_text_from_html,
    section_text=section_text,
    TAB_LABELS={
        "details": "Details", "videos": "Videos", "audio": "Audio", "members": "Contents", "pricing": "Pricing", "images": "Images",
        "people": "People", "categories": "Categories", "more": "More", "sales": "Sales", "reviews": "Reviews",
        "history": "History", "profile": "Profile", "biography": "Biography and links", "forms": "Art forms",
        "work": "Credited on", "bank": "Bank", "login": "Site login", "orders": "Orders", "access": "Access",
        "activity": "Reviews and feedback", "signins": "Sign-ins",
    },
    **fmt.GLOBALS,
)
templates.env.filters.update(fmt.FILTERS)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"message": message, "kind": kind})


def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = new_csrf_token()
    return request.session["csrf"]


class FormData(dict):
    """The posted form: .get for single values, .getlist for checkboxes."""

    def __init__(self, multi):
        super().__init__({k: multi.get(k) for k in multi.keys()})
        self._multi = multi

    def getlist(self, key: str) -> list[str]:
        return [v for v in self._multi.getlist(key) if isinstance(v, str)]


async def posted(request: Request) -> FormData:
    """Reads the form and checks its CSRF token. Use as a dependency on every POST."""
    form = await request.form()
    if not csrf_matches(request.session.get("csrf"), form.get("csrf_token")):
        raise HTTPException(status_code=400, detail="This form has expired. Please reload the page and try again.")
    request.state.then_back = form.get("then") == "back"  # "Save and go back" (run)
    trail.sent(request)
    return FormData(form)


def _signed_in(request: Request, db: Session) -> Account:
    account_id = request.session.get("admin_id")
    if not account_id:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    account = db.get(Account, account_id)
    roles = perms.active_roles(db, account.id) if account is not None else set()
    if account is None or account.status != "active" or not roles & set(auth.ADMIN_ROLES):
        request.session.clear()
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    request.state.me = account
    request.state.is_superadmin = "superadmin" in roles
    request.state.perms = perms.effective_permissions(db, account.id, request.state.is_superadmin)
    request.state.class_areas = perms.class_areas(db)
    return account


def current_admin(request: Request, db: Session = Depends(get_db)) -> Account:
    """Every request re-checks the account, so removing a role takes effect at once."""
    return _signed_in(request, db)


def stepup_fresh(request: Request) -> bool:
    confirmed = request.session.get("stepup_at", 0)
    return time.time() - confirmed < perms.STEPUP_MINUTES * 60


def _back_path(request: Request) -> str:
    referer = request.headers.get("referer", "")
    parsed = urlparse(referer)
    if parsed.netloc and parsed.netloc != request.url.netloc:
        return "/"
    path = parsed.path or "/"
    return safe_next(path + (f"?{parsed.query}" if parsed.query else ""))


def require(permission: str):
    """A dependency: the signed-in admin must hold this permission. Sensitive permissions also need
    a recent confirmation for any change (POST)."""

    def dependency(request: Request, db: Session = Depends(get_db)) -> Account:
        account = _signed_in(request, db)
        demand(request, permission)
        return account

    return dependency


def demand(request: Request, permission: str) -> None:
    """The checks require() makes, for use inside a route when only part of a form needs the permission
    (for example, a sale recorded as free needs order.mark_paid). Call it before changing anything."""
    if permission not in request.state.perms:
        raise HTTPException(status_code=403, detail=f"You don't have permission for this: "
                            f"{perms.PERMISSIONS.get(permission, (permission,))[0].lower()}. "
                            "Ask a superadmin if you need it.")
    if permission in perms.SENSITIVE and request.method == "POST" and not stepup_fresh(request):
        flash(request, "For safety, please confirm it's you, then do that again.", "error")
        raise HTTPException(status_code=303, headers={
            "Location": "/confirm?next=" + quote(_back_path(request), safe="")})


def can(request: Request, permission: str) -> bool:
    return permission in getattr(request.state, "perms", set())


def safe_next(url: str | None, default: str = "/") -> str:
    """Only a path on this site, never another host."""
    url = (url or "").strip()
    if not url.startswith("/") or url.startswith("//") or "\\" in url:
        return default
    return url


def nav_current(nav, path: str) -> str | None:
    """The sidebar link for this page: the one whose address is the longest start of it.

    /site/pages lights up "Site SEO" only, not also "Page blocks" (/site)."""
    best = None
    for link in perms.nav_paths(nav):
        if path == link or (link != "/" and path.startswith(link + "/")):
            if best is None or len(link) > len(best):
                best = link
    return best


def page(request: Request, name: str, status_code: int = 200, **context):
    messages = request.session.pop("flash", [])
    user_perms = getattr(request.state, "perms", set())
    nav = perms.visible_nav(user_perms, getattr(request.state, "class_areas", [])) if user_perms else []
    steps, back_to = None, None
    if nav and request.method == "GET" and status_code == 200:
        steps, back_to = trail.step(request, perms.nav_paths(nav))
    elif nav and status_code == 200:  # a form shown again with a mistake keeps its back link
        back_to = trail.before(request)
    response = templates.TemplateResponse(request, name, {
        "messages": messages,
        "csrf": csrf_token(request),
        "me_is_superadmin": getattr(request.state, "is_superadmin", False),
        "perms": user_perms,
        "nav": nav,
        "nav_current": context.get("nav_here") or nav_current(nav, request.url.path),
        "main_groups": perms.main_groups(nav),
        "current_path": request.url.path,
        "back_to": back_to,
        **context,
    }, status_code=status_code)
    if steps is not None:
        trail.remember(request, steps, response.body.decode("utf-8", "replace"))
    return response


@dataclass
class Page:
    rows: list
    total: int
    page: int
    per_page: int

    @property
    def pages(self) -> int:
        return max(1, math.ceil(self.total / self.per_page))

    @property
    def first(self) -> int:
        return 0 if self.total == 0 else (self.page - 1) * self.per_page + 1

    @property
    def last(self) -> int:
        return min(self.total, self.page * self.per_page)


def paginate(db: Session, stmt, page_no: int | str | None, per_page: int = 50, scalars: bool = True) -> Page:
    try:
        number = max(1, int(page_no or 1))
    except (TypeError, ValueError):
        number = 1
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    result = db.execute(stmt.limit(per_page).offset((number - 1) * per_page))
    rows = list(result.scalars()) if scalars else list(result.all())
    return Page(rows=rows, total=total, page=number, per_page=per_page)


def audit(db: Session, actor: Account, action: str, target_type: str | None = None, target_id=None,
          before: dict | None = None, after: dict | None = None) -> None:
    """Record an admin action. Values are made JSON-safe. The caller commits."""
    db.add(AdminAction(actor_id=actor.id, action=action, target_type=target_type,
                       target_id=str(target_id) if target_id is not None else None,
                       before_json=_jsonable(before), after_json=_jsonable(after)))


def _jsonable(data: dict | None):
    if data is None:
        return None
    return {k: _json_value(v) for k, v in data.items()}


def _json_value(value):
    """Nested rules (a slot fill's config) stay JSON, not their Python text."""
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    return content._jsonable(value)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"That {what} could not be found.")


def run(request: Request, db: Session, back: str, action, ok: str | None = None):
    """Do an action and go back. A ValidationError becomes a red message, and nothing is saved.
    Sent by the page's own script (header X-Natya-Fetch, such as a drag to put a list in order), it
    answers with a short JSON note instead, so the page changes without reloading."""
    from fastapi.responses import JSONResponse
    from app.content import ValidationError
    quiet = request.headers.get("x-natya-fetch") == "1"
    try:
        result = action()
    except ValidationError as exc:
        db.rollback()
        if quiet:
            return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
        flash(request, str(exc), "error")
        return redirect(back)
    if callable(ok):
        ok = ok(result)
    if quiet:
        return JSONResponse({"ok": True, "message": ok or ""})
    if ok:
        flash(request, ok)
    if getattr(request.state, "then_back", False):
        return redirect(trail.origin(request, back))
    return redirect(back)


def go_back(request: Request, default: str) -> str:
    """Where to go after something is deleted: the page it was opened from, or default."""
    return trail.origin(request, default)


def int_or_none(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None
