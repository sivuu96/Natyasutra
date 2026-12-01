"""NatyaSutra admin: a small, plain web app for the content team.

Sign-in is by email address and a 6-digit PIN sent to that address.
The pages are server-rendered HTML with large text and plain words, so the app works
without any technical knowledge. Every form is protected against cross-site requests.
"""

from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app import auth, content
from app.config import get_settings
from app.db import get_db
from app.models import Account, AccountRole, AdminAction, Contributor, Item
from app.security import csrf_matches, new_csrf_token

settings = get_settings()
settings.check()

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(
    status_label=content.label_for_status,
    kind_label=content.label_for_kind,
    STATUS_LABELS=content.STATUS_LABELS,
    VISIBILITY_LABELS=content.VISIBILITY_LABELS,
    KIND_LABELS=content.KIND_LABELS,
)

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


# ---------- helpers ----------

def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"message": message, "kind": kind})


def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = new_csrf_token()
    return request.session["csrf"]


def check_csrf(request: Request, token: str = Form("", alias="csrf_token")) -> None:
    if not csrf_matches(request.session.get("csrf"), token):
        raise HTTPException(status_code=400, detail="This form has expired. Please reload the page and try again.")


def current_admin(request: Request, db: Session = Depends(get_db)) -> Account:
    """Every request re-checks the account, so removing a role takes effect at once."""
    account_id = request.session.get("admin_id")
    if not account_id:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    account = db.get(Account, account_id)
    if account is None or account.status != "active" or not auth.is_admin(db, account):
        request.session.clear()
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    request.state.is_superadmin = db.execute(select(AccountRole.role).where(
        AccountRole.account_id == account.id, AccountRole.revoked_at.is_(None),
        AccountRole.role == "superadmin")).first() is not None
    return account


def superadmin_only(account: Account = Depends(current_admin), db: Session = Depends(get_db)) -> Account:
    role = db.execute(select(AccountRole.role).where(
        AccountRole.account_id == account.id, AccountRole.revoked_at.is_(None),
        AccountRole.role == "superadmin")).first()
    if role is None:
        raise HTTPException(status_code=403, detail="Only a superadmin can do this.")
    return account


def page(request: Request, name: str, **context):
    messages = request.session.pop("flash", [])
    return templates.TemplateResponse(request, name, {
        "messages": messages,
        "csrf": csrf_token(request),
        "me_is_superadmin": getattr(request.state, "is_superadmin", False),
        **context,
    })


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return redirect(exc.headers["Location"])
    return templates.TemplateResponse(request, "error.html", {
        "status": exc.status_code, "detail": exc.detail, "messages": [], "csrf": "",
    }, status_code=exc.status_code)


# ---------- sign in ----------

@app.get("/", response_class=HTMLResponse)
def home(request: Request, me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    counts = content.counts_by_status(db)
    return page(request, "dashboard.html", me=me, counts=counts,
                recent=content.recent_changes(db), total=sum(counts.values()))


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return page(request, "login.html", email=request.session.get("pending_email", ""))


@app.post("/login")
def login_send_pin(request: Request, email: str = Form(""), db: Session = Depends(get_db),
                   _: None = Depends(check_csrf)):
    email = auth.normalise_email(email)
    if not email or "@" not in email:
        flash(request, "Please enter the email address you sign in with.", "error")
        return redirect("/login")
    auth.request_pin(db, email, request.client.host if request.client else None,
                     request.headers.get("user-agent"))
    request.session["pending_email"] = email
    flash(request, "If that address can sign in, a 6-digit code is on its way. "
                   "Check your inbox. The code is valid for "
                   f"{settings.pin_ttl_minutes} minutes.")
    return redirect("/login/code")


@app.get("/login/code", response_class=HTMLResponse)
def login_code_form(request: Request):
    email = request.session.get("pending_email")
    if not email:
        return redirect("/login")
    return page(request, "pin.html", email=email)


@app.post("/login/code")
def login_check_pin(request: Request, pin: str = Form(""), db: Session = Depends(get_db),
                    _: None = Depends(check_csrf)):
    email = request.session.get("pending_email", "")
    account = auth.verify_pin(db, email, pin, request.client.host if request.client else None,
                              request.headers.get("user-agent"))
    if account is None:
        flash(request, "That code is not right, or it has expired. Check the code, "
                       "or go back and ask for a new one.", "error")
        return redirect("/login/code")
    request.session.clear()
    request.session["admin_id"] = account.id
    csrf_token(request)
    flash(request, "Welcome. You are signed in.")
    return redirect("/")


@app.post("/logout")
def logout(request: Request, _: None = Depends(check_csrf)):
    request.session.clear()
    return redirect("/login")


# ---------- content ----------

@app.get("/content", response_class=HTMLResponse)
def content_list(request: Request, q: str = "", status: str = "",
                 me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    items = content.list_items(db, q, status)
    return page(request, "content_list.html", me=me, items=items, q=q, status=status)


@app.get("/content/{item_id}", response_class=HTMLResponse)
def content_edit(request: Request, item_id: int, me: Account = Depends(current_admin),
                 db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if item is None or item.deleted_at is not None:
        raise HTTPException(status_code=404, detail="That item could not be found.")
    return page(request, "content_edit.html", me=me, item=item,
                history=[h for h in content.recent_changes(db, 50) if h[1].id == item.id][:10])


@app.post("/content/{item_id}")
def content_save(request: Request, item_id: int, title: str = Form(""),
                 short_description: str = Form(""), status: str = Form(""),
                 visibility: str = Form(""), me: Account = Depends(current_admin),
                 db: Session = Depends(get_db), _: None = Depends(check_csrf)):
    item = db.get(Item, item_id)
    if item is None or item.deleted_at is not None:
        raise HTTPException(status_code=404, detail="That item could not be found.")
    try:
        changed = content.update_item(db, item, me, {
            "title": title, "short_description": short_description,
            "status": status, "visibility": visibility,
        })
    except content.ValidationError as exc:
        flash(request, str(exc), "error")
        return redirect(f"/content/{item_id}")
    flash(request, "Saved." if changed else "Nothing has changed.")
    return redirect(f"/content/{item_id}")


# ---------- people ----------

@app.get("/people", response_class=HTMLResponse)
def people(request: Request, q: str = "", me: Account = Depends(current_admin),
           db: Session = Depends(get_db)):
    stmt = select(Contributor).order_by(Contributor.display_name)
    if q.strip():
        stmt = stmt.where(Contributor.display_name.like(f"%{q.strip()}%"))
    rows = list(db.execute(stmt.limit(200)).scalars())
    return page(request, "people.html", me=me, people=rows, q=q)


# ---------- admins (superadmin only) ----------

@app.get("/admins", response_class=HTMLResponse)
def admins(request: Request, me: Account = Depends(superadmin_only), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Account, AccountRole.role)
        .join(AccountRole, AccountRole.account_id == Account.id)
        .where(AccountRole.revoked_at.is_(None), AccountRole.role.in_(("admin", "superadmin")))
        .order_by(Account.email)
    ).all()
    return page(request, "admins.html", me=me, admins=rows)


@app.post("/admins")
def admins_add(request: Request, email: str = Form(""), me: Account = Depends(superadmin_only),
               db: Session = Depends(get_db), _: None = Depends(check_csrf)):
    email = auth.normalise_email(email)
    if "@" not in email:
        flash(request, "Please enter a valid email address.", "error")
        return redirect("/admins")
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None:
        account = Account(email=email, status="active")
        db.add(account)
        db.flush()
    else:
        account.status = "active"
    existing = db.execute(select(AccountRole).where(
        AccountRole.account_id == account.id, AccountRole.role == "admin")).scalar_one_or_none()
    if existing is None:
        db.add(AccountRole(account_id=account.id, role="admin", granted_by=me.id))
    else:
        existing.revoked_at = None
    db.add(AdminAction(actor_id=me.id, action="admin.add", target_type="account",
                       target_id=str(account.id), after_json={"email": email, "role": "admin"}))
    db.commit()
    flash(request, f"{email} can now sign in to the admin.")
    return redirect("/admins")


@app.post("/admins/{account_id}/remove")
def admins_remove(request: Request, account_id: int, me: Account = Depends(superadmin_only),
                  db: Session = Depends(get_db), _: None = Depends(check_csrf)):
    if account_id == me.id:
        flash(request, "You cannot remove your own access.", "error")
        return redirect("/admins")
    roles = list(db.execute(select(AccountRole).where(
        AccountRole.account_id == account_id, AccountRole.revoked_at.is_(None),
        AccountRole.role.in_(("admin", "superadmin")))).scalars())
    if not roles:
        flash(request, "That person is not an admin.", "error")
        return redirect("/admins")
    if any(r.role == "superadmin" for r in roles):
        remaining = db.execute(select(func.count()).select_from(AccountRole).where(
            AccountRole.role == "superadmin", AccountRole.revoked_at.is_(None))).scalar_one()
        if remaining <= 1:
            flash(request, "There must always be at least one superadmin.", "error")
            return redirect("/admins")
    now = datetime.utcnow()
    db.execute(update(AccountRole).where(AccountRole.account_id == account_id,
                                         AccountRole.revoked_at.is_(None))
               .values(revoked_at=now))
    db.add(AdminAction(actor_id=me.id, action="admin.remove", target_type="account",
                       target_id=str(account_id)))
    db.commit()
    flash(request, "Admin access removed.")
    return redirect("/admins")
