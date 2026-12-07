"""Site pages: the search-engine title and description, and the share picture, of the pages of the site
that are not one class, album, article, person or other item: Home, Dance classes, Workshops, Free,
Music, Gurus, Shop, Latest, About us, Contact us (cnt_site_page, 2026-12-07). Each item and person keeps
its own on its own page in the admin.

A page is found by its address on the public site (path, such as /gurus). The first addresses were
chosen before the public site was built, so the team can change them, and add pages, here.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.content import ValidationError
from app.forms import Field, parse
from app.models import Account, SitePage
from app.web import audit

FIELDS = [
    Field("name", "Name", required=True, max=120),
    Field("path", "Address on the site", required=True, max=190),
    Field("meta_title", "Title for search engines", max=255),
    Field("meta_description", "Description for search engines", "textarea", max=500),
    Field("share_image_key", "Share picture", max=500),
    Field("sort_order", "Order in the list", "int", min=0, max=9999),
]
PATH = re.compile(r"^/[a-z0-9\-_/.]*$")


def pages(db: Session) -> list[SitePage]:
    return list(db.execute(select(SitePage).order_by(SitePage.sort_order, SitePage.name)).scalars())


def get(db: Session, page_id: int) -> SitePage:
    page = db.get(SitePage, page_id)
    if page is None:
        raise LookupError(page_id)
    return page


def _path(raw: str) -> str:
    path = (raw or "").strip().lower()
    if not path.startswith("/"):
        path = "/" + path
    path = re.sub(r"/{2,}", "/", path)
    if len(path) > 1:
        path = path.rstrip("/")
    if not PATH.match(path):
        raise ValidationError("The address can have only small letters, numbers, - and /, and starts with /, "
                              "for example /gurus.")
    return path


def save(db: Session, actor: Account, page: SitePage | None, form) -> tuple[SitePage, dict]:
    """Add a page (page None) or change one."""
    data = parse(FIELDS, form)
    data["path"] = _path(data["path"])
    clash = db.execute(select(SitePage.id).where(SitePage.path == data["path"],
                                                 SitePage.id != (page.id if page else 0))).first()
    if clash:
        raise ValidationError("Another page already has that address.")
    share = data["share_image_key"]
    if share and not share.startswith(("https://", "http://")):
        raise ValidationError("The share picture must be a link starting with https://.")
    for key in ("meta_title", "meta_description", "share_image_key"):
        data[key] = data[key] or None
    data["sort_order"] = data["sort_order"] or 0
    if page is None:
        page = SitePage(**data, updated_by=actor.id)
        db.add(page)
        db.flush()
        audit(db, actor, "site_page.create", "cnt_site_page", page.id, after={"name": page.name, "path": page.path})
        db.commit()
        return page, {"name": (None, page.name)}
    changed = {k: (getattr(page, k), v) for k, v in data.items() if getattr(page, k) != v}
    for key, (_, value) in changed.items():
        setattr(page, key, value)
    if changed:
        page.updated_by = actor.id
        audit(db, actor, "site_page.update", "cnt_site_page", page.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()
    return page, changed


def delete(db: Session, actor: Account, page: SitePage) -> None:
    audit(db, actor, "site_page.delete", "cnt_site_page", page.id, before={"name": page.name, "path": page.path})
    db.delete(page)
    db.commit()
