# Website

The public site, in Next.js 15 (App Router), TypeScript and Tailwind 4. It has no page list of its own: every
address goes to the site API (`GET /api/compose?path=…`, see `docs/page-composer.md`), which says which template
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
| `SITE_URL` | `https://www.natyasutra.com` | The site's own address, for canonical and share links |

## Code

- `src/app/[[...path]]/page.tsx`: every page. Asks the API, renders `ComposedPage`, sets the `<head>`, gives a
  404 when the API does, and redirects (308) to `page.canonical_path` when the address differs (`/gurus/12`).
- `src/app/layout.tsx`, `src/components/layout/`: the header, nav and footer. The links are in `src/lib/site.ts`.
- `src/app/globals.css`: the design tokens (colours, fonts, radii, shadows) from the mockup, as Tailwind theme
  variables (`bg-brand-pink`, `text-ink-muted`, `container-site`, `prose-site`).
- `src/lib/contract.gen.ts`: the response types, **generated** from `src/api/contract/compose.schema.json` with
  `npm run contract`. Don't edit it. CI fails if it is out of date (`npm run contract:check`).
- `src/lib/api.ts`: the server-only client (cached 60 s, the query passed on sorted, 404 as "not found").
- `src/lib/slots.ts`: reading a block's slots by what they hold (`text`, `media`, `cta`, `cards`…), and
  `isVariant`.
- `src/components/blocks/`: one component per block, `registry.tsx` (block slug to component; an unknown block
  shows nothing to visitors and a marked box while developing) and `ComposedPage.tsx` (zones).
- `src/components/ui/`: the primitives: buttons in the five CTA styles, pictures and videos, cards, stars,
  sections, and rich text (the admin's HTML, cleaned again with an allowlist).

To add a block: make its component in `src/components/blocks/`, add it to `BLOCKS`, and test it.

## Tests

```sh
npm test            # Vitest: blocks rendered from real API responses, and the helpers
npm run typecheck
npm run build
```

`tests/fixtures/*.json` are real responses of the API for its demo site, written by
`src/api/tests/test_web_fixtures.py`. When the API's output changes on purpose, write them again there
(`SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py`) and run these tests.
