# Page composer: progress

Builds the public site's pages through the page composer (architecture PDF sections 7 to 9). The work is done one
step per session. Update this file at the end of each step.

## The steps

| # | Step | State |
|---|---|---|
| 1 | Migration `058`, seeds (mudras, page templates), ORM models, shared fill rules, tests | **Done** (2026-12-17) |
| 2 | Public site API in `src/api/` (FastAPI): content read services, the deterministic composer, `GET /api/compose`, contract (JSON Schema) | **Done** (2026-12-17) |
| 3a | Website in `src/web/` (Next.js, TypeScript, Tailwind): setup, tokens, header, nav and footer, types generated from the contract, API client, one generic page, a component per block, Home and Class end to end, block tests | **Done** (2026-12-17) |
| 3b | Website: the other fixed pages and the subject templates checked end to end (list below), with their tests | Next |
| 4 | (Folded into 3b: the other fixed pages and subject templates on the website) | |
| 5 | Admin: "Page layouts" under `/site` (placements by zone, slot fills, picks, preview) | |
| 6 | Mock intent provider wired through: variants, button styles, decision zone promotion, replacements, 6 visitor states | |

Not in this work: sign-in, cart, checkout, the learning player and account pages; visit and signal tracking; the
real intent and recommendation engines; the conversation agent; deploying the website.

## Step 1: what was done

**Migration `src/db/ddl/058_page_composer.sql`** (not yet applied to MySQL; CI's real-MySQL job is the first run):

- **Compositions (ADR-009):** `cms_page_template`, `cms_placement`, `cms_slot_fill`, `cms_slot_pick`. A personalised
  placement *replaces* one baseline placement. A check stops a baseline placement from having visitor conditions.
- **`eng_events.placement_id`**, so a click can be traced to its placement.
- **Blocks:** 7 new blocks (13 to 19): class overview, curriculum, enrol panel, rating summary, listing, rich text
  and media gallery. That makes 19 in all.
  - 33 new slots (28 to 60), including the slots the PDF left out (open questions 34 and 35; the proposal is
    written there).
  - 3 new variants: guru profile full and compact, and class grid as a carousel.
  - The video feature is now in use. The conversation prompt is switched off until the agent exists.
  - The class grid takes any cards.
- **Mudras:** the new `cnt_item` kind `mudra`, plus `cnt_mudra` (group, meaning, order) and `dim_mudra_group`. The
  52 mudras of the Abhinaya Darpana (28 single-hand, 24 two-hand) are seeded as drafts. Three meanings are left
  empty for the team to fill: Kangula, Chatura and Katakavardhana.
- **Page templates:** a baseline composition for every page, 28 templates with 128 placements and 360 fills.
  - 15 fixed pages: Home, Dance classes, Beyond Dance, Workshops, Free, Music, Gurus, Shop, Latest, About,
    Contact, Photo gallery, Video gallery, Search and Mudras. `/search` and `/mudras` are added to
    `cnt_site_page` if missing.
  - 13 subject templates, by route prefix:

    | Subject | Route |
    |---|---|
    | class | `/classes` |
    | guru | `/gurus` |
    | dance form | `/art-forms` |
    | video | `/videos` |
    | free series | `/free` |
    | album | `/music` |
    | collection | `/collections` |
    | gallery | `/galleries` |
    | article | `/latest` |
    | product | `/shop` |
    | page | `/pages` |
    | mudra | `/mudra` |
    | mudra group | `/mudras` |

**Code:**

- `src/admin/app/fill_rules.py`: the shared fill rules, which the admin and the API will both use.
  - It lists the sources each slot type accepts.
  - It lists the subjects and the content types that accept them. `card` takes any subject, which is the PDF's
    content swap test.
  - It defines the fields an entity page can read, and the query filters, sorts and `{subject}` placeholders.
  - `check_fill` checks one slot. `check_template` checks a whole page: zones, variants, replacements, required
    slots, and that the zones which can't be skipped are not empty.
- `src/admin/app/models.py`: the models `CmsPageTemplate`, `CmsPlacement`, `CmsSlotFill`, `CmsSlotPick`,
  `DimExperience`, `DimMudraGroup` and `Mudra`. It also maps `CmsBlockSlot.fallback_value`,
  `CmsBlockVariant.config` and `Event.placement_id`.
- `src/db/seed_sql.py`: reads seed rows from schema files, and applies their simple `UPDATE`s. Shared by
  `db/tests/test_ddl.py` and the composer tests.

**Tests:** `src/admin/tests/test_composer_model.py` has 18 tests: the fill rules, a check that every seeded
composition passes them, the mudra seed, and the new tables through the ORM. The whole suite (`pytest admin/tests
db/tests` from `src/`) passes, 396 tests.

**Decisions taken in step 1 that need confirming:**

- Compositions are data (ADR-009 in `studio/docs/adr-log.md`, which departs from the PDF's wording).
- Student stories and testimonials come from approved reviews (`eng_rating_review`), with no new table.
- The fixed pages' words are taken from the mockup and are editable later. The pictures fall back to
  `site/defaults/hero.webp`, which must be uploaded to the site's storage.
- The routes are listed above (for example classes at `/classes/{slug}` and mudras at `/mudra/{slug}`).

**Before applying `058` on dev:** check `cnt_site_page`. Fixed templates find their page by address, so if the team
changed an address (for example `/dance-classes`), the matching template is not created and its placements fail.
Fix the address, or edit the template's `INSERT`, first.

## Step 2: what was done

**The contract:** `docs/page-composer.md`. No `page-composer.md` existed before this step, so it was written from the
PDF's §9.2. The JSON Schema is `src/api/contract/compose.schema.json`, written from the Pydantic models in
`site_api/contract.py`. A test fails if the two differ. To change the contract on purpose, run
`SITE_API_WRITE_SCHEMA=1 pytest tests/test_contract.py`.

- **Request:** `GET /api/compose?path=…&visit_id=&q=&page=`. Any other query parameter is a listing filter.
- **Response:** the PDF's `intent` and `blocks` (block slug, zone, layout, variant, slots). Additions:
  - a `page` object with the template, the canonical path, SEO fields and the subject;
  - on each block, `placement_id`, `variant_config`, `heading` and `listing` (total, page, facets, search);
  - a `kind` on every object a slot can hold: `media`, `cta`, `card`, `testimonial`, `part` and `gallery_media`.
- **Errors and caching:** 404 is `{"detail": "Page not found"}`. A page without a visit gets
  `Cache-Control: public, max-age=60`; with a `visit_id` it gets `private, no-store`.

**Code (`src/api/site_api/`):**

- `composer.py`: matches the path to a template, loads the placements, resolves the fills and fallbacks, and
  builds the response.
  - An exact fixed page wins over a subject prefix. For example, `/gurus` is the gurus page and `/gurus/12-name`
    is a guru.
  - It keeps only baseline placements, in their time window, whose block is in use.
  - It checks each fill again with `fill_rules.check_fill` and skips any fill that fails.
  - A block whose required slot is still empty is left out. A listing stays, even with no results.
- `content.py`: the read services.
  - What is live: the item publish rules from `app.publishing` plus public visibility. A guru must be published,
    not deleted or merged, and not in-house. A review must be approved, have words, and belong to a live item.
  - The queries for every subject, with filters, sorts and `{subject}`. A `recommend` fill runs its query.
  - Facets offer only the choices that have results.
  - Search uses LIKE on item titles and short descriptions and on guru names. Titles that start with the words
    come first, and each kind is capped at 500.
  - Loading: everything shown on a page is loaded in a few queries per table (`Hydrator`).
- `intent.py`: `IntentProvider`, and `NoIntent`, which gives depth `none`.
- `main.py`, `config.py` (`SITE_API_*` settings) and `db.py`.

**Tests (`src/api/tests/`, 51):**

- The conftest loads the real `000_11` and `058` seeds into SQLite through the ORM.
- `test_compose.py` covers:
  - every fixed page on an empty site;
  - the class, guru, dance form, mudra and mudra group pages;
  - 404s;
  - fallbacks and dropped blocks;
  - facets, paging and search (including `%` in the words);
  - non-live content being dropped;
  - time windows, caching and the neutral intent.
- `test_contract.py` covers the schema snapshot, real responses validated with `jsonschema`, and closed objects.

CI runs these tests in the unit job. In the MySQL 8.4 job, it also publishes `ci-class` and the mudras and
composes every page as `natya_app`. That is the first time these queries run on MySQL.

**Decisions taken in step 2 that need confirming:**

- **Guru addresses** are `/gurus/{id}-{name}`, because contributors have no slug. `page.canonical_path` tells the
  website where to redirect.
- **Buy button:** it links to `/cart?add={item id}`, labelled "Join free" for a free class. The cart is not part
  of this work.
- **A class's "who it's for"** is its `requirements` section.
- **Links on the guru blocks:**
  - On a class or video page, the guru block's link goes to the guru's page.
  - On the guru's own page, the link goes to `/dance-classes?contributor={id}`.
- **Reviewers** are shown by first name and last initial, or "A learner".
- **Pictures:** a stored key is served as `{SITE_API_MEDIA_BASE_URL}/{key}`. A picture given as a link is used
  only if it is `https://`.
- **Mudras:** the 52 seeded mudras are drafts, so their pages return 404 until the team publishes them.

## Step 3a: what was done

**`src/web/`** (Next 15.5 App Router, React 19, Tailwind 4, TypeScript strict, Vitest). See `src/web/README.md`.

- **One page for every address:** `src/app/[[...path]]/page.tsx` sends the path and query to `GET /api/compose`
  and renders the answer with `ComposedPage`.
  - It sets the title, description, canonical link and share picture from `page`.
  - It gives a 404 when the API does, and redirects (308, keeping the query) to `page.canonical_path`, so
    `/gurus/1` goes to `/gurus/1-leela-samson`.
  - `error.tsx` is shown when the API can't be reached.
- **Design:** the mockup's tokens are Tailwind theme variables in `globals.css`: pink, purple, gold, cream, ink,
  Plus Jakarta Sans and Inter, the card and button radii, the shadows and the 1440px container. The header
  (sticky, with a mobile menu that needs no script), nav and footer are in `src/components/layout`.
- **Types:** `src/lib/contract.gen.ts` is generated from `src/api/contract/compose.schema.json`
  (`npm run contract`; CI runs `contract:check`). To make the types exact, the API's schema now marks every field
  it always sends as required (`json_schema_serialization_defaults_required`). This is a schema-only change; the
  responses are the same.
- **Blocks:** a component for each of the 19 blocks, in `src/components/blocks/`.
  - `registry.tsx` maps a block slug to its component. An unknown block shows nothing to visitors and a dashed
    box in development. `conversation_prompt` renders nothing until step 6.
  - `ComposedPage` groups the blocks into their zones. The hero (or an event or a titled body) is the page's
    h1. Otherwise the page title is a hidden h1.
  - Variants are matched by code or config (`class_grid_carousel` / `{"layout": "carousel"}`,
    `guru_profile_compact` / `{"compact": true}`).
  - The listing block has facet chips as links, a count, "nothing found", paging, and a search box on `/search`.
    It needs no script.
- **Home and Class** were checked end to end: `next build` and `next start` against `src/api/tools/demo_api.py`.
  `/`, `/classes/adavus`, `/dance-classes?category=kathak` and `/search?q=…` render every block, a missing class
  gives a 404, and `/gurus/1?x=1` gives a 308 to `/gurus/1-leela-samson?x=1`.
- **Tests:**
  - `src/web/tests`, 33 Vitest tests:
    - every block rendered from real API responses: the one h1, zones, cards and links, the carousel, the
      workshop's date, lessons with lengths and the free preview, the youtube-nocookie trailer, the compact
      guru, the rating, the enrol price and link, facets, empty blocks;
    - the registry covers every seeded block;
    - the slot, format, client, listing-link and sanitiser helpers.
  - The fixtures (`tests/fixtures/{home,class,dance-classes}.json`) are written by
    `src/api/tests/test_web_fixtures.py` from `src/api/tests/demo_site.py`, and that test fails when the API's
    output drifts from them. The API tests now number 54.
- **CI:** a `web` job runs `npm ci`, `contract:check`, typecheck, the tests and the build.

**Decisions taken in step 3a that need confirming:**

- **No shadcn or Zod.**
  - The blocks are server components and need no interactive primitives yet.
  - The types are generated from the JSON Schema, and the API's own tests check the responses against it, so
    the client only checks the response's outline.
  - Add Zod if the website ever takes responses from a source that isn't tested this way.
- **Pictures are plain `<img>`, not `next/image`.** The API already gives web-sized pictures on the media CDN. The
  hero loads first; the rest load lazily.
- **The admin's HTML is cleaned again** on the website (sanitize-html, https links and pictures only), as a second
  line of defence.
- **The API is called only from the Next server** (`SITE_API_URL`), cached for 60 s, with the query passed on
  sorted. `visit_id` is not sent yet, because there is no visit tracking.
- **Times are shown as the API writes them** (India time), with no time zone conversion.
- **A 404's HTML is empty without JavaScript.** When a dynamic page calls `notFound()`, Next 15 sends an empty
  error shell with the 404 status and `noindex`, and the browser draws the not-found page from the RSC payload.
  The status is right for crawlers. A page that needs no JavaScript would need the 404 decided in middleware.
- **The trailer** is the video slot's media. The demo uses a YouTube link.

## Step 3b: what to do next

Check every other page end to end on the website, fix what each one shows, and add its fixture and tests
(`PAGES` in `src/api/tests/test_web_fixtures.py`, extending `demo_site.py`). The blocks already exist. The likely
work is content in the demo, block details, and empty states.

- **Fixed pages:**
  - `/dance-classes`: the listing renders and is tested; it still needs its own page check.
  - `/beyond-dance`, `/workshops`, `/free`, `/music`, `/gurus`, `/shop`, `/latest`.
  - `/photo-gallery`, `/video-gallery`.
  - `/search`: the search box, an empty search, paging.
  - `/mudras`, `/about`, `/contact`.
- **Subject templates:**
  - guru (`/gurus/{id}-{name}`, the full guru profile);
  - dance form (`/art-forms/{slug}`);
  - video (`/videos`), free series (`/free/{slug}`), album (`/music/{slug}`), collection (`/collections`);
  - gallery (`/galleries`, media gallery), article (`/latest/{slug}`, rich text), product (`/shop/{slug}`),
    page (`/pages/{slug}`);
  - mudra (`/mudra/{slug}`), mudra group (`/mudras/{code}`).
- **Also:**
  - pictures in the demo that load (the demo's media base is `media.test`);
  - the header's active link;
  - an accessibility pass (keyboard, contrast) on Home and Class;
  - the sticky and floating button styles on a phone.
