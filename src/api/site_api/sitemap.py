"""Every page the public site has, for the website's sitemap.xml (GET /api/sitemap).

The same rules as the composer, so the sitemap never lists a page that would be "not found":

* fixed pages (cnt_site_page) whose template is active, except those not worth indexing (search results);
* live items of every subject that has an active route (cms_page_template.subject and route_prefix);
* live gurus, at the address the composer makes for them (/gurus/{id}-{name});
* active mudra groups.

Paths only: the website knows its own address and makes them absolute.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CmsPageTemplate, Contributor, ContributorProfile, DimMudraGroup, Item, SitePage
from site_api import content
from site_api.contract import SitemapEntry, SitemapResponse

NOT_LISTED = {"search"}   # templates whose pages are not for search engines


def _day(value: datetime | None):
    return value.date() if value else None


def build(db: Session, now: datetime) -> SitemapResponse:
    ctx = content.Ctx.open(db, now, "")
    pages: list[SitemapEntry] = []

    fixed = db.execute(select(SitePage.path, SitePage.updated_at, CmsPageTemplate.code)
                       .join(CmsPageTemplate, CmsPageTemplate.site_page_id == SitePage.id)
                       .where(CmsPageTemplate.is_active.is_(True))
                       .order_by(SitePage.sort_order, SitePage.path)).all()
    pages += [SitemapEntry(path=path, updated_on=_day(updated)) for path, updated, code in fixed
              if code not in NOT_LISTED]

    for subject in sorted(s for s in ctx.routes if s in content.ITEM_SUBJECTS):
        ids = content.item_base(subject, now).subquery()
        rows = db.execute(select(Item.slug, Item.updated_at).where(Item.id.in_(select(ids.c.id)))
                          .order_by(Item.slug)).all()
        pages += [SitemapEntry(path=ctx.url(subject, slug), subject=subject, updated_on=_day(updated))
                  for slug, updated in rows if slug]

    if "guru" in ctx.routes:
        rows = db.execute(select(Contributor.id, Contributor.display_name, ContributorProfile.updated_at)
                          .outerjoin(ContributorProfile, ContributorProfile.contributor_id == Contributor.id)
                          .where(content.live_guru(now)).order_by(Contributor.id)).all()
        pages += [SitemapEntry(path=ctx.guru_url(cid, name), subject="guru", updated_on=_day(updated))
                  for cid, name, updated in rows]

    if "mudra_group" in ctx.routes:
        codes = db.execute(select(DimMudraGroup.code).where(DimMudraGroup.is_active.is_(True))
                           .order_by(DimMudraGroup.sort_order, DimMudraGroup.code)).scalars()
        pages += [SitemapEntry(path=ctx.url("mudra_group", code), subject="mudra_group") for code in codes]

    return SitemapResponse(pages=pages)
