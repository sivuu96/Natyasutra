# Site API

The public site's read API: `GET /api/compose?path=…` returns a page as zones, blocks and filled slots, for the
website to render, and `GET /api/sitemap` lists every page for the website's `sitemap.xml`. The contract is
`studio/docs/page-composer.md`. Its JSON Schemas are `contract/compose.schema.json` and `contract/sitemap.schema.json`.

It reads the same MySQL database as the admin and imports the admin's models and fill rules (`src/admin/app`), so
the package is called `site_api`, not `app`.

## Run

```sh
cd src/api
pip install -r requirements.txt
SITE_API_DATABASE_URL='mysql+pymysql://natya_readonly:…@127.0.0.1:3306/natyasutra?charset=utf8mb4' \
  PYTHONPATH=.:../admin uvicorn site_api.main:app --port 8100
```

Open `http://127.0.0.1:8100/api/docs`. The API only reads, so it connects as `natya_readonly`, the user with `SELECT`
alone from `src/infra/ec2/README.md`. CI composes every page on MySQL as that user.

Without a database, `PYTHONPATH=.:../admin:../db python tools/demo_api.py` serves a small demo site
(`tests/demo_site.py`) from memory, for running the website (`src/web`). Its pictures are placeholders it draws
itself, at `/demo-media/{key}`.

To check the whole site, run `python tools/site_check.py --api http://127.0.0.1:8100 --web http://127.0.0.1:3000`
(standard library only, so it can run against any deployment). It checks every page that `studio/docs/page-composer.md`
and the sitemap list: each one composes and renders with one h1 and its canonical link, redirects and 404s
behave, `sitemap.xml` and `robots.txt` are right, and the pictures load. CI's `site` job runs it against the demo
and the built website.

| Setting | Default | |
|---|---|---|
| `SITE_API_DATABASE_URL` | a local MySQL `natyasutra` | SQLAlchemy URL |
| `SITE_API_MEDIA_BASE_URL` | `https://media.natyasutra.com` | Where stored pictures are served from |
| `SITE_API_CORS_ORIGINS` | `[]` | JSON list of website origins allowed to call the API from a browser |
| `SITE_API_CACHE_SECONDS` | `60` | `max-age` of pages without a visit |
| `SITE_API_INTENT` | `none` | `mock`: six made-up visitor states, chosen by `visit_id`, to try personalisation (`GET /api/visitor-states` lists them). For a test site and the demo only, never the live site: anyone could choose a state |
| `SITE_API_PREVIEW_SECRET` | empty (previews off) | Checks the admin's signed preview links (`?preview=` on `/api/compose`, and `/api/preview`). The same value as the admin's `PREVIEW_SECRET`, at least 32 characters |

## Code

- `site_api/contract.py`: the response models (the contract).
- `site_api/composer.py`: path to template, placements, fills, fallbacks, the response.
- `site_api/content.py`: what is live, the queries, facets and search, and loading everything shown on a page
  in a few queries.
- `site_api/sitemap.py`: every live page's path, by the composer's rules (`GET /api/sitemap`).
- `site_api/intent.py`: where the composer learns about the visitor: `NoIntent` (the default) or `MockIntent`
  and its six visitor states. The composer's `Personaliser` uses the answer.

## Tests

```sh
cd src/api
pip install -r requirements-dev.txt
pytest -q
```

They run on SQLite with the real composer seed (`058_page_composer.sql`) loaded through the ORM. When
`contract.py` changes on purpose, write the schemas again with `SITE_API_WRITE_SCHEMA=1 pytest tests/test_contract.py`
and update `studio/docs/page-composer.md`. CI also composes every page, and the sitemap, on MySQL 8.4.

`test_web_fixtures.py` keeps the website's test fixtures (`src/web/tests/fixtures`) equal to what the API sends for
the demo site. When the output changes on purpose, write them again with
`SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py`.
