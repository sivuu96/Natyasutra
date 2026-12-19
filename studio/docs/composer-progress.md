# Page composer: progress

Builds the public site's pages through the page composer (architecture PDF sections 7 to 9). The work is done one
step per session. Update this file at the end of each step.

## The steps

| # | Step | State |
|---|---|---|
| 1 | Migration `058`, seeds (mudras, page templates), ORM models, shared fill rules, tests | **Done** (2026-12-17) |
| 2 | Public site API in `src/api/` (FastAPI): content read services, the deterministic composer, `GET /api/compose`, contract (JSON Schema) | **Done** (2026-12-17) |
| 3a | Website in `src/web/` (Next.js, TypeScript, Tailwind): setup, tokens, header, nav and footer, types generated from the contract, API client, one generic page, a component per block, Home and Class end to end, block tests | **Done** (2026-12-17) |
| 3b | Website: the other fixed pages and the subject templates checked end to end, with their tests; the sitemap, SEO metadata and redirects from `canonical_path` | **Done** (2026-12-17) |
| 4 | Whole-site check: open items from 1–3b, all test suites, `next build`, every page in the contract against `GET /api/compose`, redirects and the sitemap | **Done** (2026-12-18) |
| 5 | Admin: "Page layouts" under `/site` (placements by zone, slot fills, picks, preview) and "Mudras" (check and publish the seeded drafts) | **Done** (2026-12-18) |
| 6a | The open items from step 5 that the first request asked for: the signed draft preview (admin → site API → website) and a picture picker for media slots | **Done** (2026-12-18) |
| 6b | Mock intent provider wired through the site API and the website: variants, button styles, decision zone promotion, replacements, 6 visitor states. (Editing personalised placements in the admin: not required by the plan, left as (b)) | **Done** (2026-12-18) |
| 7 | Verification only: every requirement of the first request and plan checked against code and tests, all suites and the build, one end-to-end run (admin → signed preview → publish → `/api/compose` → website SEO and redirects). Small gaps fixed, bigger ones listed. See `studio/docs/composer-verification.md` | **Done** (2026-12-18) |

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

**The contract:** `studio/docs/page-composer.md`. No `page-composer.md` existed before this step, so it was written from the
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

## Step 3b: what was done

Three commits: every page type (40d1cd1); the sitemap, SEO and redirects (2162029); the header and an accessibility
pass (this one).

- **Every page type, composed and rendered.** The demo site (`src/api/tests/demo_site.py`) now has one of
  everything: Beyond Dance, videos, a free series, an album, a collection, photo and video galleries, an article,
  a product, a page and the published mudras. There are 28 fixtures: the 15 fixed pages and the 13 subject
  templates. `src/web/tests/pages.test.tsx` checks every page:
  - every block renders with content;
  - one h1, and no skipped heading levels;
  - only safe links.

  Then page by page: guru, dance form, album, collection, gallery, article, product, video, mudras, contact,
  search, the listings and about. Fixes along the way:
  - plain text keeps its line breaks and links emails and phone numbers;
  - gurus are portraits only among gurus;
  - the curriculum counts lessons, tracks or classes, according to the page.
- **Sitemap.** The site API's `GET /api/sitemap` (`site_api/sitemap.py`, documented in `studio/docs/page-composer.md`)
  lists, by the composer's own rules:
  - the active fixed pages, except `/search`;
  - the live items of every active subject route;
  - the live gurus, and the active mudra groups.

  Each page has the date it last changed. Its schema is `src/api/contract/sitemap.schema.json`, which is
  snapshot-tested like the page's. A test composes every listed path and checks that it is at its own canonical
  address. CI's MySQL job runs it as `natya_app`. The website serves `/sitemap.xml` and `/robots.txt` (which keeps
  crawlers out of `/search` and `/cart`). Both are made when asked, because the build has no API.
- **SEO** (`src/web/src/lib/seo.ts`, tested in `tests/seo.test.ts`):
  - **Description:** the page's own, or the site's.
  - **Canonical link.**
  - **Previews:** Open Graph (`article` for articles) and a Twitter card (large only with a picture).
  - **Home title:** the site's name, unless the team writes a meta title for the home page.
  - **JSON-LD:** Organization on the home page, Course on a class, Person on a guru, Article on an article.
  - **Not indexed:** search results and listings with a query (filters or `page`) are `noindex, follow`.
- **Redirects:** an address that isn't the page's `canonical_path` gives a 308 there, with the query. Examples:
  `/gurus/1`, `/gurus/1-wrong-name?x=1`, and on MySQL a slug in capitals. The check compares decoded paths,
  encodes the target, and never follows a path off the site. Next itself drops a trailing slash with a 308.
- **Header:** the current section is marked (`aria-current="page"` and pink) in both menus, server-rendered.
- **Accessibility pass:**
  - **Contrast:**
    - White on the mockup's pink (#e91e63) is 4.35:1, below WCAG AA. The pink is now #d81b60 (4.95:1).
    - Buttons darken on hover. They used to lighten, which gave 3.06:1.
    - The gold text is #946000 (at least 4.78:1 where it is used; it was 3.61:1).
  - **Keyboard:** the focus ring shows on everything, nothing removes it, and the skip link and the menu (a
    `<details>`) work by keyboard.
  - **Fixed buttons:** a sticky or floating button keeps room below the page so it doesn't hide the footer, and
    a floating button sits above a sticky one on phones.
- **Checked end to end** (`next build`, `next start` and `tools/demo_api.py`):
  - all 92 sitemap pages return 200, each with one h1 and its own canonical;
  - `/sitemap.xml` and `/robots.txt` are served;
  - the guru redirects work, and a missing page is a 404;
  - filtered listings and search are `noindex`.
- **Tests:** the website has 156 Vitest tests in 5 files, the site API 84 and the admin and db 396.

**Decisions taken in step 3b that need confirming:**

- **The brand pink is a shade darker** (#d81b60 instead of #e91e63), and the gold text is darker, for WCAG AA.
  The mockup's pink would pass only on large bold text.
- **Filtered and paged listings are not indexed.** Their canonical is the plain listing, so search engines index
  `/dance-classes` once, not every combination of filters.
- **The sitemap lists every live public video,** including the lessons of a paid class (in the demo,
  `/videos/adavus-1`). That is because the composer serves them: a lesson's video is a public `cnt_item` of kind
  `media`. If lessons of paid classes must not have pages of their own, the rule belongs in `content.live_item`
  (for example, media that is only a part of a paid collection), and the sitemap will follow.
- **No `Product` JSON-LD.** Google needs a price or reviews for it, and `page` doesn't carry them. Add them to
  `PageInfo` if product rich results are wanted.

**Not done in 3b:**
- ~~The demo's pictures point at `media.test`~~: fixed in step 4.
- The phone check of the sticky and floating buttons was done from the code, as no browser was available.
  Neither style is used by any seeded composition yet. Step 6 promotes them, and should look at them on a phone.

## Step 4: what was done

- **Tests that broke with the date.** On 2026-12-18, 8 API tests failed: the demo's review dates and the
  sitemap's `updated_on` came from the real clock (rows default `created_at` to now). `tests/demo_site.py` now
  stamps every row with a fixed time (2026-12-10 09:00), and the website's fixtures were regenerated with it.
- **Stable orders.** That showed that reviews with the same rating came back in any order. Every list the API
  sorts now ends with its id (reviews, mudras, pages, dance forms, gurus, mudra groups, search, sections, an
  item's media, quotes), so the same data always gives the same page.
- **The demo's pictures load.** `tools/demo_api.py` draws placeholder pictures at `/demo-media/{key}` and points
  its media base there. The real API and the tests are unchanged.
- **A whole-site check, `src/api/tools/site_check.py`** (standard library only, so it can run against any
  deployment). It reads the fixed pages and route prefixes from `studio/docs/page-composer.md` and the pages from
  `GET /api/sitemap`, and checks, through the API and the website:
  - every fixed page composes at its own address and is in the sitemap (but `/search`);
  - every route prefix has pages in the sitemap;
  - every sitemap page composes with `canonical_path` equal to its path, and renders with one h1, its canonical
    link, no `noindex` and JSON-LD that parses;
  - `/sitemap.xml` lists exactly the API's pages, and `robots.txt` points to it and keeps out `/search`;
  - redirects: a trailing slash, a guru by id or by another name (keeping the query), a slug in capitals;
  - unknown addresses are 404 with `noindex`; search results and filtered or paged listings are `noindex`;
  - every picture loads.
  A test keeps the doc's lists equal to the seeded templates and routes. It was checked to fail when a page
  leaves the sitemap or a `canonical_path` is wrong.
- **CI:** a new `site` job builds the website, starts it with the demo API, and runs the check.
- **Results:** admin and db 396 tests, site API 85, website 156, all passing; `typecheck`, `contract:check` and
  `next build` clean. On the demo: 15 fixed pages, 13 routes, 92 sitemap pages, 82 redirects, 3 not-found
  addresses, 3 `noindex` views and 18 pictures, all good.
- **Slugs in capitals:** on MySQL (`_ci` collation) `/classes/ADAVUS` finds the page and redirects to the
  canonical address; on SQLite (the demo and the tests) it is a 404. The check accepts either.

**Still open:**

- `058` has run on MySQL only in CI (`admin-mysql`), not yet on dev. See "Before applying `058` on dev" above.
- `site/defaults/hero.webp` must be uploaded to the site's storage.
- Three seeded mudras have no meaning yet; the team should write them before publishing.
- The sticky and floating buttons still need a look on a real phone (step 6).

**Decisions waiting for you** (each explained under its step above):

1. The darker brand pink (#d81b60) and gold text, for WCAG AA (3b).
2. Filtered and paged listings not indexed (3b).
3. Lesson videos of paid classes in the sitemap, or a rule in `content.live_item` to hide them (3b).
4. No `Product` JSON-LD unless `PageInfo` gets a price or reviews (3b).
5. Guru addresses `/gurus/{id}-{name}` (2).
6. The 52 mudras seeded as drafts, so 404 until published (2).

## Step 5: what was done

Two new screens in the admin (`src/admin`), in the Site menu. The screens that were already there cover the rest:
Site > Page blocks (`/site`: zones, blocks, slots, variants, button styles) and Site > SEO (`/site/pages`).

- **Site > Page layouts** (`/site/layouts`, `app/layouts.py`, `app/routes/layouts.py`):
  - **The list.** Every page template: the fixed pages with their address, and the subject pages with their route.
    Each shows its number of blocks, whether it is switched on, and anything to fix.
  - **A template.** The 7 zones, each with its blocks in order. For each block you see what fills its slots and
    whether it is live, scheduled, ended or switched off. Blocks can be added (only those that suit the zone),
    moved up and down, and the whole page switched off and on.
  - **A block.** Its heading, variant, start and end, and on or off. Then each slot, filled by any source the
    slot allows:
    - the team's own words;
    - a button (label, safe link, style);
    - a picture;
    - a field of the page's subject (subject pages only);
    - a rule: subject, filters, sort and count, i.e. the query builder;
    - a recommendation;
    - hand-picked items, people or reviews, with search, ordering and removal.
  - **Every change is checked first.** It goes through `fill_rules` (`check_fill` and `check_template`, the rules
    the site API uses). A change that would break a page is refused with the reason, and nothing is saved. That
    includes a rule the subject can't be filtered by, a required slot left empty, or a zone that can't be left
    out losing its last block.
  - **The audit log.** Every change is recorded in it, and it now keeps nested values (a fill's rule) as JSON.
  - **Preview.** Shows, block by block, what `GET /api/compose` builds for the page (`SITE_API_URL`), with links
    back to each block and to the live page (`SITE_URL`). A subject template is previewed on one of its pages
    found in `/api/sitemap`, or any path you type. The preview shows only what is published. A draft or a
    switched-off page shows as "no page at this address".
- **Site > Mudras** (`/site/mudras`, `app/mudras.py`): the 52 seeded mudras by group, each with its state and
  what it still needs. You can edit the meaning and short description, and publish, schedule or unpublish one
  mudra. "Publish the N that are ready" publishes every draft that has a meaning. A mudra without a meaning
  can't go live, and a live one can't lose its meaning.
- **Permissions:**
  - looking: `programme.view`;
  - changing a layout: `composer.manage`;
  - a mudra's words: `programme.update`;
  - publishing a mudra: `programme.publish`.
- **The seed loader** used by the API tests moved to `src/db/seed_orm.py`, so the admin tests use the same seed.
- **Tests:** `admin/tests/test_layouts.py`, 19 tests on the real `058` seed. Every seeded layout and block opens
  with nothing to fix. The tests cover:
  - each fill source;
  - refused fills and clears;
  - picks;
  - adding, ordering, scheduling and switching off blocks;
  - a page switched off and on;
  - permissions;
  - the preview with the API answering, away, and turned off;
  - publishing mudras.

  Admin and db: 415 tests pass. Site API: 85 pass.

**Left for later** (not needed to run the site):

- **Personalised placements** (replacements, experiences, learning states, confidence) are shown as a count and
  kept as they are, but not edited. That comes with step 6, once the site knows its visitors.
- **Previewing drafts.** The preview shows only what is published. Showing drafts needs a signed preview token
  that the API accepts. This was in the plan and has not been done.
- **Pictures in a fill.** A picture is chosen by typing its storage key; there is no upload or picker yet.
- **Removing blocks.** A block can be switched off but not deleted. Its history stays.
- **New templates.** Templates come from the seed, so a new page type still needs a migration.
- **Mudras.** Pictures and the long text of each mudra are not edited here yet. The three without a meaning need
  one before "Publish the N that are ready" includes them.

**Decisions waiting for you:** the six under step 4, unchanged. For 6 (mudras seeded as drafts), the team can
now publish them from Site > Mudras.

## Step 6a: what was done

**Sorting the open items.** The first request was to build the data model, the code and the components for the
whole site, following the plan agreed then. The plan's admin section asked for "a form for each slot by source"
and "a 'Preview' link that opens the site with a signed token, so draft pages can be seen". It also said
"personalised placements stay hidden in the admin until intent exists". Against that:

| Open item from step 5 | Sorted as | Why |
|---|---|---|
| Previewing drafts with a signed token | **(a) required**, built | Named in the plan |
| Pictures in a fill (upload or picker) | **(a) required**, built | The plan asked for a usable form for each slot, and a storage key typed by hand isn't one. This one is borderline: the plan didn't name a picker |
| Editing personalised placements | (b) later, **after 6b** | The plan kept them hidden until intent exists. The API doesn't use replacements yet, so edits would change nothing and couldn't be previewed |
| Removing blocks | (b) extra | Switching off covers it, and the history stays |
| New templates from the admin | (b) extra | Templates come from the seed; a new page type is a migration |
| Mudra pictures and long text | (b) extra | The mudra screen was for checking and publishing the seed |

The mock intent provider (6b) is required by the plan, and it is the next step.

**Part 1: the signed draft preview.**

- `src/admin/app/preview_token.py` is shared by the admin and the site API. It makes a token
  `v1.<payload>.<HMAC-SHA256>` that carries the admin account, an expiry (2 hours, at most a day) and, if
  wanted, an "as on" moment.
  - The admin signs with `PREVIEW_SECRET`, and the API checks with `SITE_API_PREVIEW_SECRET`. The two must be
    the same, and at least 32 characters.
  - With no secret, previews are off and say so.
- Site API:
  - `GET /api/compose?preview=<token>` composes the page with drafts, items in review, unpublished mudras and
    gurus, publish dates ignored, and switched-off templates (`content.previewing`).
  - Archived, deleted and members-only content stays hidden.
  - The token's moment becomes "now", so scheduled blocks show.
  - Answers are `private, no-store` and `noindex`. A bad or expired token gets a 401 with a reason a person can
    act on.
  - `GET /api/preview?token=` checks a token.
  - The sitemap and the normal cached answers don't change.
- Website:
  - `/preview?path=…&token=…` checks the token, keeps it in an httpOnly cookie (`ns_preview`, until the token
    expires), and redirects to the page. The redirect is relative, so the cookie isn't lost behind a proxy.
    This was found in the end-to-end run.
  - While previewing, every page is fetched uncached and is `noindex`. It shows an amber "Preview" bar with
    "Leave preview" (`/preview/exit`).
  - An expired link shows the live page with a note. A bad link gets a short page saying why.
  - `/preview` is disallowed in `robots.txt`.
- Admin:
  - The layout preview gains "With drafts / Live only", an "As on" date and time, and "Open the preview on the
    site".
  - A subject template with only drafts is previewed on a draft example.
  - Site > Mudras links each mudra's preview.
  - If the API refuses the token, the admin says the two secrets probably differ.

**Part 2: the picture picker.** A media slot's picture can be:

- **uploaded from the computer**, with the admin's usual upload. Saving checks it is a picture and makes its web
  sizes;
- **chosen from the pictures already on the site**: the newest photos in the media library, with thumbnails and
  a search by title, alt text or file name.

A pick must be in the library, and an upload and a pick at once is refused. A picture saved again unchanged isn't
checked again. This is also how the team can set the home hero's picture (the seed uses
`site/defaults/hero.webp`, which must be uploaded to the media bucket or replaced here).

**Tests:**

- Admin and db: 430 pass. That includes 9 token tests, 5 more preview tests and 2 picture tests.
- Site API: 98 pass, including 13 preview tests.
- Website: 167 pass, including 11 preview tests. Typecheck, contract check and `next build` pass.
- The demo API and website were run end to end: link, cookie, bar and `noindex` on the first page and the next,
  a bad link, and leaving preview. The demo has no drafts, so the draft rules are checked by the API tests.

**To set up a server:** set the same random secret (`openssl rand -hex 32`) as `PREVIEW_SECRET` for the admin
and `SITE_API_PREVIEW_SECRET` for the site API. Set the admin's `SITE_URL` to the website. Nothing changes on the
website.

**Left for later (b), unchanged by this step:**

- editing personalised placements (after 6b);
- removing blocks;
- new templates from the admin;
- mudra pictures and long text;
- the website choosing a picture's web size (it shows the original for now).

## Step 6b: what was done

**Is it required?** The plan agreed in the first turn has step 6: "a mock intent provider: variants, button styles,
decision zone promotion, replacements, 6 visitor states". So the mock, wired through the API and the website, is
required, and it is built. The same plan says "personalised placements stay hidden in the admin until intent
exists". The real intent engine is out of this work, so **editing personalised placements in the admin is not
required**. It is not built, and stays in the (b) list below with what it would need.

**Part 1: the site API.**

- `site_api/intent.py`:
  - A `Visit` is the visit's intent (PDF 4.2) and the visitor's learning state (a profile fact, PDF 4.4).
  - `NoIntent` stays the default: depth `none`, the baseline page for everyone.
  - `MockIntent` (`SITE_API_INTENT=mock`) has six visitor states, chosen by `visit_id`. Any other id is a new
    visitor.

    | State | Confidence | Depth | Learning state | Top experience |
    |---|---|---|---|---|
    | `new_visitor` | 0.05 | none | – | – |
    | `curious_explorer` | 0.35 | hints | 1 | explore-dance |
    | `beginner` | 0.50 | partial | 3 | start-learning |
    | `ready_to_enrol` | 0.75 | full | 3 | find-classes |
    | `returning_student` | 0.90 | full | 4 | continue-learning |
    | `mixed_signals` | 0.70 | full, but not coherent | 2 | explore-dance / attend-events |

  - Depth comes from confidence by the PDF's bands (4.3). Signals that contradict each other (`is_coherent`
    false) count as nothing known: the composer "stays conservative". The response still reports the intent as
    given.
- The composer's `Personaliser` (PDF 9.1 steps 5, 6 and 8), used only when depth isn't `none`:
  - **Replacements.**
    - A personalised placement (`replaces_placement_id`) matches when its experience is the visitor's top one,
      its learning states hold the visitor's, and the confidence is in its range. Each condition applies only
      if it is set.
    - The highest priority wins.
    - It takes the baseline's zone and position.
    - Hints change at most one block, and only in guidance or continuation ("soft 'You might like' hints, core
      page unchanged").
    - Partial changes one or two.
    - Full changes most, but keeps at least 35% of the page as it was (the discovery share, PDF 4.3).
    - A replacement for a placement that is off or out of its window is not shown.
  - **Blocks that don't suit the visitor:** a block whose own learning states or confidence range leave the
    visitor out is dropped, in zones that can be skipped.
  - **Promotion:** at full depth, a zone that can be promoted (decision, at 0.65) moves up to straight after
    orientation (PDF 7.4).
  - **Variants:** an active variant of the block with learning states or a confidence range that hold the
    visitor wins over the placement's own, by priority (PDF 9.1 step 6).
  - **Button styles:**
    - The main buttons (`cta`, `cta_primary`) take the boldest `cms_cta_style` whose range holds the
      confidence (PDF 7.5).
    - Sticky and floating are given once a page, to the first main button of the decision zone. Elsewhere a
      main button gets at most `primary`.
    - Other buttons keep the team's style.
    - Without intent, nothing changes: the team's style, as before.
    - This differs from the step 2 note "the fill's own style wins". Every seeded button sets its style, so that
      rule would have left confidence with no effect.
- `GET /api/visitor-states` lists the states for the website. It answers 404 unless the mock is on.
- The ORM's `CmsBlockVariant` was missing `suited_learning_states`, `confidence_min` and `confidence_max`. The
  table already had them, so they were added to the model.

**Part 2: the website and the demo.**

- `/visitor?state=…&path=…` keeps the state in a session cookie (`ns_visitor`, httpOnly) and opens the page.
  - It accepts only a state that `GET /api/visitor-states` offers, so with the mock off it is a 404.
  - A cookie left from before is also ignored when the mock is off, so the live site can't be steered this way.
  - `/visitor/exit` forgets the state.
- With a state, pages:
  - send it as `visit_id`;
  - are fetched uncached and are `noindex`;
  - show a bar: who the visitor is, the confidence and depth the composer used, links to the other five
    states, and "Leave".
- `/visitor` is disallowed in `robots.txt`.
- `tools/demo_api.py` turns the mock on. The demo site (`tests/demo_site.py`) has personalised home page
  placements, so each state shows a difference:
  - hints: a "You might like" event;
  - beginner: a "start here" story and a free trial banner;
  - ready to enrol: a classes hero, then the enrol banner moved up, with a sticky button;
  - returning student: "Welcome back", with a floating button.

  They are in the demo only. The real seed has none, because the admin can't manage them yet.

**Tests:**

- Site API: 138 pass, including 40 new ones in `tests/test_intent.py`. They cover:
  - depth bands;
  - every state;
  - replacements, with their conditions, priority and the caps at each depth;
  - skipping blocks;
  - promotion on the home and class pages;
  - variants;
  - button styles for each state, and only one sticky button;
  - the endpoint on and off;
  - the demo for each state.
- Website: 176 pass, including 9 new ones in `tests/visitor.test.tsx` (the client, both routes, the bar).
  Typecheck, contract check and `next build` pass.
- Admin and db: 430 pass.
- The demo API and the built website were run end to end. All six states were opened through `/visitor`. The
  bar, headings, block order and button styles were as above, and every page was `noindex`. On the class page
  the enrol panel moved up with a sticky button. An unknown state was a 404, and leaving cleared the cookie.

**Left for later (b):**

- **Editing personalised placements in the admin** (not required: see above). It would need:
  - on the block screen, "versions for some visitors" with experience, learning states, confidence and priority;
  - their fills, edited like the baseline's;
  - the preview opened as a chosen visitor state (a preview token that also carries a `visit_id`).

  Until then, personalised placements and variants can be made only in the database.
- From the PDF, not in the plan's step 6:
  - choosing the conversion message from `conversion_trigger` (PDF 7.5);
  - recommendations ranked by intent (the `recommend` source still runs its query).
- The rest of the (b) list from 6a: removing blocks; new templates from the admin; mudra pictures and long text;
  the website choosing a picture's web size.

## Step 7: what was done

Verification only, no new features. The full checklist, with the evidence and test for every requirement, is in
**`studio/docs/composer-verification.md`**.

- **Suites:** admin and db 430, site API 140, website 178 (8 files). Typecheck, contract check and `next build`
  pass.
- **End to end** (`.github/scripts/composer_e2e.py`, new and repeatable): a page created and edited in the admin,
  opened through the signed preview link, published, served by `GET /api/compose`, then rendered by the built
  website with the right title, description, canonical link, JSON-LD and sitemap entry. A slug in capitals and a
  trailing slash both redirect with 308. 30 of 30 checks pass.
- **Fixed:**
  - a slug in capitals was a 404 instead of a redirect on case-sensitive databases (`content.load_entity`);
  - pages other than home, class, guru and article had no JSON-LD (now `WebPage`);
  - CI ran the site API as `natya_app`, which can write; it now runs as `natya_readonly`, SELECT only, and checks
    that user can't write;
  - `tests/boundaries.test.ts` stands in for the planned lint rule (blocks and UI can't import data fetching or
    request state);
  - new tests for a switched-off block or placement, and for layout edits reaching the audit log.
- **Still open** (details in the verification doc, O1 to O12):
  - ~~`src/react`, `src/html` and their CI jobs~~: deleted on 2026-12-18;
  - `058` on dev;
  - `hero.webp`;
  - no measured p95;
  - the end-to-end check is not yet in CI;
  - UI primitives not split out;
  - the 6 states mocked in the API, not as website fixtures;
  - personalised placements in the admin;
  - three mudras without a meaning;
  - a phone check of the sticky and floating buttons;
  - `/api/nav` and `/api/search` not built (not needed);
  - decisions D1 to D6 from step 4.
