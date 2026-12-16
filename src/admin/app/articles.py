"""Articles: two kinds, each with its own list, form and fields (review, 2026-12-13).

- Latest updates: NatyaSutra's own news, each a page on the site: a title, a short summary, the text,
  photos, videos (YouTube or Vimeo, shown after the text), and its own title and description for search
  engines.
- Media coverage: a piece published elsewhere, shown on the site as a card that links out, as on the old
  site, so it has no text of its own and no page: the headline, the newspaper or channel (picked from a
  list, dim_publication), the date it appeared, the link to it online, the clipping (a PDF) and a thumbnail.

Either kind can be linked to any number of artists, art forms and classes (cnt_article_link); it then also
shows on their pages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urlparse

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import items, richtext, uploads
from app.content import STATUS_LABELS, VISIBILITY_LABELS, ValidationError, log_change, require_choice, require_text
from app.models import (
    Account, Article, ArticleLink, Collection, ContentSection, Contributor, DimArticleType, DimCategory,
    DimSectionType, Item, Publication,
)

ARTICLE_TYPES = {"latest_update": "Latest update", "media": "Media coverage"}


@dataclass(frozen=True)
class Section:
    code: str      # dim_article_type.code
    path: str      # /articles/<path>
    heading: str
    noun: str      # "a latest update", for buttons and messages


SECTIONS = {
    "updates": Section("latest_update", "updates", "Latest updates", "latest update"),
    "media": Section("media", "media", "Media coverage", "piece of media coverage"),
}
BY_CODE = {s.code: s for s in SECTIONS.values()}
LINK_KINDS = {"artist": "Artist", "art_form": "Art form", "class": "Class"}


def section_of(db: Session, article: Article) -> Section:
    code = db.execute(select(DimArticleType.code).where(DimArticleType.id == article.article_type_id)).scalar()
    return BY_CODE.get(code, SECTIONS["updates"])


def _india_today() -> date:
    from app.publishing import india_now
    return india_now().date()


def list_query(section: Section, q: str = "", status: str = ""):
    stmt = (select(Item, Article, Publication.name).join(Article, Article.item_id == Item.id)
            .join(DimArticleType, DimArticleType.id == Article.article_type_id)
            .outerjoin(Publication, Publication.id == Article.publication_id)
            .where(Item.kind == "article", Item.deleted_at.is_(None), DimArticleType.code == section.code))
    if q.strip():
        stmt = stmt.where(Item.title.like(f"%{q.strip()}%"))
    if status in STATUS_LABELS:
        stmt = stmt.where(Item.status == status)
    if section.code == "media":  # newest coverage first, by the date it appeared
        return stmt.order_by(Article.published_on.is_(None), Article.published_on.desc(), Item.id.desc())
    return stmt.order_by(Item.published_from.is_(None), Item.published_from.desc(), Item.updated_at.desc(),
                         Item.id.desc())


def counts(db: Session) -> dict[str, int]:
    return dict(db.execute(select(DimArticleType.code, func.count()).join(
        Article, Article.article_type_id == DimArticleType.id).join(Item, Item.id == Article.item_id)
        .where(Item.deleted_at.is_(None)).group_by(DimArticleType.code)).all())


def get_article(db: Session, item_id: int) -> tuple[Item, Article]:
    item = db.get(Item, item_id)
    article = db.get(Article, item_id)
    if item is None or article is None or item.deleted_at is not None or item.kind != "article":
        raise LookupError("article")
    return item, article


def count_articles(db: Session) -> int:
    return db.execute(select(func.count()).select_from(Item).where(
        Item.kind == "article", Item.deleted_at.is_(None))).scalar_one()


def publications(db: Session) -> list[Publication]:
    return list(db.execute(select(Publication).where(Publication.is_active.is_(True))
                           .order_by(Publication.name)).scalars())


def link_options(db: Session) -> dict:
    """What an article can be linked to: artists, art forms (dance categories) and classes."""
    return {
        "artist": [(p.id, p.display_name) for p in db.execute(
            select(Contributor).where(Contributor.merged_into_id.is_(None), Contributor.deleted_at.is_(None),
                                      Contributor.is_in_house.is_(False))
            .order_by(Contributor.display_name)).scalars()],
        "art_form": [(c.id, c.label) for c in db.execute(
            select(DimCategory).where(DimCategory.domain == "dance", DimCategory.parent_id.is_not(None),
                                      DimCategory.is_active.is_(True)).order_by(DimCategory.label)).scalars()],
        "class": class_options(db),
    }


def class_options(db: Session) -> list[tuple[int, str]]:
    """Classes that are not removed, and live collections of classes (review, 2026-12-13: Intermediate
    Lessons, a bundle, and Gita Govinda, a collection, were missing), named as such, A to Z."""
    from app import publishing
    rows = db.execute(
        select(Item, Collection.kind).join(Collection, Collection.item_id == Item.id)
        .where(or_(and_(Collection.kind == "programme", Item.deleted_at.is_(None), Item.status != "archived"),
                   and_(Collection.kind == "collection", publishing.live_where())))).all()
    return sorted(((item.id, class_title(db, item, kind)) for item, kind in rows), key=lambda r: r[1].lower())


def class_title(db: Session, item: Item, kind: str | None = None) -> str:
    """A class's title; a collection's with "(bundle)" or "(collection)" after it."""
    from app import bundles
    if kind is None:
        kind = db.execute(select(Collection.kind).where(Collection.item_id == item.id)).scalar()
    if kind != "collection":
        return item.title
    return f"{item.title} ({'bundle' if bundles.is_bundle(db, item.id) else 'collection'})"


def links(db: Session, item_id: int) -> list[dict]:
    """The article's links, artists first, then art forms, then classes, each A to Z."""
    found = []
    for link in db.execute(select(ArticleLink).where(ArticleLink.article_item_id == item_id)).scalars():
        if link.contributor_id:
            person = db.get(Contributor, link.contributor_id)
            found.append({"id": link.id, "kind": "artist", "title": person.display_name,
                          "url": f"/people/{person.id}", "order": 0})
        elif link.category_id:
            found.append({"id": link.id, "kind": "art_form", "title": db.get(DimCategory, link.category_id).label,
                          "url": f"/art-forms/{link.category_id}", "order": 1})
        else:
            cls = db.get(Item, link.class_item_id)
            title = class_title(db, cls)
            found.append({"id": link.id, "kind": "class", "title": title,
                          "url": f"/collections/{cls.id}" if title != cls.title else f"/classes/{cls.id}",
                          "order": 2})
    return sorted(found, key=lambda f: (f["order"], f["title"].lower()))


def add_link(db: Session, item: Item, actor: Account, kind: str, target: str | None) -> None:
    kind = require_choice(kind, LINK_KINDS, "what to link it to")
    target_id = int(target) if (target or "").isdigit() else None
    if target_id is None or target_id not in {i for i, _ in link_options(db)[kind]}:
        raise ValidationError(f"Choose the {LINK_KINDS[kind].lower()} to link it to.")
    column = {"artist": ArticleLink.contributor_id, "art_form": ArticleLink.category_id,
              "class": ArticleLink.class_item_id}[kind]
    if db.execute(select(ArticleLink.id).where(ArticleLink.article_item_id == item.id, column == target_id)).first():
        raise ValidationError("It is already linked to that.")
    link = ArticleLink(article_item_id=item.id, **{column.key: target_id})
    db.add(link)
    db.flush()
    title = next(t for i, t in link_options(db)[kind] if i == target_id)
    log_change(db, item, actor, {"linked to": (None, f"{LINK_KINDS[kind]}: {title}")})
    db.commit()


def remove_link(db: Session, item: Item, actor: Account, link_id: str | None) -> None:
    link = db.get(ArticleLink, int(link_id)) if (link_id or "").isdigit() else None
    if link is None or link.article_item_id != item.id:
        raise ValidationError("That link is not on this article.")
    shown = next(f for f in links(db, item.id) if f["id"] == link.id)
    db.delete(link)
    log_change(db, item, actor, {"linked to": (f"{LINK_KINDS[shown['kind']]}: {shown['title']}", None)})
    db.commit()


def _type_id(db: Session, code: str) -> int:
    return db.execute(select(DimArticleType.id).where(DimArticleType.code == code)).scalar_one()


def _body_text(db: Session, item_id: int) -> str:
    """The article's text for its rich-text box."""
    section_type = db.execute(select(DimSectionType.id).where(DimSectionType.code == "description")).scalar()
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item_id, ContentSection.section_type_id == section_type)).scalars().first()
    return richtext.clean(section.html_text) if section else ""


def _set_body(db: Session, item: Item, body: str) -> None:
    section_type = db.execute(select(DimSectionType.id).where(DimSectionType.code == "description")).scalar()
    section = db.execute(select(ContentSection).where(
        ContentSection.item_id == item.id, ContentSection.section_type_id == section_type)).scalars().first()
    if body and section is None:
        db.add(ContentSection(item_id=item.id, section_type_id=section_type, html_text=body, display_order=0))
    elif body:
        section.html_text = body
    elif section is not None:
        db.delete(section)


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


def _publication(db: Session, form, actor: Account) -> Publication:
    """The newspaper or channel: one from the list, or a new one typed in (added to the list)."""
    new_name = re.sub(r"\s+", " ", (form.get("new_publication") or "")).strip()
    if new_name:
        if len(new_name) > 160:
            raise ValidationError("The newspaper's name is too long. Keep it under 160 characters.")
        same = db.execute(select(Publication).where(func.lower(Publication.name) == new_name.lower())).scalar()
        if same is not None:
            return same
        publication = Publication(name=new_name, is_active=True)
        db.add(publication)
        db.flush()
        return publication
    chosen = form.get("publication_id") or ""
    publication = db.get(Publication, int(chosen)) if chosen.isdigit() else None
    if publication is None:
        raise ValidationError("Choose the newspaper or channel it appeared in, or add a new one.")
    return publication


def _clipping(value: str | None, now: str | None) -> str | None:
    """The clipping field: kept as it is, a new upload (checked here), or emptied."""
    value = (value or "").strip()
    if not value:
        return None
    if value == now:
        return now
    if value.startswith(uploads.UPLOADED):
        return uploads.claim_document(value)
    raise ValidationError("Upload the clipping as a PDF from your computer.")


def _validate(db: Session, section: Section, form, actor: Account, article: Article | None = None) -> dict:
    data = {
        "title": require_text(form.get("title"), "Headline" if section.code == "media" else "Title", 255),
        "short_description": require_text(form.get("short_description"), "Short summary", 500, required=False)
        or None,
        "visibility": require_choice(form.get("visibility"), VISIBILITY_LABELS, "who can see it"),
    }
    if section.code == "media":
        appeared = _parse_date(form.get("published_on"))
        if appeared is None:
            raise ValidationError("Please give the date it appeared.")
        if appeared > _india_today():  # it has appeared already (review, 2026-12-16)
            raise ValidationError("The date it appeared can't be in the future.")
        data.update(publication=_publication(db, form, actor), published_on=appeared,
                    source_url=_parse_url(form.get("source_url")),
                    clipping_key=_clipping(form.get("clipping_key"), article.clipping_key if article else None))
    else:
        data.update(body=richtext.clean(require_text(form.get("body"), "Article text", 40000, required=False)),
                    meta_title=require_text(form.get("meta_title"), "Title for search engines", 255,
                                            required=False) or None,
                    meta_description=require_text(form.get("meta_description"), "Description for search engines",
                                                  500, required=False) or None,
                    tags=require_text(form.get("tags"), "Tags", 1000, required=False))
    return data


def create_article(db: Session, actor: Account, section: Section, form) -> Item:
    data = _validate(db, section, form, actor)
    slug_base = re.sub(r"[^a-z0-9]+", "-", data["title"].lower()).strip("-") or "article"
    slug, n = slug_base, 2
    while db.execute(select(Item.id).where(Item.kind == "article", Item.slug == slug)).first():
        slug, n = f"{slug_base}-{n}", n + 1
    item = Item(kind="article", slug=slug, title=data["title"], short_description=data["short_description"],
                status="draft", visibility=data["visibility"], created_by=actor.id, updated_by=actor.id,
                meta_title=data.get("meta_title"), meta_description=data.get("meta_description"))
    db.add(item)
    db.flush()
    article = Article(item_id=item.id, article_type_id=_type_id(db, section.code))
    db.add(article)
    if section.code == "media":
        article.publication_id, article.published_on = data["publication"].id, data["published_on"]
        article.source_url, article.clipping_key = data["source_url"], data["clipping_key"]
    else:
        _set_body(db, item, data["body"])
        items.set_tags(db, item, data["tags"])
    db.flush()
    log_change(db, item, actor, {"title": (None, data["title"])}, action="create")
    db.commit()
    return item


def _shown(db: Session, item: Item, article: Article, section: Section) -> dict:
    """The fields as the history shows them."""
    shown = {"title": item.title, "short_description": item.short_description or "", "visibility": item.visibility}
    if section.code == "media":
        publication = db.get(Publication, article.publication_id) if article.publication_id else None
        shown.update(publication=publication.name if publication else "", published_on=article.published_on,
                     source_url=article.source_url or "", clipping=article.clipping_key or "")
    else:
        shown.update(body=richtext.plain(_body_text(db, item.id)), meta_title=item.meta_title or "",
                     meta_description=item.meta_description or "")
    return shown


def update_article(db: Session, item: Item, article: Article, actor: Account, form) -> dict:
    section = section_of(db, article)
    data = _validate(db, section, form, actor, article)
    before = _shown(db, item, article, section)
    item.title, item.short_description, item.visibility = data["title"], data["short_description"], data["visibility"]
    if section.code == "media":
        article.publication_id, article.published_on = data["publication"].id, data["published_on"]
        article.source_url, article.clipping_key = data["source_url"], data["clipping_key"]
    else:
        item.meta_title, item.meta_description = data["meta_title"], data["meta_description"]
        _set_body(db, item, data["body"])
    db.flush()
    after = _shown(db, item, article, section)
    changed = {k: (before[k], after[k]) for k in after if (before[k] or None) != (after[k] or None)}
    if section.code != "media":
        tag_change = items.set_tags(db, item, data["tags"])
        if tag_change:
            changed["tags"] = tag_change
    log_change(db, item, actor, changed)
    db.commit()
    return changed


# ---------- a latest update's videos ----------
# YouTube or Vimeo links (cnt_item_media role 'video'), in order, shown after the text. Each video
# follows the update: live with it when it is live.

def videos(db: Session, item_id: int):
    return items.linked_media(db, item_id, "video")


def add_video(db: Session, item: Item, actor: Account, title: str | None, url: str | None) -> Item:
    from app.catalogue import VIMEO, YOUTUBE
    url = (url or "").strip()
    if YOUTUBE.match(url):
        source = "youtube"
    elif VIMEO.match(url):
        source = "vimeo"
    else:
        raise ValidationError("Give a YouTube or Vimeo link (https://www.youtube.com/... or https://vimeo.com/...).")
    video = items.new_media_for(db, item, actor, (title or "").strip()[:255] or item.title, "video", source, url)
    items.link_media(db, item, video.id, "video")
    log_change(db, item, actor, {"videos": (None, video.title)})
    db.commit()
    return video


def remove_video(db: Session, item: Item, actor: Account, video_id: int) -> None:
    items.unlink_media(db, item, actor, video_id, "video", "That video is not on this article.", "videos")


def move_video(db: Session, item: Item, actor: Account, video_id: int, direction: str) -> None:
    items.move_media(db, item, actor, video_id, "video", direction, "That video is not on this article.",
                     "video order")
