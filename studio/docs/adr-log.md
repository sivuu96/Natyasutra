# Architecture decision records: non-content

Status: **working log.** Records decisions made while reviewing the legacy schema that belong to other domains (revenue, commerce, product, navigation, engagement) or to how legacy tables are routed. Content decisions live in `content-model.md`, section 12.

Format: each record has a status (Accepted, Open), the context, the decision, and the consequences. Numbers are stable. Superseded records stay in the log, marked as superseded.

| ADR | Title | Status | Domain |
|---|---|---|---|
| 001 | Payments stay in revenue; content references projects | Accepted | Revenue |
| 002 | Archive the legacy admin menu; design admin navigation afresh | Accepted | Admin |
| 003 | `tb_product` is the source for `prd_product`; correct PDF section 12.3 | Accepted. Check closed: no other products table | Commerce / product |
| 004 | Public site navigation design | Accepted for launch, confirmed by the product owner | Composer (`cms_`) |
| 005 | Engagement migration: rating codes and activity rows | Accepted: codes mapped, 4 NULL test rows deleted | Engagement (`eng_`) |
| 006 | Routing of legacy tables outside the content domain | Accepted | Cross-domain |
| 007 | Contributor registry is owned by usr | Accepted | Identity (`usr_`) |
| 008 | Entitlements record for renewal pricing | Accepted, design open | Transactions (`txn_`) |
| 009 | Page compositions are data, with a neutral baseline per page | Proposed, built in `058` | Composer (`cms_`) |

---

## ADR-001: Payments stay in revenue; content references projects

**Status:** Accepted. Chosen as option A over the recommended option B.

**Context.** `tb_project` has three rows. "Test Project" is test data. "GG Mohiniyattam" and "Gita Govindam Mohiniyattam" are real productions. `tb_class_music_payment` has eight payments to artists and gurus, from 100 to 25,000. Each payment points at a project. The second production's name matches the "Gita Govinda" collection, so the link to content is real.

**Decision.** A project is a content collection with `kind = project` in `cnt_collection`. Its two real productions migrate. "Test Project" is excluded. Each payment row references the project's `cnt_item` id, and the payment rows stay in the revenue domain (`rev_`).

**Boundary rule.** Content holds a project as a grouping. Money lives in `rev_`. Content may read payment data through the revenue design but never writes it.

**Alternative considered.** A `rev_project` table would keep the project entirely in revenue. The recommendation was that option. It was not chosen, so the boundary rule is the guard.

**Consequences.**
- The revenue design must include the payment table, with a reference to the project's content id.
- Reviews of the content schema must check that no money column has crept in.
- If a project's money needs to be reported by content kind, that report reads through the revenue design.

---

## ADR-002: Archive the legacy admin menu; design admin navigation afresh

**Status:** Accepted.

**Context.** `tb_menu` has 125 rows. All of them describe the old CodeIgniter admin sidebar. Examples are "Dashboard", "Category List/Add", "Guru List/Add", "Free Class" and "Latest updates". The URLs point at old CI routes such as `buyers/summary` and `guru/listview`. None of the rows is a menu for the public site.

**Decision.** Archive `tb_menu` with `tb_admin`, as `cms_archive_*`. Do not migrate its rows. The new admin's navigation is designed afresh.

**Consequences.**
- The old sidebar's order and grouping are not carried over automatically. If they are wanted, they're taken from the archive export by hand.
- The public site's navigation has no legacy source, so it needs its own design. That's ADR-004.

---

## ADR-003: `tb_product` is the source for `prd_product`; correct PDF section 12.3

**Status:** Accepted. The check is closed (see below).

**Context.** The architecture PDF, section 12.3, lists `products` as "orphaned, no relation to `prd_product`", and as dropped. The dump has no table called `products`. It has `tb_product`, with six rows:
- Three live products: "2021 Planner" (`NS01/2021`), "The Circle of Life" (`NS02/2022`) and "Celebrating the Natives of Kerala" (`NS03/2023`). All are active.
- Three test rows: "test", "testing" and "test31", all with status 2.

`tb_product_delivery` links 40 purchases to deliveries, and it references live products. So the products are in use, which doesn't fit "orphaned".

**Decision.** `tb_product` is the source for `prd_product`. The three live products migrate. The three test rows are excluded and listed in the exclusion report. Purchase links keep their product ids.

**Actions.**
- Ask for PDF section 12.3 to be corrected. The description doesn't match the data.
- Check closed (business): the only product table is `tb_product`. No separate `products` table exists.

**Consequences.** Commerce keeps its purchase history for the live products. The PDF is wrong until corrected, so anyone reading it alone will be misled.

---

## ADR-004: Public site navigation design

**Status:** Accepted for launch, on recommendation. Revisit if admins need to edit menus without a deployment.

**Decision (on recommendation).** For launch, the public site's navigation is defined in code: routes and menu groups live in the application, and changes ship with a release. Menu data moves into `cms_` only if admins need to change it without a deployment. This avoids building a menu editor before it's needed, and it can't point at a page that no longer exists.

**Context.** The legacy data holds only the admin sidebar (ADR-002). No table describes the public site's navigation: the menus, their order, or which items show for which visitor. The page composer (`cms_`) decides what content appears, but not the navigation around it.

**Questions to answer.**
1. Are menus data (editable by admins) or code (defined in the application)?
2. How are menu items ordered, and can they be scheduled or hidden?
3. Do menu items change with visitor state, such as signed in, or with the learning-state intent from the composer?
4. Does a menu item point at a content item, a collection, a page, or an external URL?

**Dependencies.** The composer's zone and block model (`cms_zone`, `cms_block`), and the visitor context (`ctx_`).

**Consequences until decided.** The public site has no designed navigation model. Nothing is migrated for it, because there's no legacy source.

---

## ADR-005: Engagement migration: rating codes and activity rows

**Status:** Accepted. Activity routing is accepted. The `item_type` and `admin_approval` codes are mapped. The 4 NULL-type rows are test data and are deleted.

**Context.**
- `tb_rating_review` has 169 rows. Its `item_type` values are 1 (161), 5 (4) and NULL (4). The item ids match the video and programme ids, and the code meanings are not confirmed.
- `tb_music_list` has 3,177 rows. 591 have a user, and 2,586 don't. The rows with no user have a session id, a time and an IP address. They look like activity records, not playlist membership.

**Decision.**
- **Activity rows (accepted).** The 2,586 anonymous `tb_music_list` rows go to `eng_events`, with `event_type = legacy_music_list`. The session id and time are kept. The IP address is dropped, in line with the privacy rule in `auth-rbac.md`.
- **Rating codes (mapped, business answer).** `item_type` 1 is a programme, 5 is a product, and 2 is a video (none in the dump). The 4 NULL rows are test data and are deleted. `admin_approval`: `a` published, `p` pending and hidden, `r` rejected and hidden. Ratings load with these mappings.

**Consequences.**
- `eng_events` must accept legacy event types, and the event type list must say which are legacy.
- `cnt_item_stats` is rebuilt after ratings are loaded, so the rating figures on content can't be migrated before the codes are settled.

---

## ADR-006: Routing of legacy tables outside the content domain

**Status:** Accepted.

**Context.** Several legacy tables were found while reviewing content, but they belong to other domains or are no longer needed. This record says where each one goes, so none is lost between domains.

**Decision.**

| Legacy table | Rows | Goes to | Reason |
|---|---|---|---|
| `tb_common_settings` | 34 | App configuration | Image size and format specs, not content |
| `tb_banner` | 1 | `cms_block` (hero) | Composer |
| `tb_whatsnew_home` | 86 | Retired | Hand-picked homepage list, replaced by composer slots |
| `tb_guru_art_forms` | 39 | `usr` (guru to category link) | Identity and profile |
| `tb_music_artist_category` | 54 | `usr` (artist to category link) | Identity and profile |
| `tb_countries` | 249 | `dim_` reference | Addresses in commerce, profiles in usr |
| `tb_states` | 37 | `dim_` reference | As above |
| `tb_mobile_country_codes` | 246 | `dim_` reference | As above |
| `tb_marital_status` | 5 | `dim_` reference | Profile data |
| `tb_product_delivery` | 40 | `txn_` (commerce) | Purchase to delivery link |
| `tb_class_music_payment` | 8 | `rev_` (revenue) | Payments, see ADR-001 |

**Consequences.** Each receiving domain's design must include the tables routed to it, or the routing becomes a loss. The usr, dim, txn and rev designs are the owners.

---

## ADR-007: Contributor registry is owned by usr

**Status:** Accepted. Chosen as option A over a content-owned registry (B) and keeping the four legacy tables (C).

**Context.** Gurus, music artists, artists with no login, and producers are currently in four legacy tables: `tb_guru_basics` (20 rows), `tb_music_artist` (24), `tb_other_artist` (6) and `tb_producer` (1). Content needs to credit people on items. The auth design already has `usr_account_contributor`, which connects a login account to a contributor record.

**Decision.** A single `usr_contributors` table in the usr domain holds every guru, artist and producer, with a type column. Content references it by `contributor_id` through `cnt_item_contributor`. `usr_account_contributor` connects a login account to a row.

**Consequences.**
- The usr design must include `usr_contributors` and its type column.
- Content never owns identity. It stores only the id and the role.
- Migration merges the four legacy tables into one. Duplicates across them are reported and resolved by hand.
- The Gurus group's design work is absorbed into this table, rather than being a separate dependency.

---

## ADR-008: Entitlements record for renewal pricing

**Status:** Accepted in principle. Expiry confirmed. The table design is open, and txn owns it.

**Context.** Legacy package codes give two kinds of price. `f` is a fresh purchase. `r` is a renewal price for an existing customer whose access has run out. To show a renewal price correctly, the system must know, for each customer and item, when access started and when it ends. Nothing in the current designs records that. The orders table records what was bought, not what access it grants.

**Decision.** A renewal price, where one exists, is shown only to customers whose access has run out (content decision 9). Otherwise the fresh price applies. The transaction domain (`txn_`) keeps an entitlements record: one row per customer, item and purchase, with the access start and end. The content model only holds the price kind (`fresh` or `renewal`).

**Consequences.**
- The txn design must include an entitlements table, linked to the order line that granted the access.
- Renewal eligibility is read from entitlements, not from the price table.
- Migration cannot build entitlements from legacy data alone, because the dump doesn't record access periods per customer. Until the txn design is settled, renewal prices stay inactive.
- Access expires automatically when its validity period passes (content decision 9). Confirmed by the business: the live site works this way.
- Paid product access (legacy `cost_type` 2) is time-limited. When the subscription period ends, access is blocked until it is renewed. This is mapped to `access_model = subscription` in the content model.
- Transaction status codes (business answer): 1 initiated, 2 proceed to payment gateway, 3 success, 4 failure, 6 refunded. Code 2 is time-limited: the payment must be completed in the same browser window. These belong to the txn order design. Their legacy source table is not yet identified.

---

## ADR-009: Page compositions are data, with a neutral baseline per page

**Status:** Proposed by engineering and built in `058_page_composer.sql` (2026-12-17). It departs from the PDF's
wording, so it needs the product owner's confirmation.

**Context.** The PDF (sections 3.4 and 9) says the composer "does not use precomputed configuration tables", and
reasons from block metadata and visitor intent. The same PDF requires a neutral baseline for every page that works
for any visitor (section 4.3). Phase 1 of its roadmap is a static website, with no intent to reason from. Editors
also need to choose the homepage's words and the featured gurus and classes. Until `058` the `cms_` tables held the
design vocabulary only (zones, layouts, blocks, slots, variants, button styles), and nothing said which blocks a
page shows or what fills them.

**Decision.**
- Each page the composer builds is a row in `cms_page_template`: a fixed page of the site (linked to
  `cnt_site_page`), or the template for every page about one kind of subject (every class, every guru).
- The baseline is a set of `cms_placement` rows: blocks in zones, in order. Each slot is filled from one source
  (`cms_slot_fill`): the editor's text, a field of the page's subject, a query, a hand-picked list
  (`cms_slot_pick`), or the recommendation engine.
- Personalisation is a placement that **replaces** one baseline placement when the visitor matches its conditions
  (experience, learning states, confidence). A database check stops a baseline placement from having conditions.
  Personalisation can therefore change what fills a page, never its structure.
- What may go in each slot is checked by one module, `src/admin/app/fill_rules.py`, shared by the admin and the
  public site API.

**Consequences.**
- The composer still reasons from block metadata and intent, but only when choosing between a baseline placement
  and its replacements.
- The baseline is seeded in `058`, so a migrated database has a valid page for every fixed page and every subject.
  The admin will edit it (composer step 5).
- `fill_rules.py` is the contract for the `config` JSON. A change to it must keep the seeded compositions valid. The
  test `test_every_seeded_composition_passes_the_fill_rules` checks this.

---

## Open questions for the next session

| Record | Question | Owner |
|---|---|---|
| ADR-008 | Table design for the entitlements record, and the legacy source table for the transaction status codes | Transactions (`txn_`) |

Answered and recorded: ADR-003 (no other products table), ADR-005 (rating item types, approval codes, NULL rows excluded as test data), ADR-008 (expiry, renewal fallback, transaction status codes, checkout time limit).

The content-side questions are in `content-model.md`, section 12.5.
