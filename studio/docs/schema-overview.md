# Schema overview

The target database is MySQL 8.0+, InnoDB, utf8mb4. The schema is in `src/db/ddl/`: 118 tables.
Files run in name order, each once, and are recorded in `schema_migrations` (`db/migrate.py`). A file that has
been applied is never edited: a change goes in a new file.

**Baseline (2026-12-11).** The 47 files that built the schema during the reviews (`001_auth.sql` to
`047_bundles.sql`) were squashed into one baseline, the `000_*.sql` files, written from the schema they built
by `db/tools/make_baseline.py`. An empty database built from the baseline is identical to one built from the 47
files (every `SHOW CREATE TABLE` and every seed row). The 47 files, and the scripts that loaded the old site's
data into the new schema and repaired it, are in git under the tag `before-squash`.

- A database already built from the 47 files (dev) is recognised by `db/migrate.py`: it records the baseline as
  applied without running it. One that stops part way through them is refused.
- New changes go in new files numbered from `048`. Each table keeps its explanation in the baseline; a note
  marked `(NNN_name.sql)` came from that older file.
- One-off fixes to data do not go in `db/ddl`; they are scripts, run once and then removed. The schema files hold
  structure and reference (seed) rows only.
- Before go-live the files added after this baseline can be squashed again the same way (steps in
  `db/tools/make_baseline.py`).

Companion documents: `content-model.md` and `auth-rbac.md` (the reasoning behind phases 0 to 2), `adr-log.md`
(decisions), and `open-questions.md` (what still needs the business).

## The baseline files

| File | What it holds |
|---|---|
| `000_01_reference.sql` | The `dim_` lists: categories (art forms), roles, class sections, levels, countries, languages, the visitor-context lists |
| `000_02_accounts.sql` | `usr_accounts`, roles, one-time sign-in codes, customer sessions, permissions and policies, `cfg_setting`, and the sign-in and admin action logs |
| `000_03_visitors.sql` | `ctx_` tables: visitors, visits, intent and conversation state |
| `000_04_people.sql` | Artists and gurus (`usr_contributors` and their profiles, links and areas), customer profiles, learner profiles, bank accounts |
| `000_05_content.sql` | `cnt_item` and everything about it: collections (classes, albums, galleries, bundles), media, articles, pages, prices, tags, pictures, people, Latest, art form quotes, `prd_product` and the content change log |
| `000_06_shop.sql` | Carts, orders and their lines, payments, refunds, access (`txn_entitlement`), discounts, delivery and shipments, the order status log |
| `000_07_revenue.sql` | Deduction heads, rates (`rev_rate`), class exceptions and old-site rules, revenue entries and lines, payouts |
| `000_08_pages.sql` | The page builder: zones, layouts, blocks, slots, variants, call-to-action styles |
| `000_09_engagement.sql` | Events, reviews, feedback, certificate downloads |
| `000_10_archive.sql` | `cms_archive_*`: old-site tables kept for reference, without passwords or IP addresses |
| `000_11_seed.sql` | The reference rows the site starts with: permissions and policies, the fixed lists, the page builder setup, site pages |

## Our names against the architecture PDF

The PDF's full table list is in an addendum that does not exist in the repository, so these are matched from the
names the PDF does give.

| PDF name | Here | Note |
|---|---|---|
| `usr_users` | `usr_accounts` and `usr_account_roles` | One row per login. Roles are rows, so one person can hold several |
| `usr_profiles` | `usr_customer_profile` (customers) and `usr_contributor_profiles` | Split by who the person is. Renamed in `057` |
| `usr_descriptions` | `usr_contributor_descriptions` | |
| `usr_profile` | `usr_learner_model` | Called `usr_learner_profile` until `057`. Renamed because a customer profile already means personal details |
| `usr_profile_interest`, `usr_profile_journey` | `usr_learner_interest_score` (renamed in `057`) and `usr_profile_journey` | The score is worked out by the system. A customer's chosen interests are in `usr_customer_interest` |
| `cnt_programme`, `cnt_video`, `cnt_music_album`, `cnt_article` | `cnt_item` plus `cnt_collection`, `cnt_media`, `cnt_article` | One supertype so any block can show any content |
| `cnt_programme_video`, album and gallery links | `cnt_membership` | One link table |
| `cnt_programme_artist`, `cnt_music_album_artist` | `cnt_item_contributor` | |
| `cnt_article_category` | `cnt_item_category` | |
| `dim_category`, `dim_experience`, `dim_learning_state`, `dim_conversion_trigger` | same names | |
| `dim_journey_step` | not created | The PDF keeps journey steps in code until a team needs to edit them |
| `txn_order` | `txn_order` and `txn_order_item` | |
| `ctx_visit` | `ctx_visits` | Plural, with `ctx_visitors` for the browser |
| `ctx_signal` | `eng_events` | The same thing. The 22 signal types are its `event_type` values |
| `ctx_intent_state`, `ctx_intent_dimension`, `ctx_conversation_exchange`, `ctx_conversation_signal` | same names | |
| `eng_rating_review`, `log_login_attempts`, `prd_product` | same names | |
| `cms_zone`, `cms_layout`, `cms_block`, `cms_block_slot`, `cms_block_variant`, `cms_cta_style` | same names | |
| `cms_archive_*` (16) | `cms_archive_*` (8) | The addendum that lists the other eight is missing |
| `cms_conversation_config` | not created | The PDF defers it until the conversation agent is built |

## What is deliberately not created

- Discussions and evaluations (`eng_`): on hold, no design and no legacy data.
- MFA and token tables (`usr_mfa_factors`, `usr_mfa_recovery_codes`, `usr_tokens`): sign-in is the emailed PIN.
  Customers will sign in the same way, with a code sent to their email, so there are no passwords to reset.
- A refund table, a stock table, a tax-rate table and a statements table: no design yet. See
  `open-questions.md` entries 10, 15, 17 and 28.
- Anything in the legacy `ci_sessions`, `student_login_attempt_failed` and `tb_student_login_log` tables: dropped.
  Login history starts again in `log_login_attempts`.

## What has and has not been checked

- `db/tests/test_ddl.py` checks every file without a database: statement shape, one creation per table,
  foreign keys pointing at earlier tables, key columns that exist, unique foreign key names, no accidental bind
  parameters, that every statement parses as MySQL, the seed rows against each other, that the archive holds no
  password or IP columns, and that new files come after the baseline. `admin/tests/test_models_match_ddl.py`
  checks the app's models against it.
- CI applies the files to MySQL 8.4 twice (the second run must change nothing) and runs the admin on the result.
- The baseline was checked against a database built from the 47 older files: identical tables and seed rows.
