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

from app import articles as articles_svc
from app import auth, content
from app import classes as classes_svc
from app.content import ValidationError
from app.config import get_settings
from app.db import get_db
from app.models import Account, AccountRole, AdminAction, Contributor, DimArticleType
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
    price_text=classes_svc.price_text,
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
    return page(request, "dashboard.html", me=me,
                class_total=classes_svc.count_classes(db),
                needs_attention=len(classes_svc.list_classes(db, attention_only=True)),
                article_total=articles_svc.count_articles(db),
                recent=content.recent_changes(db))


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


# ---------- classes ----------

TABS = ("details", "videos", "pricing", "history")


def _class_redirect(item_id: int, tab: str = "details") -> RedirectResponse:
    return redirect(f"/classes/{item_id}?tab={tab if tab in TABS else 'details'}")


@app.get("/content")
def content_redirect():
    return redirect("/classes")


@app.get("/classes", response_class=HTMLResponse)
def classes_list(request: Request, q: str = "", status: str = "", attention: str = "",
                 me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    rows = classes_svc.list_classes(db, q, status, attention_only=attention == "1")
    needs_attention = len(classes_svc.list_classes(db, attention_only=True))
    return page(request, "classes_list.html", me=me, rows=rows, q=q, status=status,
                attention=attention == "1", needs_attention=needs_attention)


@app.get("/classes/new", response_class=HTMLResponse)
def class_new_form(request: Request, me: Account = Depends(current_admin)):
    return page(request, "class_new.html", me=me)


@app.post("/classes/new")
def class_new(request: Request, title: str = Form(""), me: Account = Depends(current_admin),
              db: Session = Depends(get_db), _: None = Depends(check_csrf)):
    try:
        item = classes_svc.create_class(db, me, title)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/classes/new")
    flash(request, "The class has been created as Not ready. Add its details and videos next.")
    return _class_redirect(item.id)


@app.get("/classes/{item_id}", response_class=HTMLResponse)
def class_detail(request: Request, item_id: int, tab: str = "details", q: str = "",
                 me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    try:
        detail = classes_svc.class_detail(db, item_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="That class could not be found.")
    tab = tab if tab in TABS else "details"
    extra = {}
    if tab == "videos":
        extra["addable"] = classes_svc.addable_videos(db, item_id, q)
        extra["video_q"] = q
    if tab == "history":
        extra["history"] = content.recent_changes(db, limit=30, item_id=item_id)
    return page(request, "class_detail.html", me=me, tab=tab, **detail, **extra)


def _class_action(request: Request, db: Session, item_id: int, tab: str, fn) -> RedirectResponse:
    try:
        item = classes_svc.get_class(db, item_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="That class could not be found.")
    try:
        fn(item)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return _class_redirect(item_id, tab)


@app.post("/classes/{item_id}/details")
def class_save_details(request: Request, item_id: int, title: str = Form(""),
                       short_description: str = Form(""), description: str = Form(""),
                       status: str = Form(""), visibility: str = Form(""), level_id: str = Form(""),
                       category_id: str = Form(""), teacher_id: str = Form(""),
                       me: Account = Depends(current_admin), db: Session = Depends(get_db),
                       _: None = Depends(check_csrf)):
    form = {"title": title, "short_description": short_description, "description": description,
            "status": status, "visibility": visibility, "level_id": level_id,
            "category_id": category_id, "teacher_id": teacher_id}
    return _class_action(request, db, item_id, "details",
                         lambda item: (classes_svc.update_details(db, item, me, form),
                                       flash(request, "Saved.")))


@app.post("/classes/{item_id}/videos/add")
def class_add_video(request: Request, item_id: int, video_id: str = Form(""),
                    me: Account = Depends(current_admin), db: Session = Depends(get_db),
                    _: None = Depends(check_csrf)):
    if not video_id.isdigit():
        flash(request, "Please choose a video from the list.", "error")
        return _class_redirect(item_id, "videos")
    return _class_action(request, db, item_id, "videos",
                         lambda item: (classes_svc.add_video(db, item, int(video_id), me),
                                       flash(request, "Video added.")))


@app.post("/classes/{item_id}/videos/{video_id}/move")
def class_move_video(request: Request, item_id: int, video_id: int, direction: str = Form(""),
                     me: Account = Depends(current_admin), db: Session = Depends(get_db),
                     _: None = Depends(check_csrf)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: classes_svc.move_video(db, item, video_id, direction, me))


@app.post("/classes/{item_id}/videos/{video_id}/preview")
def class_toggle_preview(request: Request, item_id: int, video_id: int,
                         me: Account = Depends(current_admin), db: Session = Depends(get_db),
                         _: None = Depends(check_csrf)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: classes_svc.toggle_preview(db, item, video_id, me))


@app.post("/classes/{item_id}/videos/{video_id}/remove")
def class_remove_video(request: Request, item_id: int, video_id: int,
                       me: Account = Depends(current_admin), db: Session = Depends(get_db),
                       _: None = Depends(check_csrf)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: (classes_svc.remove_video(db, item, video_id, me),
                                       flash(request, "Video removed from this class. The video itself is kept.")))


@app.post("/classes/{item_id}/videos/{video_id}/rename")
def class_rename_video(request: Request, item_id: int, video_id: int, title: str = Form(""),
                       me: Account = Depends(current_admin), db: Session = Depends(get_db),
                       _: None = Depends(check_csrf)):
    return _class_action(request, db, item_id, "videos",
                         lambda item: (classes_svc.rename_video(db, item, video_id, title, me),
                                       flash(request, "Video title saved.")))


@app.post("/classes/{item_id}/trailer")
def class_set_trailer(request: Request, item_id: int, video_id: str = Form(""),
                      me: Account = Depends(current_admin), db: Session = Depends(get_db),
                      _: None = Depends(check_csrf)):
    target = int(video_id) if video_id.isdigit() else None
    return _class_action(request, db, item_id, "videos",
                         lambda item: (classes_svc.set_trailer(db, item, target, me),
                                       flash(request, "Trailer saved." if target else "Trailer removed.")))


@app.post("/classes/{item_id}/pricing")
def class_set_price(request: Request, item_id: int, access: str = Form(""), price: str = Form(""),
                    period_value: str = Form(""), period_unit: str = Form(""),
                    renewal_price: str = Form(""), renew_before: str = Form(""),
                    me: Account = Depends(superadmin_only), db: Session = Depends(get_db),
                    _: None = Depends(check_csrf)):
    form = {"access": access, "price": price, "period_value": period_value, "period_unit": period_unit,
            "renewal_price": renewal_price, "renew_before": renew_before}
    return _class_action(request, db, item_id, "pricing",
                         lambda item: (classes_svc.set_price(db, item, me, form),
                                       flash(request, "Price saved. The old price is kept in the history.")))


# ---------- articles and news ----------

@app.get("/articles", response_class=HTMLResponse)
def articles_list(request: Request, q: str = "", status: str = "", me: Account = Depends(current_admin),
                  db: Session = Depends(get_db)):
    rows = articles_svc.list_articles(db, q, status)
    return page(request, "articles_list.html", me=me, rows=rows, q=q, status=status,
                types=articles_svc.ARTICLE_TYPES)


@app.get("/articles/new", response_class=HTMLResponse)
def article_new_form(request: Request, me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    return page(request, "article_edit.html", me=me, item=None, article=None, body="",
                options=articles_svc.article_options(db), history=[])


@app.post("/articles/new")
def article_new(request: Request, me: Account = Depends(current_admin), db: Session = Depends(get_db),
                title: str = Form(""), short_description: str = Form(""), body: str = Form(""),
                status: str = Form("draft"), visibility: str = Form("public"),
                article_type: str = Form(""), source_name: str = Form(""), source_url: str = Form(""),
                published_on: str = Form(""), related_class_id: str = Form(""),
                _: None = Depends(check_csrf)):
    form = {"title": title, "short_description": short_description, "body": body, "status": status,
            "visibility": visibility, "article_type": article_type, "source_name": source_name,
            "source_url": source_url, "published_on": published_on, "related_class_id": related_class_id}
    try:
        item = articles_svc.create_article(db, me, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect("/articles/new")
    flash(request, "Article saved.")
    return redirect(f"/articles/{item.id}")


@app.get("/articles/{item_id}", response_class=HTMLResponse)
def article_edit_form(request: Request, item_id: int, me: Account = Depends(current_admin),
                      db: Session = Depends(get_db)):
    try:
        item, article = articles_svc.get_article(db, item_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="That article could not be found.")
    type_code = db.execute(select(DimArticleType.code).where(
        DimArticleType.id == article.article_type_id)).scalar()
    return page(request, "article_edit.html", me=me, item=item, article=article, article_type_code=type_code,
                body=articles_svc._body_text(db, item.id), options=articles_svc.article_options(db),
                history=content.recent_changes(db, limit=20, item_id=item.id))


@app.post("/articles/{item_id}")
def article_save(request: Request, item_id: int, me: Account = Depends(current_admin),
                 db: Session = Depends(get_db), title: str = Form(""), short_description: str = Form(""),
                 body: str = Form(""), status: str = Form(""), visibility: str = Form(""),
                 article_type: str = Form(""), source_name: str = Form(""), source_url: str = Form(""),
                 published_on: str = Form(""), related_class_id: str = Form(""),
                 _: None = Depends(check_csrf)):
    try:
        item, article = articles_svc.get_article(db, item_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="That article could not be found.")
    form = {"title": title, "short_description": short_description, "body": body, "status": status,
            "visibility": visibility, "article_type": article_type, "source_name": source_name,
            "source_url": source_url, "published_on": published_on, "related_class_id": related_class_id}
    try:
        changed = articles_svc.update_article(db, item, article, me, form)
    except ValidationError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/articles/{item_id}")
    flash(request, "Saved." if changed else "Nothing has changed.")
    return redirect(f"/articles/{item_id}")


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
