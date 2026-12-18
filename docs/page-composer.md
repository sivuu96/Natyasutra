# Page composer: the API contract

How the website gets a page from the site API (`src/api`). Based on the architecture PDF's §9.2, with the
additions listed at the end. The machine-readable form is `src/api/contract/compose.schema.json` (JSON Schema,
2020-12). The website builds its types from that file. The API's tests fail if the schema and this contract drift
apart.

## Request

```
GET /api/compose?path=/classes/adavus
```

| Parameter | Meaning |
|---|---|
| `path` (required) | The page's address, as the visitor typed it, without the query string. At most 500 characters. |
| `visit_id` | The visit, for personalisation (see "How a page is put together"). With `NoIntent` it changes only the caching. |
| `q` | The words searched for, on `/search`. |
| `page` | The page of a listing, from 1 to 1000. |
| any other | A listing filter, named by the listing's facets (for example `category=kathak&cost=free`). An unknown name is ignored. A value that matches nothing gives an empty listing. |

The other endpoints are `GET /api/compose/schema` (the JSON Schema), `GET /api/sitemap` (below),
`GET /api/health` and, only with `SITE_API_INTENT=mock`, `GET /api/visitor-states`. That one lists the mock's
visitor states (`code`, `label`, `description`, `depth`, `confidence`, `coherent`), and is a 404 otherwise.

## Sitemap

```
GET /api/sitemap
→ {"pages": [{"path": "/classes/adavus", "subject": "class", "updated_on": "2026-12-01"}, …]}
```

Every page a search engine may list, as paths (the website makes them absolute for `sitemap.xml`). It follows
the composer's own rules, so every path in it composes with `canonical_path` equal to the path:

- fixed pages whose template is active, except `/search`; `subject` is null;
- live items of every subject whose template is active, at `route_prefix/slug`;
- live gurus at `/gurus/{id}-{name}`, and active mudra groups.

`updated_on` is the row's last change (`cnt_item.updated_at`, the guru's profile, the fixed page), or null.
Its JSON Schema is `src/api/contract/sitemap.schema.json` (also `GET /api/sitemap/schema`). It is cached like a
page without a visit.

## Which page a path is

1. An exact fixed page wins: `/`, `/dance-classes`, `/beyond-dance`, `/workshops`, `/free`, `/music`, `/gurus`,
   `/shop`, `/latest`, `/photo-gallery`, `/video-gallery`, `/search`, `/mudras`, `/about`, `/contact`.
2. Otherwise `{prefix}/{key}`, where the prefix is a subject template's `route_prefix` (data, in
   `cms_page_template`):

   | Subject | Address | Key |
   |---|---|---|
   | class | `/classes/{slug}` | item slug |
   | guru | `/gurus/{id}-{name}` | contributor id; the name part is optional and ignored |
   | dance form | `/art-forms/{slug}` | slug of the form's category page |
   | video, free series, album, collection, gallery, article, product, page | `/videos`, `/free`, `/music`, `/collections`, `/galleries`, `/latest`, `/shop`, `/pages` + `/{slug}` | item slug |
   | mudra | `/mudra/{slug}` | item slug |
   | mudra group | `/mudras/{code}` | group code |

3. Anything else is **404** `{"detail": "Page not found"}`. So is a subject that is not live: a draft, hidden,
   deleted, not yet published or already withdrawn item; a guru whose profile is unpublished, deleted, merged or
   in-house; an inactive template.

The response's `page.canonical_path` is where the page lives. When it differs from `path` (a guru reached as
`/gurus/12`), the website should redirect to it.

## Response

```jsonc
{
  "page": {
    "template": "class",                 // cms_page_template.code
    "path": "/classes/adavus",
    "canonical_path": "/classes/adavus",
    "title": "Adavus",
    "meta_title": "…", "meta_description": "…",
    "share_image": { "kind": "media", … } | null,
    "subject": { "type": "class", "id": 42, "title": "Adavus" } | null   // null on a fixed page
  },
  "intent": {                            // PDF §9.2
    "personalization_depth": "none",     // none | hints | partial | full
    "overall_confidence": 0.0,
    "is_coherent": true,
    "top_dimensions": []                 // [{dimension, value, probability}]
  },
  "blocks": [                            // in zone order (the decision zone may move up), then the placement's order
    {
      "placement_id": 59,                // send back with clicks (eng_events.placement_id)
      "block_slug": "hero",              // which component renders it
      "zone": "orientation",
      "layout": "hero",
      "variant": null,                   // a cms_block_variant code, or null for the default
      "variant_config": {},
      "heading": null,                   // the placement's own heading, if set
      "slots": { "headline": "Adavus", "media": { "kind": "media", … }, "cta_primary": { "kind": "cta", … } },
      "listing": null                    // set on a listing block, see below
    }
  ]
}
```

### Slot values

A slot's value is a string, or an object with a `kind`, or a list of objects with a `kind`. A slot with nothing to
show is left out of `slots`.

| `kind` | Fields |
|---|---|
| (string) | Text. A `*_html` or body slot holds HTML from the admin's editor, already cleaned there. |
| `media` | `type` (`image` or `video`), `url`, `key` (the stored file, for web sizes; none for links and videos), `alt` |
| `cta` | `label`, `url`, `style` (`ghost`, `inline`, `primary`, `sticky`, `floating`) |
| `card` | `subject`, `id`, `title`, `url`, and what suits the subject: `image`, `summary`, `guru`, `dance_form`, `level`, `format`, `starts_at`, `venue`, `price` {`is_free`, `inr`, `usd`}, `rating` {`average`, `count`}, `meaning`, `video`, `duration_s`, `published_on`, `count` |
| `testimonial` | `id`, `rating`, `text`, `author` (first name and last initial), `about`, `about_url`, `written_on` |
| `part` | `id`, `position`, `title`, `summary`, `duration_s`, `is_preview` |
| `gallery_media` | `id`, `title`, `caption`, `media` |

Every object is closed (`additionalProperties: false`). A new field is a change to the contract.

### Listings

The first query on a page that has facets or searches (the listing block of `/dance-classes`, `/search` and the
like) reads the visitor's filters, `q` and `page`, and its block carries:

```jsonc
"listing": {
  "slot": "results", "total": 31, "page": 2, "page_size": 24,
  "facets": [{ "name": "category", "label": "Category",
               "options": [{ "value": "kathak", "label": "Kathak" }], "selected": "kathak" }],
  "search": null
}
```

A facet offers only the choices that would give results. A listing block is kept even when it is empty, so the
page can say "nothing found".

## How a page is put together

1. Find the template and its subject (above).
2. Ask the intent provider about the visit. On the live site that is `NoIntent`, which gives depth `none`, so every
   visitor gets the baseline composition. `SITE_API_INTENT=mock` gives six made-up states instead, by `visit_id`.
   Depth comes from confidence: none below 0.20, hints to 0.40, partial to 0.65, full from 0.65. Intent that is
   not coherent counts as `none`.
3. Take the template's active baseline placements whose block is in use and whose time window (`starts_at` to
   `ends_at`, India time) includes now. With depth above `none`:
   - a block whose own learning states or confidence range leave the visitor out is dropped from a zone that can
     be skipped;
   - a personalised placement (`replaces_placement_id`) whose experience, learning states and confidence match
     takes its baseline's place; the highest priority wins. Hints change at most one block, in guidance or
     continuation. Partial changes one or two. Full changes most, but keeps at least 35% of the page;
   - at full depth the decision zone moves up to straight after orientation (its `promote_confidence`, 0.65);
   - a variant of the block with learning states or a confidence range that hold the visitor wins over the
     placement's own variant, by priority.
4. Fill each slot from its `cms_slot_fill`: `text`, `entity` (a field of the page's subject), `query`, `picked`
   (hand-chosen, in order), or `recommend` (runs its query until the engine exists). A fill that no longer passes
   `app.fill_rules.check_fill` is skipped. Only live content is shown: a picked draft is dropped, and reviews must
   be approved and have words.
5. An empty slot takes its `fallback_value` (for example the hero picture `site/defaults/hero.webp`).
6. A block whose required slot is still empty is left out.
7. A button's style is its fill's own style. Otherwise a slot named `cta` or `cta_primary` is `primary` and any
   other is `inline`. With depth above `none`, the `cta` and `cta_primary` buttons instead take the boldest
   `cms_cta_style` that the confidence allows. Sticky and floating go only to the first of them in the decision
   zone, and the others get at most `primary`.

## Caching

| Request | `Cache-Control` |
|---|---|
| Without `visit_id` (and 404s, and the sitemap) | `public, max-age=60` (`SITE_API_CACHE_SECONDS`) |
| With `visit_id` | `private, no-store` |

## Additions to the PDF's shape

- `page`: what the website needs for the `<head>`, redirects and the subject.
- `placement_id`, `variant_config`, `heading` and `listing` on each block.
- `kind` on every object a slot can hold, so the website can tell them apart without guessing.
- The request is a `GET` with the path and filters as query parameters, so a CDN can cache it.
