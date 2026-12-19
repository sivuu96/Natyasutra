# Website

The public site, in Next.js 15 (App Router), TypeScript and Tailwind 4. It has no page list of its own: every
address goes to the site API (`GET /api/compose?path=…`, see `studio/docs/page-composer.md`), which says which template
the page is and which blocks to show, and the website renders those blocks.

## Run

```sh
# The API with a small demo site in memory (or the real one, see src/api/README.md)
cd src/api && PYTHONPATH=.:../admin:../db python tools/demo_api.py      # port 8100

cd src/web
npm install
cp .env.example .env.local                                             # SITE_API_URL
npm run dev                                                            # http://localhost:3000
```

| Setting | Default | |
|---|---|---|
| `SITE_API_URL` | `http://127.0.0.1:8100` | The site API. Called from the server only. |
| `SITE_URL` | `https://www.natyasutra.com` | The site's own address, for canonical and share links, the sitemap and robots.txt. Read when the server runs. |

## Code

- `src/app/[[...path]]/page.tsx`: every page. Asks the API, renders `ComposedPage`, sets the `<head>`, gives a
  404 when the API does, and redirects (308) to `page.canonical_path` when the address differs (`/gurus/12`).
- `src/lib/seo.ts`: what search engines see, as pure functions of the API's answers:
  - `pageMetadata`: title, description (or the site's), canonical, Open Graph and Twitter cards. Search results
    and any listing with a query (filters, `page`) are `noindex, follow`, with the canonical on the plain page.
  - `redirectTarget`: where a page asked for by another address goes. It keeps the query and only follows a
    same-site path.
  - `jsonLd`: schema.org data for the home page (Organization), a class (Course), a guru (Person) and an
    article (Article).
  - `sitemapEntries` and `robotsFile`, for `src/app/sitemap.ts` (`/sitemap.xml`, from `GET /api/sitemap`) and
    `src/app/robots.ts` (`/robots.txt`: everything but `/search` and `/cart`). Both are made when asked, as the
    build has no API.
- `src/app/layout.tsx`, `src/components/layout/`: the header, nav and footer. The links are in `src/lib/site.ts`;
  `NavLinks` marks the current section (`aria-current`).
- `src/app/globals.css`: the design tokens (colours, fonts, radii, shadows) from the mockup, as Tailwind theme
  variables (`bg-brand-pink`, `text-ink-muted`, `container-site`, `prose-site`).
- `src/lib/contract.gen.ts` and `src/lib/sitemap.gen.ts`: the response types, **generated** from
  `src/api/contract/compose.schema.json` and `sitemap.schema.json` with `npm run contract`. Don't edit them. CI
  fails if they are out of date (`npm run contract:check`).
- `src/lib/api.ts`: the server-only client (cached 60 s, the query passed on sorted, 404 as "not found").
- `src/lib/slots.ts`: reading a block's slots by what they hold (`text`, `media`, `cta`, `cards`…), and
  `isVariant`.
- `src/components/blocks/`: one component per block, `registry.tsx` (block slug to component; an unknown block
  shows nothing to visitors and a marked box while developing) and `ComposedPage.tsx` (zones).
- `src/components/ui/`: the primitives: buttons in the five CTA styles, pictures and videos, cards, stars,
  sections, and rich text (the admin's HTML, cleaned again with an allowlist).

- `src/app/preview/route.ts`, `src/app/preview/exit/route.ts`, `src/lib/preview.ts` and
  `src/components/layout/PreviewBar.tsx`: the admin's draft preview. The link checks its token with the API,
  keeps it in an httpOnly cookie, and the page then asks the API with it, uncached and `noindex`, under a
  "Preview" bar. Nothing to set up here.

- `src/app/visitor/route.ts`, `src/app/visitor/exit/route.ts`, `src/lib/visitor.ts` and
  `src/components/layout/VisitorBar.tsx`: see the site as one of the API's mock visitor states. This works only
  when the API runs with `SITE_API_INTENT=mock`, as the demo does. Open `/visitor?state=ready_to_enrol&path=/`.
  The state is kept in a session cookie and sent as `visit_id`, and the pages are uncached and `noindex`. A bar
  switches between the states or leaves. With the mock off, `/visitor` is a 404 and the cookie is ignored.

To add a block: make its component in `src/components/blocks/`, add it to `BLOCKS`, and test it.

## Tests

```sh
npm test            # Vitest: every page and block rendered from real API responses, SEO, and the helpers
npm run typecheck
npm run build
```

`tests/fixtures/*.json` (one per page type) and `tests/sitemap.json` are real responses of the API for its demo
site, written by
`src/api/tests/test_web_fixtures.py`. When the API's output changes on purpose, write them again there
(`SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py`) and run these tests.
