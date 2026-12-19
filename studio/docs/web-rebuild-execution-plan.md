# Website rebuild: execution plan

Status: **Proposed. Not started.** Nothing runs until the product owner says GO.
Date: 2026-12-19. Companion: `web-rebuild-implementation-plan.md` (structure, HLD, LLD, ADRs).

This plan has three parts: the mission (what and why), the execution (which agents do what, in which order, with
which gates), and the test plan (how we prove each goal is met).

---

## 1. Mission

Rebuild the public website in `src/web` so that it is a faithful, well-structured, tested and secure build of the
static mockup in `studio/mockup/appnatyasutra`.

### 1.1 Goals

| # | Goal | Measured by |
|---|---|---|
| a | The app looks and feels like the mockup: a very close visual match. Media and images may differ. | Screenshot comparison at 3 widths on all 29 mockup pages, with a per-page pixel budget (section 4.3). Interaction checks for the mockup's scripted behaviours (menus, players, filters, carousels). |
| b | Structured as Next.js (App Router, server components by default) with Tailwind for the HTML. | Structure tests (section 4.2), `next build` output, review against the implementation plan. |
| c | Styling is out of the components and independent of them. | A test fails if a component contains Tailwind utility classes or inline styles. A restyle is possible by editing `src/web/src/styles/` only (proved by test, section 4.2). |
| d | A few well-defined, configurable components instead of one per scenario. | 15 block components (serving 18 block slugs) and 6 primitives become 9 patterns and 8 primitives (implementation plan, section 5). A test fails if a new block needs a new component rather than configuration. |
| e | Very well structured code. Component definitions and service definitions live separately. | Layer-boundary tests (components never import services or the API client). Review checklist (section 4.8). |
| f | Fully tested. | Coverage gates, the test pyramid in section 4, and a goal-to-test traceability matrix (section 4.9). |
| g | All security holes plugged. | Security test suite, an adversarial review, dependency audit, header and CSP checks (section 4.6). |
| h | Best practices and performance. | Performance budgets enforced in CI (section 4.7). |
| i | An elegant, understandable code base. | File size and complexity limits, naming rules, a README per layer, a reviewer who has not seen the code (section 4.8). |

### 1.2 Scope

**In scope**

- All 29 mockup pages are reachable in the app. Pages with database content are dynamic. Static pages (privacy
  policy, terms) are served from CMS pages.
- Streaming of HTML, data and media where possible.
- Removal of unnecessary files from `src` (listed and shown to the product owner before deletion).
- The mockup's CSS stays in `studio/mockup`. It is a read-only reference.

**In scope, needs the product owner's decision (section 6)**

- 10 mockup pages have no matching page template today (the mockup page report,
  `studio/docs/mockup-page-report.html`). Covering them needs a data migration and seeds in `src/db` and the
  API, not only website code.
- Sign-in and sign-up pages: the user interface only, or working authentication.

**Out of scope**

- Cart, checkout, the learning player's progress tracking, account pages, real intent and recommendation engines.
- Changes to the admin application.
- Changing the existing API contract for pages that already work. New fields or templates are additions, made
  through the contract check (`npm run contract:check`).

### 1.3 What exists today (facts the plan relies on)

- `src/web` is Next.js 15, React 19, Tailwind 4, TypeScript. One catch-all route renders any path from
  `GET /api/compose`. Blocks are chosen by `block_slug` in `components/blocks/registry.tsx`.
- 15 block component files (serving 18 block slugs), 6 UI primitives and 6 layout files: 1,065 lines. 213 `className` uses. No inline styles.
- Tokens are already in `globals.css` (66 lines), taken from the mockup.
- SEO, preview and visitor cookies, redirects from `canonical_path`, and the sitemap work and are tested
  (`tests/`, 8 test files, 28 fixtures).
- The mockup: 29 HTML pages, 15 scripts (3,474 lines), 4 hand-written CSS files (about 158 KB) plus a Tailwind
  build. Of the 29 pages, 18 match a template, 4 probably match, 10 are not confirmed or not covered.
- Not covered or not confirmed (from the page report):

  | Mockup page | Gap |
  |---|---|
  | beginners-level-page | A class listing filtered by level. No template. |
  | programmes-listing-page | Courses grouped by level. Needs a grouped listing. |
  | dance-form-listing-page | `/art-forms` is a subject route. There is no listing page. |
  | preview-video-page, preview-video-detail-page | No template. |
  | media-page | The mockup does not say which items it lists. |
  | testimonial | A page of testimonials. No template. |
  | sign-in-page, sign-up-page | The composer has no account pages. |
  | sitemap | A readable sitemap. The app has `sitemap.xml` only. Can be built from `/api/sitemap`. |

---

## 2. Principles that govern the work

1. **Evidence before claims.** A goal is met when its test passes in CI, not when an agent says so.
2. **Measure the gap first.** Phase 0 produces a baseline: today's screenshot diff, bundle sizes, coverage. Every
   later number is compared with it.
3. **One owner per directory.** Agents never edit the same files (section 3.3).
4. **Small, reversible steps.** Each phase ends on a green gate and could be committed alone. Commit and push only
   when the product owner's message contains `#commit-push`.
5. **Nothing is deleted without being listed first.**
6. **The API contract is a boundary.** The website reads it. Changes go through the contract check.

---

## 3. Execution

### 3.1 Phases

```
Phase 0  Understand and measure      (parallel: A1, A2)          Gate 0
Phase 1  Foundation                  (A3, A7 start)              Gate 1
Phase 2  Components and services     (parallel: A4, A5)          Gate 2
Phase 3  Pages, routing, streaming   (A6, A7 finishes)           Gate 3
Phase 4  Hardening                   (parallel: A8, A9)          Gate 4
Phase 5  Cleanup and verification    (A10, then orchestrator)    Gate 5 (done)
```

| Phase | Purpose | Exit gate (all must hold) |
|---|---|---|
| 0 | Inventory the mockup, build the screenshot harness, record the baseline. | Inventory covers 29 pages and 15 scripts. The harness runs on 3 pages. Baseline report written. Headless browser confirmed to run (risk R1). |
| 1 | Tokens and style layer, layout shell, security headers and CSP, image and media loaders, layer-boundary tests. New API templates drafted. | Typecheck, unit tests, build green. Header, footer and one sample page match the mockup within budget. Boundary and style-purity tests pass. |
| 2 | The 9 patterns and 8 primitives, each with its component definition, style file, service and tests. | Every pattern has a component, a service and a style file, and passes its tests. Coverage at or above target for these layers. Old blocks still render until Phase 3 switches the registry. |
| 3 | The registry maps blocks to patterns. All 29 pages work. Streaming is on. New templates are in the API and fixtures. | All 29 pages render. Parity budget met on all 29 pages at all 3 widths. Contract check green. Streaming tests pass. |
| 4 | Security review and fixes. Accessibility, performance and coverage closing. | No open high or medium security findings. Accessibility has zero serious or critical violations. Performance budgets met. Coverage gates met. |
| 5 | Remove files listed in the cleanup list (after approval). Independent verification against every goal. Documentation and ADR log updated. | The verifier's report shows every goal's test passing. Cleanup approved and done. Docs updated. |

### 3.2 Agents

The orchestrator (the main session) plans, assigns, merges and runs the gates. It does not count against the
limit. At most 10 agents exist in total, and at most 4 run at the same time to limit merge conflicts. Each agent is
briefed with its goal, the files it owns, what it must not touch, the gate it works toward and the documents to
read.

| ID | Agent | Phase | Responsibility | Owns (may edit) | Delivers |
|---|---|---|---|---|---|
| A1 | Mockup analyst | 0 | Read all 29 pages, 15 scripts, 4 CSS files. List the repeated sections, per-page structure, scripted behaviours and the design tokens in use. Propose which sections become which pattern. Read only. | `studio/docs/web-rebuild/` (new, docs only) | `inventory.md`, `patterns-map.md`, `behaviours.md`, token table |
| A2 | Parity harness engineer | 0, 3 | Playwright setup, static server for the mockup, demo API content that matches the mockup's text, media placeholders, the diff tool, thresholds, and a CI job. | `src/web/e2e/`, `src/web/playwright.config.ts`, `src/api/tools/parity_fixtures.py` | Harness, baseline report, per-page budgets, CI job |
| A3 | Foundation engineer | 1 | Tokens, style layer, layout shell (header, nav, footer, back to top), client islands for the nav, media loader, security headers and CSP, boundary and style-purity tests. | `src/web/src/styles/`, `src/web/src/app/layout.tsx`, `src/web/middleware.ts`, `src/web/next.config.ts`, `src/web/src/ui/shell/`, `src/web/tests/architecture/` | The foundation, passing Gate 1 |
| A4 | Pattern engineer, content | 2 | Hero, Collection (with Card), Prose, Cta, Form patterns: definition, style file, service, tests. | `src/web/src/ui/{hero,collection,card,prose,cta,form}/`, matching `services/` and `styles/components/` files | 5 patterns |
| A5 | Pattern engineer, media and detail | 2 | MediaStage (players, galleries, carousels, streaming), Detail, Outline, Quotes: definition, style, service, tests. Converts the mockup's player and carousel scripts into typed client islands. | `src/web/src/ui/{media-stage,detail,outline,quotes}/`, matching `services/` and `styles/components/` files | 4 patterns |
| A6 | Page and routing engineer | 3 | The registry (block to pattern and configuration), page assembly, Suspense and streaming, the new routes (sign-in, sign-up, readable sitemap, legal pages), error and not-found pages, SEO kept. | `src/web/src/app/`, `src/web/src/bindings/`, `src/web/src/lib/` | All 29 pages |
| A7 | Backend gap engineer | 1, 3 | Only if approved (decision D1). Migration 059 for the missing templates and their placements, seeds, API tests, contract additions, demo data. | `src/db/ddl/059_*.sql`, `src/db/seed*`, `src/api/` | New templates and data. Contract check green. |
| A8 | Security reviewer | 4 | Adversarial review of the whole `src/web`. Writes failing tests for every finding first, then fixes them, then re-checks. Dependency audit. | `src/web/tests/security/`, fixes in any file but only after the owner agent has finished | Findings log, tests, fixes |
| A9 | Test and quality engineer | 4 | Close coverage gaps, accessibility tests (axe), performance budgets (Lighthouse CI, bundle limits), the traceability matrix. | `src/web/tests/`, `src/web/lighthouserc.json`, CI workflow | Gates enforced in CI |
| A10 | Independent verifier | 5 | Runs every gate from a clean checkout. Checks each goal against the traceability matrix. Reviews the code as a newcomer. **Edits nothing.** | none | `web-rebuild-verification.md` |

#### Why this split

- A1 and A2 start first because every later number depends on them.
- A4 and A5 split by directory, so they never edit the same file.
- A8 and A10 are independent of the authors. They are given the code and the goals, not the authors' conclusions.
- A7 is separate because its changes are outside `src/web`.

### 3.3 Rules for working in parallel

- **File ownership** is the table above. An agent that needs a change in another owner's file asks the
  orchestrator.
- **Shared contracts first.** A3 publishes the pattern interfaces (`src/web/src/ui/types.ts`) at the start of
  Phase 1, so A4 and A5 build to a fixed shape.
- **Worktrees.** Agents that edit files run in their own git worktrees and the orchestrator merges in the order
  A3, A4, A5, A6, A7, A8, A9. A failing gate blocks the merge.
- **No commits** unless the product owner's message contains `#commit-push`. Work stays in the working tree.
- **Each agent's final report** states what it changed, which tests it ran with the real output, what it did not
  do, and what it is unsure about.

### 3.4 Risks

| # | Risk | Likelihood | Mitigation |
|---|---|---|---|
| R1 | No headless browser can be installed here (none is on the path now). The parity gate cannot run. | Medium | Phase 0 installs Playwright's Chromium first (the npm registry is reachable). If it fails, stop and tell the product owner before any other work. |
| R2 | Screenshot comparison is noisy: fonts, animation, media, and text that differs from the mockup. | High | Fixtures copy the mockup's text. Media becomes fixed placeholders in both. Animations are disabled. Fonts are self-hosted and waited for. Per-page budgets are set from the baseline. |
| R3 | Covering 10 uncovered pages needs backend changes the product owner has not yet approved. | High | Decision D1. Until it is made, those pages are planned and built on fixtures only. |
| R4 | The mockup's scripts (3,474 lines of imperative JavaScript) are re-implemented, and behaviour is missed. | Medium | A1 lists each behaviour. A5 turns each into a typed client island with an interaction test. |
| R5 | "Fully tested" and "all holes plugged" cannot be proved in the absolute. | Certain | The report states what was checked, what was not, and the residual risk. |
| R6 | The latest-news pages are 31,000 to 36,000 px tall. | Certain | Paginated listings and streamed HTML (implementation plan, ADR-016). |
| R7 | Parallel agents conflict. | Medium | Directory ownership, worktrees, ordered merges. |

---

## 4. Test plan

### 4.1 The pyramid

| Layer | Tool | What | Where |
|---|---|---|---|
| Static | `tsc --noEmit`, ESLint (new), Prettier check | Types, lint rules for the architecture, formatting | CI, pre-merge |
| Unit | Vitest | Services (API block to view model), pure helpers, style variant maps, URL and HTML sanitizers | `tests/unit/` |
| Component | Vitest, Testing Library | Each pattern renders every configuration and variant, with keyboard and screen-reader roles | `tests/components/` |
| Architecture | Vitest (file and import scans) | Layer boundaries, style purity, file size limits, naming | `tests/architecture/` |
| Contract | Existing `npm run contract:check` and fixtures | Types match the API schema. Every fixture validates against it. | existing |
| Route | Vitest with fixtures | Every path renders, 404s, redirects from `canonical_path`, preview and visitor cookies, SEO output | `tests/routes/` |
| Visual parity | Playwright, pixelmatch | Each mockup page against the app page, 3 widths | `e2e/parity/` |
| Interaction | Playwright | Menus, players, filters, carousels, forms against the mockup's behaviour list | `e2e/interaction/` |
| Accessibility | axe-core in Playwright | Zero serious or critical violations on every page | `e2e/a11y/` |
| Performance | Lighthouse CI, bundle analysis, streaming timing | Budgets (section 4.7) | `e2e/perf/`, CI |
| Security | Vitest, Playwright, `npm audit` | Section 4.6 | `tests/security/` |
| End to end | Existing whole-site CI job, extended | Demo API and built website, all 29 pages | CI `e2e` job |

### 4.2 Structure and styling tests (goals b, c, d, e)

These run as ordinary tests, so structure rules cannot drift.

- **Style purity (c).** No `.tsx` file in `src/web/src/ui` or `src/web/src/app` has a `style` attribute, or a
  `className` value that is not in the list of semantic class names defined in `src/web/src/styles/components/`.
  The check parses the JSX.
- **Restyle test (c).** A test copies the app, changes three tokens (colour, font, radius) in `styles/tokens.css`
  only, builds, and checks that the rendered CSS changed and that no `.tsx` file changed.
- **Layer boundaries (e).** Components in `src/web/src/ui` import nothing from `services/`, `bindings/`,
  `lib/api.ts` or `next/headers`. Services import nothing from `ui/`. Only `bindings/` and `app/` import both.
- **Few components (d).** The test lists the directories in `src/web/src/ui` and fails above 9 patterns and 8
  primitives. Every block slug in the API contract must map to a pattern plus a configuration, never to a
  one-off component.
- **Size and clarity (i).** No file over 200 lines, no function over 40 lines, cyclomatic complexity of 10 or
  less (ESLint), no `any`, no default exports apart from Next's required ones.

### 4.3 Visual parity (goal a)

**Method**

1. The mockup is served from `studio/mockup/appnatyasutra` by a static server. The app is served from the built
   website with the demo API.
2. The demo API uses **parity fixtures**: for each of the 29 pages, content with the same text as the mockup,
   extracted from the mockup's HTML by a script. Without this the two pages say different things and a pixel
   comparison tells us nothing.
3. In both, every image request is answered with the same fixed placeholder of the right size, and videos with a
   fixed poster frame. This is how "media may differ" is handled.
4. Animations and transitions are disabled, the carets are hidden, the clock is frozen and fonts are loaded before
   the shot.
5. Each page is shot at **1440, 768 and 390 px** wide, full page.
6. `pixelmatch` compares the shots. Differences are reported per page as a percentage of pixels, and a diff image
   is saved.

**Budgets**

| Check | Budget |
|---|---|
| Pixels that differ, per page and width | At or below 2.0 %, tightened to the best measured result less a margin after Phase 3 |
| Page height difference | At or below 1 % |
| Landmark boxes (header, nav, hero, each section, footer) | Position and size within 8 px |
| Computed styles of tokens (heading colours, font families, button radius) | Equal |

The 2 % figure is a starting point. A2 sets real budgets from the Phase 0 baseline, and the product owner
approves them at Gate 0. A page that fails gets a diff image and an assigned fix, not a larger budget.

**Interaction checks.** From A1's behaviours list: navigation dropdowns and the mobile menu, back to top, the class
curriculum accordion, the class, free-video and preview-video players, the guru's class and path tabs, the popular
class filter, the search and listing filters, the sign-in and sign-up forms. Each has a test in the app and, where
useful, the same steps run against the mockup to confirm the expected behaviour.

### 4.4 Dynamic pages (goal a, scope)

For each of the 29 pages the test records: its path, its template, the data it needs, whether it is static or
dynamic, and a test that changes the data in the fixture and sees the page change. A static page shown from a
fixture that does not change is a failure. The sitemap page is checked against `/api/sitemap`.

### 4.5 Streaming (scope)

- **HTML.** A test with a slow listing block checks that the first bytes of the page (header, hero) arrive before
  the slow block resolves (time to first byte of each chunk), and that the final HTML is complete.
- **Media.** Videos are served with `Range` requests. A test checks that a request for the middle of a video
  returns `206`, and that the player does not download the whole file at load (`preload="metadata"`).
- **Data.** Long listings (news, classes) load page by page. A test checks the page size and that the next page
  streams in without a full reload.
- **Failure.** A block that fails to load shows its fallback and does not stop the rest of the page.

### 4.6 Security (goal g)

The reviewer A8 writes a failing test for each finding first. The checklist, each with a test:

| Area | Checks |
|---|---|
| Content rendering | Rich text goes through one sanitizer with an allowlist. Tests with script tags, `javascript:` and `data:` URLs, event handlers, SVG scripts, CSS expressions, nested tags and malformed HTML. No `dangerouslySetInnerHTML` outside that one component (ESLint rule). |
| URLs | Every link and media address from the API passes a scheme allowlist (`https`, `mailto`, `tel`, same-site paths). `http`, `javascript`, `data` and protocol-relative `//` are refused. External links carry `rel="noopener noreferrer"`. |
| Redirects | The redirect from `canonical_path` follows only same-site paths (existing, kept and tested with `//evil.com`, `\\evil`, encoded variants). |
| Headers | Content-Security-Policy with a per-request nonce (no `unsafe-inline` for scripts), `frame-ancestors 'none'`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS in production. Tested against the running server. |
| Cookies | The preview and visitor cookies are `HttpOnly`, `Secure` in production, `SameSite=Lax`, with a scoped path and a limited lifetime. Preview tokens never appear in a shareable address. |
| Server boundary | The browser never calls the API. `server-only` is enforced. A test builds the client bundles and fails if the API address, secrets or server modules appear in them. |
| Input | Search and filter values are limited in length and count, and only allowed names are forwarded to the API (existing allowlist, tested). Forms use CSRF protection and the same limits. |
| Embeds | YouTube and Vimeo only through their privacy-friendly hosts, in iframes with `sandbox` and `referrerpolicy`, and allowed in the CSP `frame-src`. |
| Third parties | No analytics or fonts loaded from a third party at runtime (fonts are self-hosted). |
| Dependencies | `npm audit` at high severity in CI, lockfile committed, `npm ci` only, a list of every direct dependency with its reason. |
| Secrets and errors | No stack traces or API addresses in error pages. Secret scanning on the repo. |
| Denial of service | Request timeouts (existing 10 s), a maximum response size from the API, and a page cap on listings. |

The final report lists what was tested and what was not, for example the real host's TLS and CDN settings, which
this repo cannot show.

### 4.7 Performance (goal h)

| Metric | Budget (mobile profile, throttled) |
|---|---|
| Largest Contentful Paint | At or below 2.5 s |
| Cumulative Layout Shift | At or below 0.05 |
| Interaction to Next Paint | At or below 200 ms |
| JavaScript sent on a content page | At or below 90 KB gzipped, apart from the media player's own code, which loads only when needed |
| Time to first byte of the shell | At or below 200 ms on the demo setup |
| Images | Right size by `srcset` from `w320`, `w800`, `w1600`. Below-the-fold images lazy. The first image has priority. Dimensions given, so no layout shift. |
| Client components | Only the islands listed in the implementation plan. A test counts `"use client"` files and fails above the list. |

Budgets are set at Gate 0 from the baseline and measured in CI with Lighthouse CI and a bundle analysis.

### 4.8 Code quality review (goals e, i)

An independent reviewer (A10) reads the code as a newcomer, using only the READMEs, and answers: where is the code
for the hero, where does its data come from, how do I change its colour, how do I add a new variant. Each answer
must take under two minutes and use one directory. The checklist:

- Each layer has a README of one page.
- Names say what a thing is. A file has one purpose. Comments say why, not what.
- No dead code, no commented-out code, no duplicated blocks (a duplicate-code check in CI).
- Every configurable option of a pattern is documented in its definition file and nowhere else.

### 4.9 Traceability matrix

Written by A9 and kept in `studio/docs/web-rebuild/traceability.md`. Every goal, requirement and scope item has a
row with the test files that prove it. The verifier fails the run if any row has no passing test.

| Requirement | Tests |
|---|---|
| a: looks like the mockup | `e2e/parity/*`, `e2e/interaction/*`, token checks |
| b: Next.js and Tailwind structure | `tests/architecture/structure.test.ts`, build |
| c: styling independent | `tests/architecture/style-purity.test.ts`, `restyle.test.ts` |
| d: few configurable components | `tests/architecture/component-count.test.ts`, `tests/components/*` |
| e: well structured, definitions and services apart | `tests/architecture/layers.test.ts`, review |
| f: fully tested | Coverage gates (below), the matrix itself |
| g: secure | `tests/security/*`, audit, header checks |
| h: performance | `e2e/perf/*`, bundle and streaming tests |
| i: understandable | size limits, review of section 4.8 |
| All 29 pages covered, dynamic where needed | `tests/routes/pages.test.ts`, section 4.4 |
| Streaming | Section 4.5 tests |
| Mockup CSS kept, unnecessary files removed | `tests/architecture/cleanup.test.ts`, the cleanup list |

### 4.10 Coverage gates

| Layer | Lines | Branches |
|---|---|---|
| `services/`, `lib/`, `bindings/` | 95 % | 90 % |
| `ui/` | 90 % | 85 % |
| `app/` | 85 % | 80 % |

Coverage is a floor, not the goal. The reviewer also checks that tests assert behaviour, not only run the code.

### 4.11 Gate commands

Every gate is the same set of commands, run from a clean install, and the output is attached to the report:

```
npm ci
npm run contract:check
npm run typecheck
npm run lint
npm test -- --coverage
npm run build
npm run e2e            # parity, interaction, accessibility, performance (needs the demo API)
npm audit --audit-level=high
```

---

## 5. Cleanup

The cleanup list is produced in Phase 5 and shown to the product owner before anything is removed. Candidates today:

- The 15 block component files and 6 primitives that the new patterns replace (`src/web/src/components/`).
- Test fixtures and tests of removed components, replaced by tests of the patterns.
- Unused assets in `src/web/public` and unused exports (found with a dead-code scan, then listed).
- Build output that is not ignored (checked against `.gitignore`).

The mockup folder is not touched.

---

## 6. Decisions needed from the product owner

| # | Decision | Recommendation | Effect if not decided |
|---|---|---|---|
| D1 | May the plan change `src/db` and `src/api` (migration 059, seeds, contract additions) to add templates for the uncovered pages? | Yes. Without it 10 pages cannot be dynamic. | Those pages are built and tested on fixtures only and show no real data. |
| D2 | Sign-in and sign-up: the user interface only, or working authentication? | Interface and validation now, wired to the API when an account API exists. | The forms render and validate but do not sign anyone in. |
| D3 | Stage B streaming: add a per-block data endpoint to the API so slow listings stream their data, not only their HTML? | Defer. Stage A (streamed HTML, paging, streamed media) meets the need now. | Stage A only. |
| D4 | Styling approach (implementation plan, ADR-011): semantic classes with Tailwind `@apply` in separate style files. | Accept. | Variant maps in `*.styles.ts` instead, which colocates more. |
| D5 | Parity budget (section 4.3): a starting 2 % per page, set properly at Gate 0. | Accept. | Same. |
| D6 | The pattern set (implementation plan, section 5): 9 patterns and 8 primitives. | Accept, with A1's inventory able to adjust it at Gate 0. | Same. |

---

## 7. Deliverables

- The rebuilt `src/web`, with the layers, styles, services, bindings and tests described in the implementation plan.
- The parity harness, the end-to-end suite and the CI jobs.
- `studio/docs/web-rebuild/`: inventory, patterns map, behaviours, traceability matrix, baseline, findings log.
- `studio/docs/web-rebuild-verification.md`: the independent verification against every goal.
- New ADRs in `studio/docs/adr-log.md` (ADR-010 onward, listed in the implementation plan).
- Updated `src/web/README.md` and a README for each layer.
- The cleanup list, and its result.
