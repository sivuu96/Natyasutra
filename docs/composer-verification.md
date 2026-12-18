# Page composer: verification (step 7)

Checked on 2026-12-18 against the first request of the composer work and the plan agreed for it. This step added
no new features. It fixed small gaps and lists the bigger ones as open items.

**The request:** "make the pages work. Look at the page composer strategy from the strategy doc, and create the
data model, the code and the specific components to create the entire website. Give me the plan before you
execute."

**The plan** had sections 1 to 6: data model, API, website, admin, order of work, and what is out of scope. Its
four questions (compositions as data, scope, Next.js replacing `src/react` and `src/html`, mudras) were never
answered directly. The work went ahead with the plan's proposals: compositions as data (ADR-009), the public
reading pages only, Next.js in `src/web`, and mudras as a content type. Deleting `src/react` and `src/html` was
held back (see O1).

Legend: ✅ passes · ⚠️ done with a documented change from the plan · ❌ not done (open item).

## Test runs

| Suite | Command | Result |
|---|---|---|
| Admin + db (pytest, SQLite) | `cd src && pytest admin/tests db/tests` | ✅ 430 passed |
| Site API (pytest, SQLite) | `cd src/api && PYTHONPATH=.:../admin:../db pytest` | ✅ 140 passed |
| Website (Vitest) | `cd src/web && npx vitest run` | ✅ 178 passed (8 files) |
| Website typecheck | `npm run typecheck` | ✅ |
| Contract (JSON Schema ↔ generated TS) | `npm run contract:check` | ✅ `contract.gen.ts` and `sitemap.gen.ts` match |
| Website build | `npm run build` (`next build`) | ✅ |
| End to end (admin → preview → publish → API → site) | `.github/scripts/composer_e2e.py` | ✅ 30/30 checks (see "End-to-end check") |
| MySQL, as in production | CI `admin-mysql` job | Runs on push. Not runnable here (no MySQL in this environment) |

## The checklist

### 1. Data model: migration `058`

| # | Requirement | Evidence | Test | |
|---|---|---|---|---|
| 1.1 | `cms_page_template`: either `site_page_id` or a subject plus `route_prefix`, enforced by a check | `src/db/ddl/058_page_composer.sql`; `CmsPageTemplate` in `src/admin/app/models.py` | `db/tests/test_ddl.py`; `admin/tests/test_composer_model.py::test_every_page_and_every_subject_has_a_template` | ⚠️ ✅ The column is `subject`, not `entity_kind` |
| 1.2 | `cms_placement`: zone, block, variant, order, heading, start and end dates, `is_active`, plus personalisation columns (`replaces_placement_id`, experience, learning states, confidence range, priority) | 058; `CmsPlacement` | `test_composer_model.py::test_placements_are_numbered_and_ordered_within_each_zone`; `api/tests/test_intent.py` (replacements) | ✅ |
| 1.3 | `cms_slot_fill` with the sources `text`, `entity`, `query`, `picked` and `recommend`; `config` JSON checked by Pydantic | 058; the fill rules in `src/admin/app/fill_rules.py`, shared by the admin and the API | `test_composer_model.py::test_text_must_fit_the_slot`, `…test_a_source_must_suit_the_slot_type`, `…test_queries_match_their_slot_and_page`, `…test_every_seeded_composition_passes_the_fill_rules` | ✅ |
| 1.4 | `cms_slot_pick`: an ordered list with exactly one of item, contributor or category | 058 | `test_composer_model.py::test_hand_picked_lists_point_at_the_right_things` | ⚠️ ✅ Review instead of category: picks are items, gurus or reviews. Dance forms are items (`collection` of kind `category`) |
| 1.5 | Fill in the blocks and slots left open in open questions 34 and 35; add the new blocks, 19 in all | 058 seed | `test_composer_model.py::test_block_slots_and_variants_hang_together`; web `blocks.test.tsx` "has a component for every block in the composer seed" | ✅ |
| 1.6 | `eng_events.placement_id` | 058 (`ALTER TABLE eng_events`) | `db/tests/test_ddl.py` (the schema applies) | ✅ (nothing writes it yet: tracking is out of scope) |
| 1.7 | A baseline composition for every page, so the site works straight after migrating | 058 seed | `test_composer_model.py::test_every_seeded_composition_passes_the_fill_rules`, `…test_the_decision_and_orientation_zones_are_never_empty`; `api/tests/test_compose.py::test_every_fixed_page_composes_on_an_empty_site_with_its_first_and_last_step` | ✅ |
| 1.8 | ADR-009, "compositions are data" | `studio/docs/adr-log.md` (ADR-009) | n/a | ✅ |
| 1.9 | Mudras (plan question 4) | 058 seeds the 52 mudras as drafts; mudra and mudra group templates | `test_composer_model.py::test_the_52_mudras_are_seeded_once_each_as_drafts`; `test_compose.py::test_mudra_pages_once_published` | ✅ Three mudras have no meaning yet (O9) |

### 2. The site API (`src/api`)

| # | Requirement | Evidence | Test | |
|---|---|---|---|---|
| 2.1 | A separate process with its own read-only database user | `src/api/site_api/` (FastAPI, `SITE_API_DATABASE_URL`); `natya_readonly` (SELECT only) in `src/infra/ec2/README.md` | **Fixed in this step:** CI's `admin-mysql` job now creates `natya_readonly`, checks it cannot write, and composes every page and the sitemap as that user. Before, it used `natya_app`, which can write | ✅ (runs in CI) |
| 2.2 | Reuses the admin's SQLAlchemy models | `site_api/content.py` imports `app.models` | every API test | ✅ |
| 2.3 | Contracts exported as JSON Schema and shared with the website | `site_api/contract.py`; `src/api/contract/compose.schema.json`, `sitemap.schema.json`; `src/web/src/lib/contract.gen.ts` | `api/tests/test_contract.py` (5 tests: the file matches the models, every response fits); `npm run contract:check` | ✅ |
| 2.4 | Context: path → template + subject; 404 when unpublished, hidden or switched off | `site_api/composer.py` (`resolve`, `NotFound`) | `test_compose.py::test_an_unknown_address_is_not_found`, `…test_a_draft_class_and_an_unpublished_guru_are_not_found`, `…test_a_class_not_yet_published_or_already_withdrawn_is_not_found`, `…test_an_inactive_template_is_not_found` | ✅ |
| 2.5 | Intent: `IntentProvider`; `NoIntent`; a mock with 6 visitor states | `site_api/intent.py`; `SITE_API_INTENT=mock`; `GET /api/visitor-states` | `test_intent.py::test_the_six_states_cover_every_depth_and_mixed_signals`, `…test_mock_gives_a_new_visitor_for_an_unknown_visit_and_no_intent_knows_nobody`, `…test_the_visitor_states_endpoint_lists_the_six` | ✅ |
| 2.6 | Selection: replacements, skip and promote (decision zone at ≥ 0.65) | `composer.py` (`Personaliser`) | `test_intent.py::test_a_replacement_takes_its_baselines_place_and_keeps_the_zone`, `…test_a_replacement_must_match_…`, `…test_the_highest_priority_replacement_wins`, `…test_a_block_that_does_not_suit_the_visitor_is_left_out_of_a_skippable_zone`, `…test_full_intent_moves_the_decision_zone_up_after_orientation`, `…test_below_full_the_zones_keep_their_order` | ✅ |
| 2.7 | Variants by confidence band and learning state | `composer.py` | `test_intent.py::test_a_personalised_variant_wins_for_a_visitor_it_suits` | ✅ |
| 2.8 | Slots: a resolver for each source; fallback for a required slot; an empty block dropped | `composer.py` (`SlotFiller.fill`, `fallback`), `content.py` (`Hydrator.load`, `resolve_filters`, listings) | `test_compose.py::test_the_hero_picture_falls_back_to_the_default_when_the_page_has_none`, `…test_a_block_whose_required_list_is_empty_is_left_out`, `…test_a_listing_stays_even_when_it_has_no_results`, `…test_picked_content_that_is_not_live_is_dropped`, `…test_a_class_page` (entity, query), `…test_an_upcoming_workshop_is_featured_and_a_past_one_is_not` | ✅ |
| 2.9 | Unknown or switched-off blocks | `composer.py` (placements join active blocks only); website `UnknownBlock` | **Added in this step:** `test_compose.py::test_a_switched_off_block_or_placement_is_left_out`; web `blocks.test.tsx` "marks a block it doesn't know…" | ✅ |
| 2.10 | Button style from `cms_cta_style` by confidence | `composer.py` (main buttons, one sticky) | `test_intent.py::test_main_buttons_follow_confidence`, `…test_only_one_sticky_button_on_a_page`, `…test_a_class_page_promotes_the_enrol_panel` | ✅ |
| 2.11 | `GET /api/compose` and `GET /api/sitemap` | `site_api/main.py`, `site_api/sitemap.py` | `test_compose.py` (27 tests), `test_sitemap.py` (3) | ✅ |
| 2.12 | `GET /api/nav` | none. The menu is defined in code (ADR-004, as the plan's own shell line says) | `header.test.tsx` | ⚠️ Not built, not needed |
| 2.13 | `GET /api/search` | Search is the `/search` page through `/api/compose?path=/search&q=…` (listing block) | `test_compose.py::test_search_finds_classes_and_gurus_and_puts_title_starts_first` | ⚠️ Done through compose instead |
| 2.14 | Batching: one round for each content type, aimed at 500 ms p95 | `content.py` `Hydrator.load` (the page's cards fetched together, one query per table); listings one query each | Covered by behaviour, not timing | ⚠️ No measured p95 (O4) |
| 2.15 | CDN caching when there is no visitor | `main.py` (`Cache-Control: public…`; private with a visit or preview) | `test_compose.py::test_a_page_without_a_visit_is_cached_publicly`, `…test_a_visit_gets_the_neutral_page_and_is_not_cached`; `test_intent.py::test_compose_with_a_visit_is_never_cached` | ✅ |
| 2.16 | Plan tests: resolvers, skip and promote, replacement, unknown or inactive blocks, required slot empty, schema snapshot | as in 2.6 to 2.9 and 2.3 | as listed | ✅ |

### 3. The website (`src/web`)

| # | Requirement | Evidence | Test | |
|---|---|---|---|---|
| 3.1 | Next.js App Router, TypeScript, Tailwind | `src/web/package.json`, `src/web/src/app/` | typecheck; build | ✅ |
| 3.2 | shadcn and Zod | Not used: the contract types are generated from the JSON Schema and checked against the API by test (step 3a's decision) | `contract:check`; `api/tests/test_web_fixtures.py` | ⚠️ Documented change |
| 3.3 | Tokens from the mockup (colours, fonts) | `src/web/src/app/globals.css` (`--color-brand-*`), `src/web/src/app/layout.tsx` (Plus Jakarta Sans and Inter) | build | ✅ The pink is darkened to #d81b60 for WCAG AA (decision D1) |
| 3.4 | UI primitives: Button (5 styles), Card, Badge, Rating, Price, Image, VideoPlayer, Accordion, Carousel, Tabs, Breadcrumb | `src/web/src/components/ui/`: Button, CardView, Picture, RichText, Section, Stars; video, price and carousel inside the blocks | `blocks.test.tsx`, `pages.test.tsx`, `lib.test.tsx` | ⚠️ Fewer separate files than listed (O6) |
| 3.5 | The 8 layouts | Each block renders its layout; `layout` and `variant` arrive on every block | `blocks.test.tsx` | ✅ |
| 3.6 | 19 blocks and a registry with an `UnknownBlock` fallback | `src/web/src/components/blocks/registry.tsx` (19 slugs; `conversation_prompt` renders nothing until the agent exists) | `blocks.test.tsx` "has a component for every block in the composer seed", "marks a block it doesn't know…" | ✅ |
| 3.7 | ComposeService with http and mock versions (fixtures for the 6 states) | `src/web/src/lib/api.ts` (http); fixtures `src/web/tests/fixtures/` produced by the API (`test_web_fixtures.py`); the 6 states come from the API's mock (`/visitor`) | `pages.test.tsx`, `visitor.test.tsx` | ⚠️ The 6-state mock is in the API, not in website fixtures (O7) |
| 3.8 | Shell: header, mega menu, footer | `src/web/src/components/layout/` | `header.test.tsx` | ✅ |
| 3.9 | One `[[...path]]` route | `src/web/src/app/[[...path]]/page.tsx` | `pages.test.tsx` | ✅ |
| 3.10 | Lint rule: blocks may not import services or composer | **Added in this step:** `src/web/tests/boundaries.test.ts` fails if a file in `components/blocks` or `components/ui` imports `@/lib/api`, `@/lib/preview`, `@/lib/visitor`, `@/lib/seo`, `@/app/…`, `next/headers`, `next/navigation`, `next/server` or the layout shell. It was checked by adding a bad import to `Hero.tsx`, which made it fail | `boundaries.test.ts` | ✅ (a test, as the app has no ESLint setup) |
| 3.11 | `npm run build` in CI in place of the old React and HTML jobs | `.github/workflows/ci.yml` jobs `web` (install, contract, typecheck, tests, build) and `site` (build + demo API + `site_check.py`) | CI | ⚠️ ✅ The old `react` and `html` jobs are still there (O1) |
| 3.12 | 14 fixed pages: Home, Dance classes, Beyond Dance, Workshops, Free, Music, Gurus, Shop, Latest, About, Contact, Photo gallery, Video gallery, Search | seeded templates; CI composes each on MySQL | `test_compose.py::test_every_fixed_page_composes_on_an_empty_site_with_its_first_and_last_step`; `test_site_check.py`; `pages.test.tsx` | ✅ (plus Mudras) |
| 3.13 | Subject templates: Class, Guru, Dance form, Free video, Album, Product, Article, Page, Gallery | templates 16 to 28 (plus video, collection, mudra, mudra group) | `test_compose.py::test_a_class_page`, `…test_a_guru_page_…`, `…test_a_dance_form_page_…`; `pages.test.tsx` "pages in detail" (guru, dance form, album, collection, gallery, article, product, video); `test_sitemap.py::test_every_listed_page_composes_at_its_own_address` | ✅ |
| 3.14 | SEO and redirects (from step 3b): title, description, canonical, robots, JSON-LD, sitemap, redirect to `canonical_path` | `src/web/src/lib/seo.ts`, `src/app/sitemap.ts`, `robots.ts` | `seo.test.ts`; end-to-end check | ✅ **Fixed in this step:** see F1 and F2 |

### 4. Admin: composing pages

| # | Requirement | Evidence | Test | |
|---|---|---|---|---|
| 4.1 | "Page layouts" under `/site`, using the site permission | `src/admin/app/routes/layouts.py`, `app/layouts.py` | `admin/tests/test_layouts.py::test_every_layout_and_every_block_on_it_opens`, `…test_looking_is_allowed_but_changing_needs_the_permission` | ✅ |
| 4.2 | The list of templates | `/site/layouts` | same | ✅ |
| 4.3 | 7 zones; placements to add, reorder, schedule and switch off | `/site/layouts/{id}` | `test_layouts.py::test_adding_ordering_and_switching_off_blocks`, `…test_a_zone_that_must_have_a_block_keeps_one`, `…test_a_page_is_switched_off_and_on` | ✅ |
| 4.4 | A slot form for each source: text, subject field, query builder, picks with search | `layout_placement.html` | `test_layouts.py::test_the_teams_own_words_are_saved_and_checked`, `…test_a_button_needs_a_safe_link`, `…test_a_rule_is_checked_before_it_is_saved`, `…test_entity_fields_are_offered_only_where_they_fit`, `…test_a_hand_picked_list`, `…test_only_what_suits_the_slot_can_be_picked`, `…test_clearing_a_required_slot_without_a_default_is_refused`, `…test_a_picture_uploaded_from_the_computer_fills_a_media_slot`, `…test_a_picture_already_on_the_site_can_be_found_and_chosen` | ✅ |
| 4.5 | An audit log of every change | `audit(...)` calls in `app/layouts.py` (`layout.template`, `layout.placement.add`, `layout.placement`, `layout.placement.move`, fills and picks) | **Added in this step:** `test_adding_ordering_and_switching_off_blocks` now checks the `log_admin_actions` rows and who made them | ✅ |
| 4.6 | A Preview link that opens the site with a signed token, so drafts can be seen | `app/preview_token.py`, `app/site_preview.py`, `/site/layouts/{id}/preview`; API `preview=` param; website `/preview` | `admin/tests/test_preview_token.py` (5), `test_layouts.py::test_with_previews_set_up_the_preview_shows_drafts_through_a_signed_link`; `api/tests/test_preview.py` (9); web `preview.test.tsx`; end-to-end check | ✅ |
| 4.7 | Personalised placements hidden in the admin | The layout screens list baseline placements only (`replaces_placement_id IS NULL`) | `test_layouts.py::test_a_zone_that_must_have_a_block_keeps_one` (filters them) | ✅ Editing them is (b), see O8 |

### 5. Order of work and scope

| # | Requirement | Evidence | |
|---|---|---|---|
| 5.1 | Steps 1 to 6 done in order | `docs/composer-progress.md` (1, 2, 3a, 3b, 4, 5, 6a, 6b all Done) | ✅ |
| 5.2 | Out of scope (sign-in, cart, checkout, player, account pages, tracking, the real intent engine, the agent, deployment) left alone | Cart links (`/cart?add=…`) point at a page that does not exist yet; nothing tracks visits | ✅ |

## End-to-end check

`.github/scripts/composer_e2e.py`, run against the three apps on one SQLite database (seed plus demo site), with
the admin on :8000 (`PREVIEW_SECRET` set, `SITE_URL` set to the website), the site API on :8101 (the same secret)
and the built website (`next start`) on :3001. The page is a new page in the pages tree (`/pages/new`; Page layout,
route `/pages`). That is the quickest subject to take from draft to live: a class needs a live video and a price
first.

| Step | Checks | |
|---|---|---|
| Sign in to the admin (PIN from the log) | signed in | ✅ |
| **Create** a page, then **edit** it (summary, body) | "Page saved. It is not live until you publish it."; "Saved." | ✅ |
| The draft is not public | `GET /api/compose` → 404; website without a cookie → 404 | ✅ |
| **Preview with the signed link** | the admin's layout preview gives "Open the preview on the site" pointing at the website's `/preview`; the API composes the draft with the token; `/preview` → 303 with the `ns_preview` cookie; the page shows the preview bar and the title, and is `noindex` | ✅ |
| **Publish** | "Published. It is live on the site." | ✅ |
| **`GET /api/compose`** | 200; `canonical_path` `/pages/<slug>`; title in the spec; 3 blocks; listed by `/api/sitemap` | ✅ |
| **Renders on the site, with the right SEO** | 200; `<title>` has the page title; meta description is the summary typed in the admin; `<link rel="canonical" href="https://www.natyasutra.com/pages/<slug>">`; no `noindex`; one h1 with the title; JSON-LD (`WebPage`); no preview bar; the body text; `/sitemap.xml` lists it | ✅ |
| **Redirects** | slug in capitals → 308 to the canonical address; trailing slash → 308 | ✅ |
| Unpublish | `GET /api/compose` → 404 again | ✅ |

Result: **30 of 30 checks pass**, with no tracebacks in the admin or API logs. Timing notes:

- The website caches each compose answer for 60 s, 404s included. A page published within a minute of being asked
  for may 404 for up to a minute. Here it showed at once: the earlier 404 had been answered without the cache.
- The website caches the sitemap for 600 s (`src/web/src/lib/api.ts`), so a new page reaches `/sitemap.xml`
  within 10 minutes. `/api/sitemap` lists it at once. In the final run it appeared after 420 s, because the
  previous run had just filled the cache.

The first run found two failures (28/30), fixed as F1 and F2.

## Fixed in this step

| # | Gap | Fix | Test |
|---|---|---|---|
| F1 | **A slug typed in capitals was a 404, not a redirect**, on any case-sensitive database. The website's redirect to `canonical_path` could never fire for it. MySQL's default collation hid this; SQLite showed it in the end-to-end check | `site_api/content.py` `load_entity`: if the exact slug finds nothing and it has capitals, it looks up the lower-case slug. The page's `canonical_path` then differs, so the website answers 308 | `test_compose.py::test_a_slug_typed_in_capitals_finds_its_page_with_the_lower_case_canonical_address`; end-to-end check |
| F2 | **No JSON-LD** on pages other than home, class, guru and article (pages tree, dance forms, listings, about…) | `src/web/src/lib/seo.ts`: every other page gets `WebPage` (name, description, url, image, `isPartOf` the site). Decision D4, `Product` JSON-LD, is unchanged | `seo.test.ts` "describes the organisation, classes, gurus, articles and every other page" |
| F3 | **The API was tested on MySQL as `natya_app`**, a user that can write, though the plan asked for a read-only user | CI `admin-mysql`: new `natya_readonly` (SELECT only, as in `infra/ec2/README.md`); a check that it cannot write; the compose and sitemap step runs as it. `src/api/README.md` now names that user | CI |
| F4 | **No rule kept blocks free of services**: the plan asked for a lint rule | `src/web/tests/boundaries.test.ts` | itself; checked to fail on a bad import |
| F5 | **No test that a switched-off block or placement is left out** (a test the plan listed) | new API test | `test_compose.py::test_a_switched_off_block_or_placement_is_left_out` |
| F6 | **No test that layout edits reach the audit log** | assertions added | `test_layouts.py::test_adding_ordering_and_switching_off_blocks` |
| F7 | **The end-to-end check wasn't repeatable** | `.github/scripts/composer_e2e.py`, runnable against any running admin, API and website | it is the check |

## Still open

Bigger gaps and changes from the plan, for you to decide or schedule:

| # | Item | Why it's open |
|---|---|---|
| O1 | **`src/react`, `src/html` and their CI jobs (`react`, `html`) are still there.** The plan proposed deleting them and replacing their jobs with `npm run build` | Plan question 3 was never answered. The `web` and `site` jobs already build and check the website. Deleting is one commit once you say yes |
| O2 | **`058` has not been applied on dev**; it has run on MySQL only in CI | Needs the checks in the progress file ("Before applying `058` on dev": `cnt_site_page` addresses) |
| O3 | **`site/defaults/hero.webp` is not uploaded** to the site's storage | Every hero without its own picture falls back to it |
| O4 | **No measured 500 ms p95** for composing a page | Batching is in place, but nothing times it. It needs real data on MySQL (dev, after O2) and a small load script |
| O5 | **The end-to-end check is not in CI** | It needs the admin, the API and the built website on one database. The `site` job already runs the API and the website; adding the admin (SQLite seed plus a superadmin) would make it run on every push |
| O6 | **UI primitives**: Badge, Rating, Price, VideoPlayer, Accordion, Carousel, Tabs and Breadcrumb are not separate components; they live inside the blocks that use them (Stars is Rating) | Nothing needs them separately yet. Split them out when a second user appears |
| O7 | **The 6 visitor states are mocked in the API**, not as website fixtures | It shows the real composer at work (`/visitor`). Website tests use API-produced fixtures for the neutral pages only |
| O8 | **Editing personalised placements in the admin** (b, from 6a and 6b) | The plan kept them hidden until intent exists. Today they can be made only in the database |
| O9 | **Three mudras have no meaning** in the seed | Content, for the team |
| O10 | **Sticky and floating buttons not yet looked at on a real phone** | No browser or device here; checked from the code and the rendered HTML only |
| O11 | **`/api/nav` and `/api/search`** were not built (2.12, 2.13) | Not needed: the nav is in code (ADR-004), and search goes through compose. Remove them from the plan or build them if another client needs them |
| O12 | **Decisions waiting for you** (from step 4): the darker pink (D1); filtered listings not indexed (D2); paid lesson videos in the sitemap (D3); `Product` JSON-LD (D4); guru addresses (D5); mudras seeded as drafts (D6) | Yours to answer |
