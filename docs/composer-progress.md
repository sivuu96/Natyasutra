# Page composer: progress

Builds the public site's pages through the page composer (architecture PDF sections 7 to 9). The work is done one
step per session. Update this file at the end of each step.

## The steps

| # | Step | State |
|---|---|---|
| 1 | Migration `058`, seeds (mudras, page templates), ORM models, shared fill rules, tests | **Done** (2026-12-17) |
| 2 | Public site API in `src/api/` (FastAPI): content read services, the deterministic composer, `GET /api/compose`, contract (JSON Schema) | **Done** (2026-12-17) |
| 3 | Website in `src/web/` (Next.js, TypeScript, Tailwind, shadcn, Zod): tokens from the mockup, primitives, 8 layouts, 19 blocks, registry and fallback, Home, Guru and Class end to end on mock data, then on the API | Next |
| 4 | The other fixed pages and subject templates on the website | |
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

## Step 3: what to do next

Build the website in `src/web/` (Next.js, TypeScript, Tailwind, shadcn and Zod).

- Generate the Zod types from `src/api/contract/compose.schema.json`. Don't write them by hand.
- Build the tokens from the mockup, the primitives, the 8 layouts and the 19 blocks.
- Build a registry from `block_slug` to its component, with a safe fallback for an unknown block.
- Make Home, Guru and Class work end to end on saved API responses first, then on the running API
  (`PYTHONPATH=.:../admin uvicorn site_api.main:app --port 8100` in `src/api`).
- Redirect to `page.canonical_path` when it differs from the path.
- Send `placement_id` with clicks later, when tracking exists.
