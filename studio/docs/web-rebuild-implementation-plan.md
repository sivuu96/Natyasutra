# Website rebuild: implementation plan

Status: **Proposed. Not started.** Date: 2026-12-19.
Companion: `web-rebuild-execution-plan.md` (mission, agents, phases, test plan).

Contents: 1 Principles · 2 Repo and code structure · 3 High-level design · 4 Low-level design · 5 Components ·
6 Page coverage · 7 Styling · 8 Streaming and media · 9 Security design · 10 Dependencies · 11 Rollout ·
12 ADRs · 13 Recipes · 14 Open items.

---

## 1. Principles

1. **Presentation, data and wiring are three separate things.** Components only draw what they are given. Services
   only turn API answers into what components need. Bindings join the two. Each can change without the others.
2. **Configuration over components.** A new block is a new binding with a configuration, not a new component.
3. **Styling lives in `styles/`.** Components say what a thing is (`class="hero" data-variant="banner"`). Style files
   say what it looks like. Tokens are the only place a colour or a size is written.
4. **Server first.** Everything is a server component unless it needs the browser. The exceptions are a short, tested
   list of islands.
5. **The API is the only source of data.** The browser never calls it. The API contract is typed by generated code.
6. **Safe by construction.** Unsafe values (URLs, HTML) cannot reach a component, because the only way in is
   through a sanitizing function.
7. **Small files, plain names.** A newcomer finds the hero's markup, style, data mapping and tests in four known
   places.

---

## 2. Repo and code structure

The website evolves in place (ADR-010). `app/`, the API client, SEO, preview and visitor code stay. `components/` and
`globals.css` are replaced.

```
src/web/
├── README.md                     one page: how to run, the layers, how to add a block
├── package.json  next.config.ts  tsconfig.json  eslint.config.mjs  playwright.config.ts  lighthouserc.json
├── scripts/                      contract-types.mjs (kept), check-client-bundle.mjs, parity-update.mjs
│
├── src/
│   ├── middleware.ts             per-request CSP nonce and security headers (section 9)
│   │
│   ├── app/                      ROUTES ONLY: no markup of its own beyond page assembly
│   │   ├── layout.tsx            fonts, <html>, shell, skip link, nonce
│   │   ├── loading.tsx  error.tsx  not-found.tsx  robots.ts  sitemap.ts
│   │   ├── [[...path]]/page.tsx  every composed page (kept)
│   │   ├── sign-in/page.tsx      sign-up/page.tsx      site-map/page.tsx
│   │   └── preview/ visitor/     cookie routes (kept)
│   │
│   ├── bindings/                 THE WIRING: block slug -> (pattern, service, configuration)
│   │   ├── blocks.ts             the table (one line per block slug)
│   │   ├── presets.ts            named configurations ("hero.banner", "collection.carousel")
│   │   ├── BlockHost.tsx         async server component: service, then pattern, inside an error guard
│   │   ├── ComposedPage.tsx      zones, Suspense boundaries, above-the-fold rule
│   │   └── README.md
│   │
│   ├── services/                 DATA: API answer -> view model. Server only. No React.
│   │   ├── types.ts              Service<Props> and ServiceContext
│   │   ├── shared/               slots.ts  cards.ts  media.ts  actions.ts  (reading slots by what they hold)
│   │   ├── hero.service.ts       collection.service.ts   media-stage.service.ts   prose.service.ts
│   │   ├── detail.service.ts     outline.service.ts      quotes.service.ts        cta.service.ts
│   │   ├── form.service.ts       shell.service.ts        (header and footer data)
│   │   └── README.md
│   │
│   ├── ui/                       PRESENTATION: props in, markup out. No fetch, no API types, no services.
│   │   ├── types.ts              the view vocabulary: MediaView, ActionView, CardView, RatingView...
│   │   ├── primitives/           8 of them (section 5.1), one folder each
│   │   │   └── button/  Button.tsx  button.definition.ts  index.ts
│   │   ├── patterns/             9 of them (section 5.2), one folder each
│   │   │   └── hero/    Hero.tsx  hero.definition.ts  index.ts   (+ Hero.client.tsx only if an island is needed)
│   │   ├── shell/                Header  Footer  NavMenu(island)  BackToTop(island)
│   │   └── README.md
│   │
│   ├── styles/                   STYLING: the only place with CSS
│   │   ├── index.css             @import "tailwindcss" and the files below, in order
│   │   ├── tokens.css            @theme: colours, fonts, radii, shadows, spacing, breakpoints
│   │   ├── base.css              reset additions, typography, focus, body rules
│   │   ├── utilities.css         @utility container-site, prose-site, visually-hidden
│   │   ├── primitives/           button.css card.css picture.css ...
│   │   ├── patterns/             hero.css collection.css ...
│   │   ├── shell/                header.css footer.css
│   │   └── README.md             naming rules and how to restyle
│   │
│   └── lib/                      server and shared helpers
│       ├── api.ts  contract.gen.ts  sitemap.gen.ts      (kept)
│       ├── seo.ts  preview.ts  visitor.ts  format.ts    (kept, moved only if needed)
│       ├── media-loader.ts       image loader: CDN web sizes (section 8.2)
│       └── security/             safe-url.ts  sanitize-html.ts  csp.ts  limits.ts
│
├── tests/
│   ├── unit/                     services, lib, definitions
│   ├── components/               every pattern and primitive, every variant
│   ├── routes/                   every page path, redirects, SEO, cookies
│   ├── architecture/             layers, style purity, component count, file size, cleanup
│   ├── security/                 sanitizer, URLs, headers, cookies, bundle contents
│   └── fixtures/                 API answers (kept) + parity fixtures
│
└── e2e/
    ├── parity/                   per-page screenshot comparison
    ├── interaction/              the mockup's scripted behaviours
    ├── a11y/  perf/
    ├── baseline/                 stored mockup screenshots and budgets
    └── fixtures/                 page-by-page content copied from the mockup
```

Also changed outside `src/web`, only if decision D1 is approved:

```
src/db/ddl/059_mockup_pages.sql      new page templates and placements (ADR-017)
src/db/seed_*.py / tests             seeds and checks for the new templates
src/api/                             contract additions, demo data, tests
src/api/tools/parity_fixtures.py     mockup text as demo data (A2)
```

Everything under `studio/mockup/` is read only.

### 2.1 Limits that tests enforce

| Rule | Limit |
|---|---|
| File length | 200 lines (CSS: 250) |
| Function length | 40 lines |
| Complexity | 10 per function |
| Patterns in `ui/patterns` | 9 |
| Primitives in `ui/primitives` | 8 |
| `"use client"` files | the island list in section 5.3 |
| Tailwind utilities or `style` in `ui/`, `app/`, `bindings/` | none |
| Imports | `ui` imports only `ui`, `react`, `next/link`, `next/image`. `services` imports only `services`, `lib`, `ui/types`. |

---

## 3. High-level design

### 3.1 Context

```
Visitor's browser
      │  HTML (streamed), CSS, small islands
      ▼
Next.js server (src/web)  ───────────────►  Site API (src/api, FastAPI)  ─►  MySQL
   RSC render, middleware (CSP)               GET /api/compose, /api/sitemap
      │
      └── media addresses (https://media.natyasutra.com/...)  ──►  CloudFront ─► S3 (uploads/, legacy/, site/)
          the browser loads images and video straight from the CDN
```

The browser talks to two hosts: the website (HTML, CSS, JS) and the CDN (pictures, video). It never talks to the API.

### 3.2 Layers

```
 app/ (routes)
   │ asks for a page
   ▼
 bindings/  ──── looks up block_slug ────►  { service, pattern, config }
   │                                           │            │
   │  calls                                    ▼            ▼
   │                                      services/      ui/patterns
   │                                    API → view      view → markup
   │                                           │            │
   └────────────── passes view model ──────────┘            │
                                                            ▼
                                                      styles/ (CSS only)
```

Dependencies point one way: `app → bindings → (services, ui)`, and `services → lib`, `ui → ui`. `ui` and `services`
never import each other. They share only the view vocabulary in `ui/types.ts`, which `services` may import as types.

### 3.3 Request flow

1. A request reaches `middleware.ts`, which creates a nonce and sets the security headers.
2. `layout.tsx` flushes at once: the shell (header, footer skeleton), fonts and CSS.
3. `[[...path]]/page.tsx` reads the cookies (preview, visit), calls `getPage()` (cached per request and for 60 s)
   and handles 404, the 308 redirect to `canonical_path`, and the metadata.
4. `ComposedPage` walks the blocks in zone order. The first blocks (the "above the fold" rule, section 8.1) render
   at once. The rest are each inside a `<Suspense>` with a skeleton of the right height.
5. `BlockHost` finds the binding, runs the service, and renders the pattern with the service's view model and the
   binding's configuration. A failure is caught here: nothing for visitors in production, a marked box in
   development. The rest of the page is unaffected.
6. Islands hydrate when visible or on interaction. Everything else sends no JavaScript.

### 3.4 Where each requirement lives

| Requirement | Mechanism |
|---|---|
| Looks like the mockup | `styles/` rebuilt from the mockup's measured styles, checked by the parity harness |
| Next.js and Tailwind structure | App Router, RSC, `@apply` style files, tokens in `@theme` |
| Styling independent | Components emit semantic classes and `data-*` attributes only |
| Few configurable components | 9 patterns and 8 primitives, variants in definitions, wiring in `bindings/` |
| Definition and service apart | `*.definition.ts` in `ui/`, `*.service.ts` in `services/`, joined in `bindings/` |
| Streaming | Suspense per block, streamed metadata, paged listings, ranged video |
| Secure | Middleware CSP, one sanitizer, one URL gate, cookie rules, bundle scan |

---

## 4. Low-level design

### 4.1 The view vocabulary (`ui/types.ts`)

Components know only these types. They are the component side of the contract and do not mention the API.

```ts
export interface MediaView {
  kind: "image" | "video" | "embed";
  src: string;                    // already checked by safeUrl
  key?: string;                   // CDN key, so the loader can pick web sizes
  alt: string;
  width?: number; height?: number;
  poster?: string;                // video and embed
  provider?: "youtube" | "vimeo"; // embed
}
export interface ActionView { label: string; href: string; style: "primary" | "ghost" | "inline" | "sticky" | "floating"; external: boolean }
export interface RatingView { average: number; count: number }
export interface CardView {
  id: string; subject: string; title: string; href: string;
  image?: MediaView; summary?: string; meta: { label: string; value: string }[];
  rating?: RatingView; price?: { free: boolean; text: string }; badge?: string;
}
export interface SectionHead { eyebrow?: string; title?: string; intro?: string; action?: ActionView }
```

### 4.2 A pattern's definition (`ui/patterns/hero/hero.definition.ts`)

The definition is the whole configurable surface of the component. Nothing else in the repo describes it.

```ts
export const heroVariants = ["banner", "feature", "split"] as const;
export type HeroVariant = (typeof heroVariants)[number];

export interface HeroProps {
  variant: HeroVariant;
  head: SectionHead;
  media?: MediaView;
  actions: ActionView[];
  highlights?: string[];          // the home page's intent list
  priority?: boolean;             // the first picture loads first
}
export const heroDefaults: Pick<HeroProps, "variant"> = { variant: "banner" };
```

`Hero.tsx` renders `<section class="hero" data-variant={variant}>…` and nothing else about looks. `styles/patterns/hero.css`
defines `.hero`, `.hero__title`, `.hero[data-variant="banner"]` and so on with `@apply` and tokens. A test reads the
definition's `variants` and the CSS file, and fails if a variant has no rule.

### 4.3 A service (`services/hero.service.ts`)

A service is a function from the API's block to the pattern's props. It is the only code that knows the slot names.

```ts
export const heroService: Service<HeroProps> = (block, ctx) => ({
  head: { eyebrow: text(block, "eyebrow"), title: text(block, "headline") ?? ctx.page.title, intro: text(block, "subhead") },
  media: media(block, "media"),                       // shared/media.ts: checks the URL, adds key and alt
  actions: actions(block, ["cta_primary", "cta_secondary"]),   // shared/actions.ts: safeUrl, style, external flag
  highlights: list(block, "highlights"),
  priority: ctx.first,
});
```

`Service<P> = (block: Block, ctx: ServiceContext) => P | Promise<P>`. `ServiceContext` holds the page, `first`, the
media base address and the helpers' settings. A service may be `async` (for example to fetch more data later), and
the host awaits it. Services are pure with respect to their inputs, which is why they are easy to test with the
existing fixtures.

### 4.4 The binding (`bindings/blocks.ts`)

```ts
export const BLOCKS: Record<string, Binding> = {
  hero:               bind(Hero,        heroService,        { variant: "banner" }),
  event_feature:      bind(Hero,        heroService,        { variant: "feature" }),
  class_grid:         bind(Collection,  collectionService,  { layout: "grid", card: "class" }),
  dance_form_explorer:bind(Collection,  collectionService,  { layout: "grid", card: "form" }),
  recommendation:     bind(Collection,  collectionService,  { layout: "carousel", card: "class" }),
  listing:            bind(Collection,  collectionService,  { layout: "grid", facets: true, pager: true }),
  // …one line per block slug
};
```

`bind(pattern, service, config)` returns `{ Pattern, service, config }`. A block's `layout` or `variant` from the API
can select a named preset from `presets.ts` (for example `guru_profile` with variant `compact`). An unknown slug
is a development-only marked box (kept from today).

`config` is the pattern's own props (its definition). The service's output is merged under it, so the API cannot
override what the binding fixes.

### 4.5 The host (`bindings/BlockHost.tsx`)

```tsx
export async function BlockHost({ block, ctx }: Props) {
  const binding = BLOCKS[block.block_slug];
  if (!binding) return <UnknownBlock block={block} />;
  try {
    const view = await binding.service(block, ctx);
    return <binding.Pattern {...binding.config} {...view} />;
  } catch (error) {
    reportBlockError(block, error);                 // logs, never shows the message to a visitor
    return process.env.NODE_ENV === "production" ? null : <BlockError block={block} />;
  }
}
```

### 4.6 Style naming (`styles/README.md`)

- One block class per component, `.hero`, with elements as `.hero__title` (BEM-lite).
- Variants and states are `data-variant`, `data-size`, `data-state` attributes, never extra classes. This keeps the
  markup free of style decisions and makes variants checkable.
- Colours, fonts, radii, shadows and spacing come from `tokens.css` only. A raw colour value outside it fails the
  lint rule.
- Responsive rules are written in the style file with Tailwind's breakpoint variants (`md:`, `lg:`) inside `@apply`.
- Mockup measurements live in `studio/docs/web-rebuild/inventory.md`, not in the code.

### 4.7 Streaming rules in the host

- `ComposedPage` renders the first `ABOVE_FOLD` blocks (default 2, the hero and what follows) without Suspense so
  that they are in the first chunk and the LCP image is discoverable at once.
- Every later block is `<Suspense fallback={<Skeleton pattern=… />}>`. A skeleton has the pattern's usual height,
  so streaming in causes no layout shift.
- The metadata uses `generateMetadata`, which Next 15 streams, so the page can start before it is ready.

### 4.8 Cookies and the preview and visitor states

Kept from the current app. The preview cookie holds the signed token and is read only on the server. The visitor
state cookie selects the mock states. Both are set `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` in
production, with a maximum age. Neither value is ever put in an address that can be shared. (Tested in section 9.)

### 4.9 Errors

| Case | Behaviour |
|---|---|
| API answers 404 or 422 | `notFound()` |
| API unreachable or a bad answer | `error.tsx` with a plain message and a reference id. No address or stack. |
| One block fails | Only that block disappears (production) or is marked (development). |
| Unknown block slug | Same as above. |
| Preview link expired | The live page, with the existing notice. |

---

## 5. Components

### 5.1 Primitives (8)

| Primitive | Replaces | Configuration |
|---|---|---|
| `Button` | `Button` | `style` (5 CTA styles), `size`, `icon`, `external`, `as` link or button |
| `Card` | `CardView` | `kind` (class, guru, form, video, article, mudra, product), `layout` (vertical, horizontal, compact), parts shown |
| `Icon` | inline SVGs | `name` from one sprite or one icon map |
| `Picture` | `Picture` | `MediaView`, `sizes`, `priority`, `ratio`. Chooses the CDN web sizes through the loader. |
| `Rating` | `Stars` | `RatingView`, `size`, `showCount` |
| `RichText` | `RichText` | sanitized HTML only. The only place `dangerouslySetInnerHTML` appears. |
| `Section` | `Section` | `head` (eyebrow, title, intro, action), `tone` (plain, soft, dark), `width` |
| `Video` | video parts of `Picture` and `VideoFeature` | `MediaView` (file or embed), `poster`, `autoplay`, `controls`. Streams (section 8.3). |

### 5.2 Patterns (9)

| Pattern | Replaces (today's blocks) | Layouts and variants | Uses |
|---|---|---|---|
| `Hero` | hero, event_feature | `banner` (full-bleed, optional looping video), `feature`, `split` | Section, Button, Picture, Video |
| `Collection` | class_grid, dance_form_explorer, recommendation, listing | `layout`: grid, carousel, rows, ranked, grouped. Options: `card` kind, `facets`, `pager`, `search`, `empty` text | Card, Section, Form |
| `MediaStage` | video_feature, media_gallery | `mode`: player (with related list), gallery (grid), carousel, shorts | Video, Picture, Section |
| `Prose` | rich_text, story | `columns`, `media` side, `tone`. Also the legal pages and the news article. | RichText, Section, Picture |
| `Detail` | guru_profile, class_overview, enrol_panel | `subject`: guru, class, mudra, form. `layout`: header, aside (price and enrol), compact. Facts list, tabs for the guru page. | Section, Button, Picture, Rating |
| `Outline` | curriculum | `style`: accordion, list. Preview markers, durations. | Section, Button |
| `Quotes` | testimonial, student_story, rating_summary | `layout`: cards, carousel, story, summary | Rating, Picture, Section |
| `Cta` | cta_banner | `layout`: banner, inline, sticky, floating | Button, Section |
| `Form` | (new) | `kind`: filter (GET, works without JavaScript), search, sign-in, sign-up | Button, Section |

`conversation_prompt` stays unbound (not active).

### 5.3 Islands (the only client components)

| Island | Belongs to | Why it needs the browser |
|---|---|---|
| `NavMenu` | shell | dropdowns and the mobile menu, focus handling |
| `BackToTop` | shell | scroll position |
| `Accordion` | `Outline` | open and close state (the markup uses `<details>` first, so it works without JavaScript) |
| `Player` | `MediaStage`, `Video` | custom controls, lessons list, resume |
| `Carousel` | `Collection`, `MediaStage`, `Quotes` | swipe and arrows (CSS scroll-snap first) |
| `Tabs` | `Detail` (guru page) | tab state, with the hash in the address |
| `FilterForm` | `Form` | submits on change, keeps the query. The plain form works without it. |
| `AuthForm` | `Form` | field validation and show or hide password |

Eight islands. Each is progressive: the server markup works without JavaScript and the island adds behaviour.
A test counts the `"use client"` files and compares them with this list.

---

## 6. Page coverage

All 29 mockup pages, with the address, the template and where the work is. "New" means a template that does not
exist yet and needs decision D1. "Web" means a route in `src/web` with no API template.

| # | Mockup page | App address | Template | Status | Patterns |
|---|---|---|---|---|---|
| 1 | index | `/` | home | Existing | Hero, Collection, Quotes, MediaStage, Cta |
| 2 | class-listing-page | `/dance-classes` | dance-classes | Existing | Collection (facets), Cta |
| 3 | beginners-level-page | `/levels/beginners` | level (subject) | New | Collection (facets), Cta |
| 4 | programmes-listing-page | `/programmes` | programmes | New | Collection (grouped by level), Cta |
| 5 | class-detail-page | `/classes/{slug}` | class | Existing | Detail, Outline, MediaStage, Quotes |
| 6 | search-page | `/search` | search | Existing | Form (search), Collection |
| 7 | dance-form-listing-page | `/art-forms` | art-forms | New | Collection, Quotes |
| 8 | dance-form-detail-page | `/art-forms/{slug}` | dance form | Existing | Detail, Collection, Quotes |
| 9 | guru-listing-page | `/gurus` | gurus | Existing | Collection (ranked, grid) |
| 10 | guru-detail-page | `/gurus/{id}-{name}` | guru | Existing | Detail (tabs), Collection, MediaStage |
| 11 | free-video-listing-page | `/free` | free | Existing | Collection |
| 12 | free-video-detail-page | `/free/{slug}` | free series | Existing | MediaStage (player), Collection |
| 13 | preview-video-page | `/previews` | previews | New | Collection (facets) |
| 14 | preview-video-detail-page | `/videos/{slug}` with preview layout | video | Existing, layout to confirm | MediaStage (player) |
| 15 | video-gallery-page | `/video-gallery` | video gallery | Existing | Collection |
| 16 | video-gallery-detail-page | `/galleries/{slug}` | gallery | Existing | MediaStage (player, carousel) |
| 17 | video-listing-page | `/videos/{slug}` | video | Existing | MediaStage (carousel, shorts) |
| 18 | photo-gallery | `/photo-gallery` | photo gallery | Existing | MediaStage (gallery) |
| 19 | media-page | `/media` | media | New (content to confirm) | Collection |
| 20 | mudra-listing-page | `/mudras` | mudras | Existing | Collection, MediaStage (gallery) |
| 21 | mudra-detail-page | `/mudra/{slug}` | mudra | Existing | Detail, MediaStage (gallery) |
| 22 | latest-news | `/latest` | latest | Existing | Collection (rows, paged) |
| 23 | latest-news-detail-page | `/latest/{slug}` | article | Existing | Prose, Collection |
| 24 | testimonial | `/testimonials` | testimonials | New | Quotes |
| 25 | sign-in-page | `/sign-in` | none | Web | Form (sign-in) |
| 26 | sign-up-page | `/sign-up` | none | Web | Form (sign-up) |
| 27 | privacy-policy | `/pages/privacy-policy` | page | Existing, content seeded | Prose |
| 28 | terms-and-conditions | `/pages/terms-and-conditions` | page | Existing, content seeded | Prose |
| 29 | sitemap | `/site-map` | none | Web, from `/api/sitemap` | Prose-like list from `Collection` (rows) |

Seven pages need new templates (3, 4, 7, 13, 19, 24, and the layout check on 14). Three are web routes (25, 26, 29).
A1 confirms the open points (what `media-page` lists, whether the preview detail needs its own template) in Phase 0,
and the answer goes to the product owner at Gate 0.

Grouping on page 4 is done in `collection.service.ts` from each card's `level`, so it needs no API change.

---

## 7. Styling design

### 7.1 Why this shape (ADR-011)

Components carry no styling decisions, so a restyle edits `styles/` only. Tailwind stays the tool: the style files use
`@apply`, theme tokens and Tailwind's variants. The mockup's own CSS (`pages.css`, 129 KB, hand-written) is not
copied. It is the reference for measurements.

### 7.2 Files

`index.css` imports in this order: Tailwind, `tokens.css`, `base.css`, `utilities.css`, then the primitive, pattern and
shell files inside `@layer components`. Tailwind 4 inlines imported files, so `@apply` sees the theme in every file.

### 7.3 Tokens

The existing `@theme` block is the start. A1 compares it to the mockup (`tailwind-config.js`, `pages.css`) and
corrects the values. The token set adds spacing steps, type scale, breakpoints and z-index layers used by the mockup.
The existing accessible pink (`#d81b60`, darkened from the mockup's `#e91e63` for contrast) is kept: it is a
deliberate difference and A1 lists every such difference for the product owner at Gate 0. The parity budget
allows for it.

### 7.4 Rules

See section 4.6. Enforced by the style-purity and restyle tests.

---

## 8. Streaming and media

### 8.1 HTML and data (ADR-016)

**Stage A, in this plan.**

- The shell and `loading.tsx` flush first. Metadata streams.
- Above-the-fold blocks render in the first chunk. Others stream in behind skeletons.
- Services may be async, and each block resolves on its own.
- Long listings are paged by the API (`page`, `page_size`) and by address (`?page=2`). Page links are plain links.
  `Collection` can add "load more" later through an island without changing the services.
- The compose answer is cached for 60 s (kept), and per request through `cache()`.

**Stage B, not in this plan (decision D3).** A per-block endpoint in the API so that a listing's data streams
separately from the page. The services already return promises, so nothing in `ui/` or `bindings/` changes.

### 8.2 Images

- `next/image` with a custom loader (`lib/media-loader.ts`). For a CDN key it returns
  `{base}/{key without extension}/w{320|800|1600}.webp` for the nearest width, as the admin creates them. For
  other `https` pictures it passes the address through.
- `sizes` come from the pattern's definition. The first image on a page has `priority`. Others are lazy.
  Width and height (or a ratio) are always set.
- The Next image optimizer is not used. The CDN files are already sized and cached.

### 8.3 Video

- Uploaded files from the CDN play with `<video preload="metadata" playsinline poster=…>`. The CDN answers `Range`
  requests, so the browser fetches only what it plays and can seek.
- The home hero's looping banner video uses the mobile file on small screens and starts after the first paint.
- YouTube and Vimeo play from a facade (a poster and a button). The iframe loads only on a click, from the
  privacy-friendly host, with `sandbox`, `allow` and `referrerpolicy` set.
- Adaptive streaming (HLS) is not needed yet. `Video` takes a `source` list, so HLS can be added without changing
  patterns.

### 8.4 Fonts

Self-hosted through `next/font`, as today. No font request goes to a third party at runtime.

---

## 9. Security design (ADR-018)

| Concern | Design |
|---|---|
| CSP | `middleware.ts` makes a nonce per request. `script-src 'self' 'nonce-…' 'strict-dynamic'`, `style-src 'self'` (Tailwind output is a file), `img-src 'self' {media host} data:`, `media-src 'self' {media host}`, `frame-src` YouTube and Vimeo privacy hosts, `connect-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'self'`, `object-src 'none'`. |
| Other headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (everything off but what is used), `Strict-Transport-Security` in production, `Cross-Origin-Opener-Policy: same-origin`. `poweredByHeader` stays off. |
| HTML from the API | One function (`lib/security/sanitize-html.ts`) with an allowlist of tags, attributes and schemes. Used by `RichText` only. A lint rule forbids `dangerouslySetInnerHTML` elsewhere. Links in rich text get `rel="noopener noreferrer"`. |
| URLs | `safeUrl(value, kind)` allows `https`, `mailto`, `tel` and same-site paths, and refuses everything else. Services call it for every address. It returns `null` and the service omits the value. |
| Redirects | `redirectTarget` (kept) follows same-site paths only. |
| Forms | Sign-in and sign-up post to a server action with an origin check and a CSRF token, with length limits. Until an account API exists (D2) they validate and answer "not available yet". No secret reaches the browser. |
| Query forwarding | The existing allowlist of names, plus a limit on the number and length of values. |
| Server boundary | `server-only` on `lib/api.ts`, `services/`, `bindings/`. `scripts/check-client-bundle.mjs` scans the built client files for the API address and server modules. |
| Dependencies | Direct dependencies listed with their reasons (section 10). `npm audit` in CI. |
| Resource limits | API timeout (kept, 10 s), response size cap, a maximum page number, a maximum facet count. |

---

## 10. Dependencies

| Package | Use | Status |
|---|---|---|
| next, react, react-dom | framework | kept |
| tailwindcss, @tailwindcss/postcss | styling | kept |
| sanitize-html | rich text | kept |
| server-only | server boundary | kept |
| vitest, @testing-library/*, jsdom | tests | kept |
| @playwright/test | parity, interaction, accessibility | new (dev) |
| pixelmatch, pngjs | image comparison | new (dev) |
| @axe-core/playwright | accessibility | new (dev) |
| @lhci/cli | performance budgets | new (dev) |
| eslint, typescript-eslint, eslint-plugin-react, eslint-plugin-jsx-a11y | lint and architecture rules | new (dev) |
| @vitest/coverage-v8 | coverage | new (dev) |

No UI kit, no animation library, no schema library, no state library. Each new dependency needs a reason in this
table.

---

## 11. Rollout (no big bang)

The new layers are built beside the old ones, then the registry switches block by block.

1. **Foundation.** `styles/`, `ui/types.ts`, `services/types.ts`, `bindings/` skeleton, middleware, loaders, tests.
   Old components keep working.
2. **Patterns.** Build the 8 primitives and 9 patterns. Each lands with its service, definition, style, tests.
3. **Switch.** In `bindings/blocks.ts`, point each block slug to its pattern. Run the route and parity tests after
   each switch. Old components are deleted only after their last use is gone.
4. **New pages.** Add the new templates (D1) and web routes.
5. **Harden.** Security, performance, accessibility, coverage.
6. **Clean up.** Show the cleanup list, get approval, delete.

Each step keeps `npm run typecheck`, the tests and `npm run build` green, so any step can be committed alone.

---

## 12. Decisions (ADRs)

New ADRs continue the log in `studio/docs/adr-log.md` (ADR-001 to ADR-009 exist). All are **Proposed** until the
product owner's GO, and the Phase 5 task is to move them into the log with their final status.

| ADR | Title |
|---|---|
| 010 | Evolve `src/web` in place; replace components and styling wholesale |
| 011 | Semantic classes and `data-*` variants, styled in separate files with Tailwind `@apply` |
| 012 | Nine patterns and eight primitives, configured, not one component per block |
| 013 | Component definition, service definition and binding live apart |
| 014 | Server components by default; a fixed list of eight islands |
| 015 | Media: CDN web sizes through a custom loader; ranged video; embed facades |
| 016 | Streaming: Stage A now (Suspense, paging, ranged media), Stage B later |
| 017 | Page coverage: new templates by data migration; web routes for account and readable sitemap |
| 018 | Security baseline: nonce CSP, one sanitizer, one URL gate, cookie rules, bundle scan |
| 019 | Visual parity by screenshot with mockup-text fixtures and media placeholders |
| 020 | Architecture rules enforced by tests, not by convention |
| 021 | The mockup's CSS stays as a read-only reference; tokens are extracted, not copied |
| 022 | Dependency policy: minimal, each addition justified |

### ADR-010: Evolve `src/web` in place

**Context.** The current site already does what a rewrite would have to redo: it renders any path from the composer
API, redirects to the canonical address, builds SEO and the sitemap, handles preview and visitor states, and has
8 test files and 28 fixtures. Its components (1,065 lines) and its CSS are what the goals change.
**Decision.** Keep `app/` routes, `lib/api.ts`, `seo.ts`, `preview.ts`, `visitor.ts`, the contract generation and
their tests. Replace `components/` and `globals.css` with the layers in section 2.
**Consequences.** Less risk and less rework than a rewrite. The old components exist beside the new ones during
rollout, so the repo is bigger for a while.
**Alternative.** A new app from scratch. Rejected: it repeats working, tested code for no gain.

### ADR-011: Semantic classes and Tailwind `@apply` in separate files

**Context.** Goal (c) asks for styling that is independent of components. Goal (b) asks for Tailwind.
**Decision.** Components emit semantic class names and `data-variant`, `data-size`, `data-state` attributes. Style
files in `styles/` define them with `@apply`, tokens and variants. No utility classes and no `style` in components.
**Consequences.** A restyle edits CSS only, and tests can prove it. Tailwind's colocated utility classes are given up.
The CSS must be kept in step with the components (a test checks variants).
**Alternative.** Variant maps in `*.styles.ts` files next to components, with utility classes as strings. Easier to
write, but the styling still sits in the component folder and is part of its bundle. Offered as D4.

### ADR-012: Nine patterns, eight primitives

**Context.** Today 15 block component files (18 block slugs) and 6 primitives exist, many differing only in layout.
**Decision.** The sets in section 5. A new block is a binding with a configuration. A new look is a variant.
**Consequences.** Patterns are larger and take more options. A definition file documents them, and tests cover every
variant. A component count test stops growth.
**Alternative.** Keep a component per block. Rejected by goal (d).

### ADR-013: Definition, service and binding apart

**Context.** The product owner wants to change a component and its data independently.
**Decision.** `ui/**/*.definition.ts` (props and variants), `services/*.service.ts` (API to view model),
`bindings/` (the table that joins them). `ui` and `services` do not import each other.
**Consequences.** A new data source or a new API field touches one service. A new look touches one component and one
style file. One more file per pattern.
**Alternative.** A single file per block. Rejected: it mixes the two concerns.

### ADR-014: Server components, eight islands

**Decision.** Everything is a server component except the islands in section 5.3. Each island has working
server markup first. A test counts `"use client"` files.
**Consequences.** Little JavaScript is sent. Some interactions (tabs, carousel) are built with the platform first
(`<details>`, scroll-snap, anchors).

### ADR-015: Media delivery

**Decision.** A custom image loader over the CDN's `w320`, `w800` and `w1600` files. Video is progressive with
`Range`. YouTube and Vimeo load on click from privacy hosts. Fonts are self-hosted.
**Consequences.** No image optimizer on the web server. A missing web size falls back to the original (the loader
only produces sizes the admin creates). HLS is a later extension.

### ADR-016: Streaming

**Decision.** Stage A: streamed HTML with Suspense per block and skeletons, streamed metadata, paged listings,
ranged media. Stage B (a per-block API endpoint) is deferred.
**Consequences.** The compose answer is still one request, so very slow data stays in the critical path until Stage B.
Paging bounds it. The mockup's 36,000 px news pages become paged pages, with the page size set in parity fixtures to
match the mockup's count.

### ADR-017: Page coverage

**Decision.** Pages 3, 4, 7, 13, 19 and 24 get templates by a data migration in the style of ADR-009 (compositions
are data). Sign-in, sign-up and the readable sitemap are web routes. The legal pages are CMS pages.
**Consequences.** Needs D1. Without it the new pages are built on fixtures only. The account pages stay inert
until an account API exists (D2).

### ADR-018: Security baseline

**Decision.** Section 9. Unsafe input cannot reach a component, because services call `safeUrl` and `RichText`
sanitizes.
**Consequences.** A strict CSP means any new third-party script is refused until it is added deliberately.

### ADR-019: Visual parity

**Decision.** Section 4.3 of the execution plan: fixtures with the mockup's text, fixed placeholders for media,
3 widths, a per-page pixel budget set from the baseline, plus landmark and token checks.
**Consequences.** Building the fixtures is real work (A2). Differences in media never fail a test. Differences in
text or layout do.

### ADR-020: Architecture rules as tests

**Decision.** Layer imports, style purity, component counts, file size and the island list are tests, so they hold
without anyone remembering them.
**Consequences.** A legitimate change to a rule is a change to a test, which is visible in review.

### ADR-021: The mockup's CSS stays a reference

**Decision.** `studio/mockup/appnatyasutra/assets/css` is not edited, copied or deleted. A1 extracts tokens and
measurements.
**Consequences.** Two sets of styles exist in the repo. Only `src/web/src/styles` ships.

### ADR-022: Dependencies

**Decision.** Section 10. Each addition is a dev dependency with a stated reason.

---

## 13. Recipes (these must stay short)

**Add a block that looks like an existing one.** Add one line to `bindings/blocks.ts` with a pattern, a service and
a configuration. Write a service only if the slots differ.

**Add a variant.** Add its name to the pattern's `definition.ts`, handle it in the pattern if the markup differs,
add the CSS rule in `styles/patterns/<name>.css`. The variant test fails until the CSS exists.

**Change a colour, a font or a radius.** Edit `styles/tokens.css`.

**Change where a pattern's data comes from.** Edit its `services/<name>.service.ts`.

**Add a page.** Add a template in the admin or a migration. If it uses existing blocks, the website needs no change.

---

## 14. Open items

| # | Item | Needed by |
|---|---|---|
| 1 | D1 to D6 in the execution plan, section 6 | Gate 0 |
| 2 | A1 to confirm what `media-page` lists and whether the preview detail needs its own template | Gate 0 |
| 3 | A1 to list every deliberate difference from the mockup (for example the darker accessible pink) for approval | Gate 0 |
| 4 | Confirm a headless browser installs (risk R1) | Start of Phase 0 |
| 5 | The CDN must send `Accept-Ranges` for video. Check on the dev instance. | Phase 3 |
| 6 | Real values for CSP hosts (media host, YouTube, Vimeo) from `SITE_API_MEDIA_BASE_URL` and the deploy config | Phase 1 |
