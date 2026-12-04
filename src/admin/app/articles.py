"""Articles and news: a separate area from classes.

Two kinds of article, which the admin sees as plain words:
- "Latest update": news from NatyaSutra itself. Can be linked to a class.
- "Media coverage": a piece published elsewhere. Needs a source name and, if known, a link.
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.content import STATUS_LABELS, VISIBILITY_LABELS, ValidationError, log_change, require_choice, require_text
from app.models import Account, Article, Collection, DimArticleType, DimSectionType, Item, ContentSection

ARTICLE_TYPES = {"latest_update": "Latest update", "media": "Media coverage"}


def list_articles(db: Session, q: str = "", status: str = "", limit: int = 200) -> list[tuple[Item, Article, str]]:
    stmt = (select(Item, Article, DimArticleType.code)
            .join(Article, Article.item_id == Item.id)
            .outerjoin(DimArticleType, DimArticleType.id == Article.article_type_id)
            .where(Item.kind == "article", Item.deleted_at.is_(None)))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if status in STATUS_LABELS:
        stmt = stmt.where(Item.status == status)
    return [(i, a, code) for i, a, code in db.execute(
        stmt.order_by(Item.updated_at.desc(), Item.id.desc()).limit(limit)).all()]


def get_article(db: Session, item_id: int) -> tuple[Item, Article]:
    item = db.get(Item, item_id)
    article = db.get(Article, item_id)
    if item is None or article is None or item.deleted_at is not None or item.kind != "article":
        raise LookupError("article")
    return item, article


def count_articles(db: Session) -> int:
    return db.execute(select(func.count()).select_from(Item).where(
        Item.kind == "article", Item.deleted_at.is_(None))).scalar_one()


def article_options(db: Session) -> dict:
    return {
        "types": ARTICLE_TYPES,
        "classes": list(db.execute(
            select(Item).join(Collection, Collection.item_id == Item.id)
            .where(Collection.kind == "programme", Item.deleted_at.is_(None))
            .order_by(Item.title)).scalars()),
    }


def _type_id(db: Session, code: str) -> int:
    return db.execute(select(DimArticleType.id).where(DimArticleType.code == code)).scalar_one()


def _body_html(text_value: str) -> str:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text_value.strip()) if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)


def _body_text(db: Session, item_id: int) -> str:
    section_type = db.execute(select(DimSectionType.id).where(DimSectionType.code == "description")).scalar()
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == section_type)).scalars().first()
    if section is None:
        return ""
    text_value = re.sub(r"</p>\s*<p>", "\n\n", section.html_text or "")
    text_value = re.sub(r"<br\s*/?>", "\n", text_value)
    return html.unescape(re.sub(r"<[^>]+>", "", text_value)).strip()


def _parse_date(value: str | None) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Please enter the date as day, month, year, for example 2026-03-14.")


def _parse_url(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValidationError("The link must start with https:// and point to a real page.")
    return value[:500]


def _validate(form: dict[str, str], db: Session) -> dict:
    title = require_text(form.get("title"), "Title", 255)
    short = require_text(form.get("short_description"), "Short summary", 500, required=False)
    body = require_text(form.get("body"), "Article text", 20000, required=False)
    status = require_choice(form.get("status"), STATUS_LABELS, "a status")
    visibility = require_choice(form.get("visibility"), VISIBILITY_LABELS, "who can see it")
    kind = require_choice(form.get("article_type"), ARTICLE_TYPES, "a type of article")
    source_name = require_text(form.get("source_name"), "Source name", 160, required=False)
    source_url = _parse_url(form.get("source_url"))
    if kind == "media" and not source_name:
        raise ValidationError("For media coverage, please say where it was published.")
    related = (form.get("related_class_id") or "").strip()
    related_id = int(related) if related.isdigit() else None
    return {
        "title": title, "short_description": short or None, "body": body, "status": status,
        "visibility": visibility, "article_type": kind, "source_name": source_name or None,
        "source_url": source_url, "published_on": _parse_date(form.get("published_on")),
        "related_item_id": related_id,
    }


def create_article(db: Session, actor: Account, form: dict[str, str]) -> Item:
    data = _validate(form, db)
    slug_base = re.sub(r"[^a-z0-9]+", "-", data["title"].lower()).strip("-") or "article"
    slug, n = slug_base, 2
    while db.execute(select(Item.id).where(Item.kind == "article", Item.slug == slug)).first():
        slug, n = f"{slug_base}-{n}", n + 1
    item = Item(kind="article", slug=slug, title=data["title"], short_description=data["short_description"],
                status=data["status"], visibility=data["visibility"], created_by=actor.id, updated_by=actor.id)
    db.add(item)
    db.flush()
    db.add(Article(item_id=item.id, article_type_id=_type_id(db, data["article_type"]),
                   source_name=data["source_name"], source_url=data["source_url"],
                   published_on=data["published_on"], related_item_id=data["related_item_id"]))
    if data["body"]:
        section_type = db.execute(select(DimSectionType.id).where(DimSectionType.code == "description")).scalar()
        db.add(ContentSection(item_id=item.id, section_type_id=section_type,
                              html_text=_body_html(data["body"]), display_order=0))
    db.flush()
    log_change(db, item, actor, {"title": (None, data["title"])}, action="create")
    db.commit()
    return item


def update_article(db: Session, item: Item, article: Article, actor: Account, form: dict[str, str]) -> dict:
    data = _validate(form, db)
    code_now = db.execute(select(DimArticleType.code).where(DimArticleType.id == article.article_type_id)).scalar()
    before = {
        "title": item.title, "short_description": item.short_description or "", "status": item.status,
        "visibility": item.visibility, "article_type": code_now, "source_name": article.source_name or "",
        "source_url": article.source_url or "", "published_on": article.published_on,
        "related_item_id": article.related_item_id, "body": _body_text(db, item.id),
    }
    item.title = data["title"]
    item.short_description = data["short_description"]
    item.status = data["status"]
    item.visibility = data["visibility"]
    article.article_type_id = _type_id(db, data["article_type"])
    article.source_name = data["source_name"]
    article.source_url = data["source_url"]
    article.published_on = data["published_on"]
    article.related_item_id = data["related_item_id"]

    section_type = db.execute(select(DimSectionType.id).where(DimSectionType.code == "description")).scalar()
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item.id, ContentSection.section_type_id == section_type)).scalars().first()
    if data["body"]:
        if section is None:
            db.add(ContentSection(item_id=item.id, section_type_id=section_type,
                                  html_text=_body_html(data["body"]), display_order=0))
        else:
            section.html_text = _body_html(data["body"])
    elif section is not None:
        db.delete(section)

    after = {
        "title": data["title"], "short_description": data["short_description"] or "", "status": data["status"],
        "visibility": data["visibility"], "article_type": data["article_type"],
        "source_name": data["source_name"] or "", "source_url": data["source_url"] or "",
        "published_on": data["published_on"], "related_item_id": data["related_item_id"],
        "body": data["body"],
    }
    changed = {k: (before[k], after[k]) for k in after if (before[k] or None) != (after[k] or None)}
    log_change(db, item, actor, changed)
    db.commit()
    return changed
