"""tools/site_check.py reads its list of pages from studio/docs/page-composer.md. The doc and the seeded templates must
agree, or the check would quietly test less than the site has."""

import sys
from pathlib import Path

from sqlalchemy import select

from app import models as m

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from site_check import contract_routes  # noqa: E402


def test_the_contract_lists_every_seeded_page_and_route(db):
    fixed, prefixes = contract_routes()
    seeded_fixed = db.execute(select(m.SitePage.path).join(m.CmsPageTemplate,
                                                           m.CmsPageTemplate.site_page_id == m.SitePage.id)).scalars()
    seeded_prefixes = db.execute(select(m.CmsPageTemplate.route_prefix)
                                 .where(m.CmsPageTemplate.route_prefix.is_not(None))).scalars()
    assert sorted(fixed) == sorted(seeded_fixed)
    assert sorted(prefixes) == sorted(seeded_prefixes)
