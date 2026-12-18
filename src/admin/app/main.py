"""NatyaSutra admin: a plain, server-rendered web app for the team.

Sign-in is by email address and a 6-digit PIN sent to that address. Sensitive changes (prices,
refunds, payouts, bank details, revenue rules, admin access) need a recent confirmation: a sign-in
or a fresh emailed code within the last few minutes (app/perms.py, app/web.py).

The pages live in app/routes/, grouped as in the sidebar. Shared helpers are in app/web.py.
"""

import secrets
import time
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app import auth, content, items, reports, trail
from app import catalogue as catalogue_svc
from app.config import get_settings
from app.db import get_db
from app.models import Account, AccountRole, Contributor, Order, Profile
from app.routes import (artforms, articles, classes, community, files, galleries, insights, item_tabs, layouts, media,
                        money, music_and_collections, pages, people, products, sales, settings as settings_routes)
from app.web import (
    HERE, FormData, can, csrf_token, current_admin, flash, page, posted, redirect, safe_next, stepup_fresh, templates,
)

settings = get_settings()
settings.check()

app = FastAPI(title="NatyaSutra admin", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="natya_admin",
    max_age=settings.session_hours * 3600,
    same_site="lax",
    https_only=settings.cookie_secure,
)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

# The catalogue's areas come first, in the order their routes were written in when they were one file.
for module in (item_tabs, classes, music_and_collections, galleries, products, articles, pages, media,
               artforms, people, sales, money, community, insights, layouts, settings_routes, files):
    app.include_router(module.router)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return redirect(exc.headers["Location"])
    return page(request, "error.html", status_code=exc.status_code, status=exc.status_code, detail=exc.detail,
                me=getattr(request.state, "me", None), came_from=trail.came_from(request))


def _client(request: Request) -> tuple[str | None, str | None]:
    return (request.client.host if request.client else None), request.headers.get("user-agent")


# ---------- home and search ----------

@app.get("/", response_class=HTMLResponse)
def home(request: Request, me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    perms = request.state.perms
    recent = content.recent_changes(db, limit=10) if "programme.view" in perms else []
    pillars = None
    if "programme.view" in perms:  # NatyaSutra is first Dance and Music (2026-12-07)
        areas = {a[0]: a[1] for a in request.state.class_areas}
        nouns = {a[0]: a[2] for a in request.state.class_areas}
        pillars = {"dance": reports.section_numbers(db, "dance") if "dance" in areas else None,
                   "music": reports.music_numbers(db),
                   "music_classes": reports.section_numbers(db, "music") if "music" in areas else None,
                   "others": [(code, label, reports.section_numbers(db, code), nouns[code]) for code, label in areas.items()
                              if code not in ("dance", "music")]}
    return page(request, "dashboard.html", me=me, todo=reports.todo(db, perms, me.id), pillars=pillars,
                month=reports.month_sales(db) if "report.view" in perms else None,
                recent=recent, recent_urls=items.item_urls(db, [i for _, i, _ in recent]))


@app.get("/search", response_class=HTMLResponse)
def search(request: Request, q: str = "", me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    q = q.strip()[:100]
    found: dict = {"classes": [], "items": [], "people": [], "customers": [], "orders": []}
    media = 0
    if len(q) >= 2:
        like = f"%{q}%"
        if can(request, "programme.view"):
            catalogue_found = catalogue_svc.search(db, q)
            found["classes"], found["items"], media = (catalogue_found["classes"], catalogue_found["others"],
                                                       catalogue_found["media"])
            found["people"] = list(db.execute(select(Contributor).where(Contributor.display_name.like(like),
                                                                         Contributor.merged_into_id.is_(None),
                                                                         Contributor.deleted_at.is_(None))
                                              .order_by(Contributor.display_name).limit(20)).scalars())
        if can(request, "customer.view"):
            customers = select(AccountRole.account_id).where(AccountRole.role == "customer")
            found["customers"] = [tuple(r) for r in db.execute(
                select(Account, Profile).outerjoin(Profile, Profile.account_id == Account.id)
                .where(Account.id.in_(customers), or_(Account.email.like(like), Profile.full_name.like(like),
                                                      Profile.phone.like(like)))
                .limit(20)).all()]
        if can(request, "transaction.view"):
            found["orders"] = list(db.execute(select(Order).where(Order.order_number.like(like))
                                              .order_by(Order.created_at.desc()).limit(20)).scalars())
    return page(request, "search.html", me=me, q=q, found=found, media=media,
                urls=items.item_urls(db, found["items"]), total=sum(len(v) for v in found.values()) + media)


# ---------- sign in ----------

@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return page(request, "login.html", email=request.session.get("pending_email", ""))


@app.post("/login")
def login_send_pin(request: Request, form: FormData = Depends(posted), db: Session = Depends(get_db)):
    email = auth.normalise_email(form.get("email") or "")
    if not email or "@" not in email:
        flash(request, "Please enter the email address you sign in with.", "error")
        return redirect("/login")
    request.session["pin_browser"] = secrets.token_urlsafe(16)
    auth.request_pin(db, email, *_client(request), browser_key=request.session["pin_browser"])
    request.session["pending_email"] = email
    flash(request, "If that address can sign in, a 6-digit code is on its way. "
                   f"Check your inbox. The code is valid for {settings.pin_ttl_minutes} minutes.")
    return redirect("/login/code")


@app.get("/login/code", response_class=HTMLResponse)
def login_code_form(request: Request):
    email = request.session.get("pending_email")
    if not email:
        return redirect("/login")
    return page(request, "pin.html", email=email)


@app.post("/login/code")
def login_check_pin(request: Request, form: FormData = Depends(posted), db: Session = Depends(get_db)):
    email = request.session.get("pending_email", "")
    account = auth.verify_pin(db, email, form.get("pin") or "", *_client(request),
                              browser_key=request.session.get("pin_browser"))
    if account is None:
        flash(request, "That code is not right, or it has expired. Check the code, "
                       "or go back and ask for a new one.", "error")
        return redirect("/login/code")
    request.session.clear()
    request.session["admin_id"] = account.id
    request.session["stepup_at"] = time.time()
    csrf_token(request)
    flash(request, "Welcome. You are signed in.")
    return redirect("/")


@app.post("/logout")
def logout(request: Request, form: FormData = Depends(posted)):
    request.session.clear()
    return redirect("/login")


# ---------- confirm it's you (step-up) ----------

@app.get("/confirm", response_class=HTMLResponse)
def confirm_form(request: Request, next: str = "/", me: Account = Depends(current_admin)):
    if stepup_fresh(request):  # already confirmed, e.g. the browser's Back button: go on to the page
        return redirect(safe_next(next))
    return page(request, "confirm.html", me=me, next=safe_next(next), sent=request.session.get("stepup_sent", False))


@app.post("/confirm/send")
def confirm_send(request: Request, form: FormData = Depends(posted), me: Account = Depends(current_admin),
                 db: Session = Depends(get_db)):
    request.session["pin_browser"] = secrets.token_urlsafe(16)
    auth.request_pin(db, me.email, *_client(request), browser_key=request.session["pin_browser"])
    request.session["stepup_sent"] = True
    flash(request, f"A 6-digit code is on its way to {me.email}.")
    return redirect("/confirm?next=" + quote(safe_next(form.get("next")), safe=""))


@app.post("/confirm")
def confirm_check(request: Request, form: FormData = Depends(posted), me: Account = Depends(current_admin),
                  db: Session = Depends(get_db)):
    target = safe_next(form.get("next"))
    account = auth.verify_pin(db, me.email, form.get("pin") or "", *_client(request),
                              browser_key=request.session.get("pin_browser"))
    if account is None or account.id != me.id:
        flash(request, "That code is not right, or it has expired. Send a new one and try again.", "error")
        return redirect("/confirm?next=" + quote(target, safe=""))
    request.session["stepup_at"] = time.time()
    request.session.pop("stepup_sent", None)
    flash(request, "Thank you, that is confirmed. Now do that again: anything you typed is filled in.", "again")
    return redirect(target)


__all__ = ["app", "templates"]
