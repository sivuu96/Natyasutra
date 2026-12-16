# Semantic model: review and recommendation

Status: **decided, partly built.** This is the second version. The first version proposed rebuilding the schema
around a few generic tables (`party`, `term`, `place`, `attachment`, `offer` and others). This version tested each of
those ideas against the schema on `v1` (the `000_*` baseline files plus `048` to `056`) and the code that uses it.
**Most of the generic merges do not survive.** The five renames in 4.2 are approved and written as
`057_rename_tables.sql` (not yet applied to MySQL). The archive tables stay as they are (4.1). The rest is listed in
section 4.

## 1. Corrections to the first version

| First version said | What the schema and code show |
|---|---|
| "About 105 tables today" | **122** tables: 114 product tables plus 8 `cms_archive_*` |
| About 80 tables after the change | Not derived from a count. Only the eight archive tables could leave without losing a guarantee, and they were kept (4.1), so the schema stays at 122 (section 5) |
| "19 `dim_` tables become two" | They do not share a shape. Only six are plain code and label lists (section 3.1) |
| Every table is mapped | About 16 tables were not mentioned at all, among them `cnt_attribute`, `dim_attribute_key`, `cnt_content_section`, `cnt_page`, `cnt_item_stats`, `cnt_art_form_quote`, `cnt_article_link`, `rev_rate`, `rev_split_rule_item`, `usr_contributor_tag`, `usr_contributor_picture` and `dim_publication` |
| Interests and areas are "the same kind of fact" | They are not: one is what a customer chose, the other is a score the system worked out (section 3.7) |
| The coupon drop (`032`) is part of the work | Already done upstream. The baseline has no coupon tables |

The counts come from the DDL files in `src/db/ddl/`. They have not been checked against a live database.

## 2. What the schema already does well

The goal was a model that is elegant, easy to understand and extensible. Much of that is already in place, and a
rebuild would risk it:

- **Lists are rows.** A new language, level, track type or contributor role is an insert. Every `dim_` list has the
  same `code`, `label`, `sort_order`, `is_active` columns where it is a plain list.
- **Facts about an item are open-ended where they should be.** `cnt_attribute` with `dim_attribute_key` is already a
  typed key-and-value store, so a new item fact needs no migration.
- **Rules are data.** Permissions and policies, split rules and rates (`rev_rate`), discounts, and page blocks
  (`cms_block`, `cms_block_slot`) are rows, not code.
- **One supertype for content.** `cnt_item` plus `cnt_collection`, `cnt_media`, `cnt_article` and `cnt_membership`
  means any block can show any content. That is the same idea as the first version's `item`.
- **Prefixes tell the reader the area.** `usr_`, `cnt_`, `txn_`, `rev_`, `eng_`, `ctx_`, `cms_`, `dim_`, `log_`.

So the schema is not tangled. The real problems are a few confusing names, eight dead tables, and some columns that
should leave once the legacy load is closed.

## 3. The first version's proposals, tested

Each row says what was proposed, what the schema shows, and the verdict.

### 3.1 One `term` table for the dimensions: **reject**

- Of the 19 `dim_` tables, six are plain lists: `dim_article_type`, `dim_contributor_role`, `dim_language`,
  `dim_marital_status`, `dim_section_type` and `dim_track_type`. Each is referenced by one or two tables.
- The rest carry real columns that a shared table would push into an untyped `meta` column:
  `dim_category` and `dim_level` have parent, SEO title, SEO description and share image; `dim_class_area` has
  `item_noun`, `item_noun_plural` and `audio_download_after_days`; `dim_learning_state` has `state_no`, user goal
  and platform goal; `dim_referral_source` has a foreign key to `dim_experience`; `dim_countries` has ISO codes and
  a dial code.
- Merging only the six plain lists saves five tables and costs the database's own check that a language id is a
  language. That is a poor trade for a handful of one-column lookups.
- `dim_category` is referenced by 9 tables, `dim_countries` by 5, `dim_states` and `dim_level` by 3. Those foreign
  keys are the model's strongest guarantee. Keep them typed.

### 3.2 `party` replacing accounts and contributors: **reject for now**

- A contributor (an artist or guru) does not need a login. Many come from the old site with no account.
  `usr_contributor_links` joins a login to a contributor, with `verified_at`. That is the correct shape, and
  ADR-007 chose it on purpose.
- `usr_` has 24 tables and the admin code is built on accounts and contributors as two things. A merged `party`
  would touch sign-in, permissions, content credits, revenue and bank accounts for no new capability.
- Revisit only if a third kind of person appears that needs both a login and a public profile in the same way.

### 3.3 `place` replacing countries and states: **reject**

Countries have ISO codes and a dial code, states have only a name and a country. One hierarchy table would carry
nullable columns for both, to rewire 8 foreign keys. No new capability.

### 3.4 `contact_point` and a `login` split: **reject**

Email and phone live on a handful of profile tables. A separate contact table, and splitting accounts into
`party` and `login`, would change sign-in, which is working and covered by tests. The one real gain, several
emails per person, has no requirement behind it. Add it when someone asks.

### 3.5 Refunds as payments: **reject**

`txn_payment` is an attempt at the gateway (gateway ids, gateway status, `legacy_gateway_status`). `txn_refund` is
a decision (reason, reference, `took_access`, who did it). They have almost no columns in common. One table would
be mostly empty columns, with a `kind` flag deciding which are meaningful.

### 3.6 Ratings and feedback as one `review`: **reject**

`eng_rating_review` is a star rating and review on an item, with moderation, and `049` made it one per person.
`eng_feedback` is a contact and suggestion form with name, email, address, an uploaded image and a reply. They are
different things that happened to share the word "feedback".

### 3.7 `party_term` for interests and areas: **reject (this one contradicts the model's own rule)**

`usr_account_interests` is what a customer chose. `usr_profile_interest` is a score the system worked out, with a
decay factor, which can be rebuilt from events. Putting both in one table mixes a fact with a derived value. The
first version said derived values must never be treated as truth, and then merged them anyway.

### 3.8 Polymorphic `attachment`: **reject**

`cnt_item_media` and `usr_contributor_picture` are typed links with real foreign keys. A table keyed by an owner
type and an id cannot have foreign keys, so a deleted item would leave dangling rows that only a nightly job finds.

### 3.9 `offer_rule` replacing audience, window and limits: **reject**

Audience rules, time windows and usage limits have different columns. One table with a `kind` column holding them
is the entity-attribute-value pattern, and it removes the check constraints that protect them (`discounts.md`
explains why each exists). The discount tables were designed recently and have tests. Leave them.

### 3.10 One `history` table for everything: **reject**

- `log_content_changes` has a typed `action` enum, a foreign key to `cnt_item`, a `changed_fields` list and
  millisecond timestamps. `log_admin_actions` has a free-text action and a target type and id with no foreign key.
  `log_order_status` records from-status and to-status.
- Merging two of them saves one table and loses a foreign key, an enum and millisecond time. The same
  item-history query already works on the existing index `ix_ccl_item`.
- The overlap is smaller than it looks: one place in the code writes content changes, and admin actions go through
  `audit()`. Keep three, and keep each one's purpose written above it.

### 3.11 One `legacy_map` table: **reject, but schedule the removal**

The `legacy_id` and `legacy_table` columns appear in 8 baseline files (about 66 column lines). The loader uses them
to be safely rerunnable, and some carry unique keys (for example `uq_discount_legacy_coupon`). Moving them to one
table would lose that. The right fix is to **drop them after the legacy load is closed** (item 4.3).

## 4. What to do

These are the changes that hold up. They are ordered cheapest first. Each is an additive migration or a documented
decision, and none needs a rebuild.

### 4.1 The eight `cms_archive_*` tables: **keep, decided**

- Nothing in the application reads them. The only reference outside the baseline is `make_baseline.py`.
- They are easy to tell apart from the other tables: all eight start with `cms_archive_`, and they sort together
  (`cms_archive_admin`, `_banner`, `_common_settings`, `_editor_images`, `_faq`, `_menu`, `_payment`,
  `_whatsnew_home`). So no new prefix is needed and nothing is moved or dropped.
- One caution: `cms_` otherwise means the page composer, so a reader may take them for composer tables. Say in
  `schema-overview.md` that they are copies of old-site tables that nothing reads. Applied schema files are never
  edited, so the note does not go in `000_10_archive.sql`. If they ever
  cause confusion, rename them to start with `arc_`. That is a one-line `RENAME TABLE` file, done the same way as
  `057`.
- The size therefore stays at 122 tables, 114 of them in use (section 5).

### 4.2 Rename tables whose names mislead: **approved, written as `057`**

This is the largest gain for "easy to understand", and the cheapest. `RENAME TABLE` is quick in MySQL and foreign
keys follow it. Each table is mentioned in only two to five files outside the DDL.

| Now | Suggested | Why |
|---|---|---|
| `usr_contributor_links` | `usr_account_contributor` | It joins a login to an artist. Its name suggests links such as websites, which is `usr_contributor_social_links` |
| `usr_profiles` | `usr_customer_profile` | Customer personal details. Collides in meaning with `usr_learner_profile` and `usr_contributor_profiles` |
| `usr_learner_profile` | `usr_learner_model` | What the system infers about a learner. It is not something a person fills in |
| `usr_profile_interest` | `usr_learner_interest_score` | A score, not a stated interest |
| `usr_account_interests` | `usr_customer_interest` | A stated interest or topic. The pair then reads as stated against inferred |

The schema overview already notes the `usr_profile` and `usr_profiles` collision, so this has been a known problem.
Renames must be done together with the ORM models (`admin/app/models.py`) and the test `test_models_match_ddl`.

**Done in this change:** `src/db/ddl/057_rename_tables.sql` (one `RENAME TABLE` statement, so all five happen or none),
the four ORM table names in `admin/app/models.py` (`usr_profile_interest` has no model), the one raw-SQL reference in
`db/fixes/fourteenth_review.py`, and the table names in `schema-overview.md`, `adr-log.md` and `auth-rbac.md`. The tests
accept `RENAME TABLE` only in a file named `*_rename_*`, and check that a rename takes an existing table to a free
name. All 378 admin and schema tests pass. The migration itself has not run on MySQL. The CI job
`Admin on real MySQL 8.4` is the first real check.

**Left for later:** `usr_profile_journey` still has the old `usr_profile_` prefix although it belongs to the learner
model, and `usr_learner_interest_score.profile_id` still points at `usr_learner_model`. They were not in the approved
list, so they were not touched. Rename them in a later `*_rename_*` file if you want the whole group to read the same.

### 4.3 Close the legacy trace

After the legacy load is signed off, one migration drops the `legacy_id` and `legacy_table` columns and their keys.
This is a removal, not a redesign. Until then keep them, because the loader needs them. Record the sign-off date in
`open-questions.md` so the removal does not wait forever.

### 4.4 Rules that keep the model from growing back

These cost nothing and keep the model understandable as it grows:

1. **A list is a `dim_` table with `code`, `label`, `sort_order`, `is_active`.** Anything with more columns than that
   gets its own typed table and says why in a comment.
2. **A link between two things is a table with a foreign key to each.** No owner-type-and-id columns.
3. **A fact that can be rebuilt from events is stored separately from a fact that was chosen,** and the name says
   which (item 4.2).
4. **Money and history rows are only inserted.** The app user's database grants should say so (`natya_app`: insert
   only on `log_` and money tables). This is a grant change, not a schema change.
5. **A rule that varies by kind of rule gets a table per kind,** not a `kind` column on a shared table.

### 4.5 Add what is genuinely missing

The first version looked at tidying and missed gaps that matter more:

- **Stock** (`open-questions.md` entry 17) and **contributor statements** (entry 28) have no table and no design.
  Tax is stored per order line, but there is no tax-rate table (entry 10).
- **Documents out of step with the schema.** ADR-008 still says the entitlements table design is open, and entry 15
  still says there is no refund table, but `txn_entitlement` and `txn_refund` both exist. Update both so the next
  reader is not misled.
- The grants in item 4.4(4) are not applied yet, so the "append only" rule is a convention, not enforced.

## 5. Size, honestly

| | Tables |
|---|---|
| Today (`v1`, with `056`) | 122 |
| Of which the eight archive tables, kept (item 4.1) | 8 |
| First version's target ("about 80") | An estimate, not a count. Reaching it would mean merging tables whose columns differ, and each merge in section 3 loses a foreign key, a constraint or an enum |
| This version's result | 122, with 114 in use. The same guarantees, clearer names, and the legacy columns gone later |

The first version tried to reduce the count. The count is not the problem. A schema of 114 tables in use, in nine clear
areas is readable, and the remedy for readability is names and comments, not fewer tables.

## 6. Decisions

| # | Question | Answer |
|---|---|---|
| 1 | Archive tables: drop, move, or keep? | **Keep.** Their `cms_archive_` prefix is distinctive enough (4.1) |
| 2 | The five renames | **Approved**, and done in `057` (4.2) |
| 3 | Who signs off that the legacy load is finished? | **Admin** (recorded from the reply "Admin"). Confirm which person or role this is, and add the date to `open-questions.md` when it happens |
| 4 | Enforce the append-only rule with database grants on `natya_app`? | **Yes**, recorded from the reply "Admin, sure". Not built. It is a grant change and needs the DBA to apply it. A correction then becomes a new row, not an edit |

Items 3 and 4 were recorded from a short reply that could be read two ways. If either was meant differently, change
this table.

## 7. What is left

1. Apply `057` on real MySQL through the CI job `Admin on real MySQL 8.4`. Nothing here has been applied to MySQL.
2. Write the grant change for `natya_app` (decision 4) as a script in `src/infra/ec2/`, since grants are not schema
   files.
3. Close the legacy trace (4.3) after the sign-off in decision 3, as one `*_drop_*` migration.
4. Fix the documents that are out of step with the schema (end of 4.5), and refresh `schema-overview.md` for the
   baseline and for `048` to `057`. It still lists the old file layout.
5. Optional: rename `usr_profile_journey` to match the group (4.2), and add the archive note to `schema-overview.md`
   (4.1).
