# Page composer: progress

Builds the public site's pages through the page composer (architecture PDF sections 7 to 9). The work is done one
step per session. Update this file at the end of each step.

## The steps

| # | Step | State |
|---|---|---|
| 1 | Migration `058`, seeds (mudras, page templates), ORM models, shared fill rules, tests | **Done** (2026-12-17) |
| 2 | Public site API in `src/api/` (FastAPI): content read services, the deterministic composer, `GET /api/compose`, contract (JSON Schema) | Next |
| 3 | Website in `src/web/` (Next.js, TypeScript, Tailwind, shadcn, Zod): tokens from the mockup, primitives, 8 layouts, 19 blocks, registry and fallback, Home, Guru and Class end to end on mock data, then on the API | |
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

## Step 2: what to do next

Build the public read API in `src/api/`. Name the package something other than `app`, such as `site_api`, because
it imports the admin's `app.models` and `app.fill_rules`.

- Map a path to a template and a subject. Return 404 for an unpublished or hidden subject.
- Load the baseline placements. Keep only those in their time window, and skip blocks that are not in use.
- Resolve each fill: `text`, `entity`, `query` (one batched query per subject), `picked`, and `recommend` (which
  acts as its query for now).
- Apply each slot's fallback. Leave out a block whose required slots stay empty.
- Return the PDF's §9.2 shape: intent, then blocks with zone, layout, variant and slots.
- Intent is `NoIntent` for now: depth `none`, so there are no replacements and no promotion.
- Tests on SQLite, and a JSON Schema snapshot that the website will share.
