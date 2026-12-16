# Semantic model: recommendation

Status: **proposal, not built.** No migration or code has been written for this. The table counts are estimates from reading the DDL files, before they were squashed. They have not been checked against a live database, and the exact count should come from the mapping in section 5 once someone agrees to it.

File numbers in sections 4 and 5 are the pre-squash numbers. Files 001 to 047 were squashed into the `000_*` baseline files in `src/db/ddl/` (see `db/tools/make_baseline.py`). The originals are under the git tag `before-squash`. The latest numbered migration on `v1` is `056`.

## 1. The idea

Every fact in the system is one of seven kinds:

| Kind | Meaning | Examples |
|---|---|---|
| **party** | A person or organisation | customer, teacher, artist, admin |
| **thing** | Something sold or shown | class, video, album, article, product, offer |
| **term** | A value in a named list | dance form, track type, language, contributor role, theme |
| **link** | Who or what relates to what, in what role | item credited to a party, item in a category, party's area |
| **money fact** | An order, a payment or refund, a split of revenue | order line, payment, payout |
| **event** | Something happened. Never edited | page view, sign-in, rating, certificate download |
| **rule** | A condition stored as data | discount audience, time window, split rule |

The test for a new feature: adding a category, a role, a list value or a rule should be a row. Only a new kind of thing should need a new table.

## 2. Core concepts

| Concept | What it is | Replaces (today) |
|---|---|---|
| `party` | Anyone with a name | `usr_contributors`, the identity parts of `usr_accounts` |
| `login` | A way to sign in to a party: email, PIN, sessions | `usr_accounts`, `usr_login_pins`, `usr_customer_session` |
| `party_role` | Customer, contributor, admin, superadmin, held by a party | `usr_account_roles` |
| `contact_point` | An email, phone, WhatsApp or social link, one row each | email and phone columns on the profile tables, `usr_contributor_social_links` |
| `place` | Country, state, city, in one hierarchy | `dim_countries`, `dim_states` |
| `term` and `term_scheme` | Every category, in named lists | 17 `dim_` tables, `cnt_tag`, `cms_zone`, `cms_cta_style`, `rev_deduction_head` |
| `item` | Something that can be sold or shown, with typed details | `cnt_item` and its detail tables |
| `item_term` | An item's category, tag, theme or area, with a role | `cnt_item_category`, `cnt_item_tag` |
| `item_credit` | A party credited on an item, with a role | `cnt_item_contributor` |
| `party_term` | A party's areas, dance forms and stated interests, with a role | `usr_contributor_area`, `usr_contributor_categories`, `usr_account_interests` |
| `attachment` | A picture or file on an item or party, with a role | `cnt_item_media`, and the picture columns on the profiles |
| `offer` | A discount or promotion, with its codes, targets and rules as separate rows | the eight `txn_discount_*` tables |
| `order_line`, `payment` | What was bought, and money in or out. A refund is a payment with a negative kind | `txn_order_item`, `txn_payment`, `txn_refund` |
| `access_grant` | Access a customer has, and for how long | `txn_entitlement` |
| `split_rule`, `revenue_entry`, `payout` | The rules that split a sale, and the results | the `rev_` tables (keep their shape) |
| `event` and `review` | Activity, and what people said or rated | `eng_events`, `eng_rating_review`, `eng_feedback` |
| `history` | Append-only record of changes | `log_admin_actions`, `log_content_changes`, `log_order_status` |
| `layout`, `block`, `slot`, `variant` | The page composer's parts | the `cms_` tables |
| `cfg_setting` | Single values the business sets | `cfg_setting` (code, int_value) |

## 3. Rationalisation

- **Dimensions become terms.** About 19 tables become two: `term` and `term_scheme`. Scheme-specific fields (for example `value_type` or `allows_multiple`) go in a `meta` column. A new list is an insert, not a migration.
- **The eight discount tables become six.** `offer`, `offer_code`, `offer_target` (items or terms, included or excluded), `offer_rule` (audience, time window and limits, where the rule kind says which), `offer_party` (a hand-picked list of customers) and `offer_use` (redemptions). The discount design is in `discounts.md`. The change is about shape, not behaviour.
- **Refunds become payments.** One table holds money in and out, with a kind. Refund rules (took access, reason, actor) move into the payment row or into `history`.
- **Ratings and feedback become reviews.** One table with a kind, and one link to items.
- **Profiles lose their contact columns.** Email and phone move to `contact_point`, so a party can hold more than one.
- **Interests and areas become party terms.** A customer's stated interests and a teacher's areas are the same kind of fact.
- **Archives leave the product schema.** The eight `cms_archive_*` tables move to a `legacy_archive` schema that no product code reads.
- **Legacy trace moves to one table.** `legacy_id` and `legacy_table` columns (39 tables) become one `legacy_map` table.

## 4. Mapping of the unmapped tables

These were not covered in the earlier list. They are placed here so the mapping is complete.

| Table | File | What it holds | Proposed home |
|---|---|---|---|
| `cnt_latest` | 021 | "Latest" placement of an item, with an India-time expiry | `rule`: a placement row, `placement_kind = 'latest'`, on `item` |
| `cnt_site_page` | 023 | SEO and page metadata for a site path | `attachment`-like `page` concept, or a `cms` page table. Needs a decision (section 8) |
| `cfg_setting` | 026 | Business settings (code, int_value) | `cfg_setting`, kept as is |
| `usr_customer_session` | 030 | Customer sign-in sessions (token hash, end reason, ended by) | `login` session row |
| `txn_refund` | 029 | Refund of an order (amount, currency, reason, took access, actor) | `payment` with a negative kind |
| `usr_contributor_area` | 025 | A contributor's area, main category and guru level | `party_term` for the area, and a `party_term` attribute for guru level |

## 5. Full table mapping (estimate)

Tables are grouped by file. "Keep" means the table stays with the same shape. "Merge" means it becomes a term, a link, or part of another concept.

| File | Table | Decision |
|---|---|---|
| 001 | `usr_accounts` | Split into `party` and `login` |
| 001 | `usr_account_roles` | `party_role` |
| 001 | `usr_login_pins` | `login` (PIN) |
| 001 | `log_login_attempts` | `history` (sign-in attempts) |
| 001 | `usr_contributors` | `party` |
| 001 | `usr_contributor_links` | `contact_point` |
| 001 | `log_admin_actions` | `history` |
| 002 | 8 `dim_` lists | `term` and `term_scheme` |
| 002 | `cnt_item` | Keep as `item` |
| 002 | `cnt_collection`, `cnt_media`, `cnt_article` | Keep, as typed things |
| 002 | `cnt_membership` | Keep, as a link between items |
| 002 | `cnt_item_contributor` | `item_credit` |
| 002 | `cnt_item_category`, `cnt_item_tag` | `item_term` |
| 002 | `cnt_item_media` | `attachment` |
| 002 | `cnt_price` and similar | Keep (money) |
| 002 | `log_content_changes` | `history` |
| 004 | `dim_countries`, `dim_states` | `place` |
| 004 | `dim_marital_status` | `term` |
| 004 | `usr_profiles` | Keep the personal fields. Contacts move to `contact_point` |
| 004 | `usr_account_interests` | `party_term` |
| 004 | `usr_contributor_profiles`, `usr_contributor_descriptions` | Keep the profile fields, description becomes a `term`-keyed text |
| 004 | `usr_contributor_social_links` | `contact_point` |
| 004 | `usr_contributor_categories` | `party_term` |
| 004 | `usr_bank_accounts` | Keep (encrypted fields) |
| 005 | `usr_permissions`, `usr_policies`, `usr_policy_permissions`, `usr_policy_assignments`, `usr_policy_assignment_filters` | Keep. Permission and policy are already rule-shaped |
| 007 | `prd_product` | Keep as `item` with `kind = 'product'` |
| 007 | `txn_cart`, `txn_cart_item` | Keep |
| 007 | `txn_order` | Keep |
| 007 | `txn_order_item` | `order_line` |
| 007 | `txn_payment` | `payment` |
| 007 | `log_order_status` | `history` |
| 007 | `txn_entitlement` | `access_grant` |
| 007 | `txn_delivery_address` | Keep |
| 007 | `txn_shipment` | Keep |
| 008 | `rev_deduction_head` | `term` (stage in `meta`) |
| 008 | `rev_split_rule`, `rev_split_rule_line` | Keep (rules) |
| 008 | `rev_revenue_entry`, `rev_revenue_line` | Keep |
| 008 | `rev_payout`, `rev_payout_line` | Keep |
| 009 | `eng_events` | `event` |
| 009 | `eng_rating_review`, `eng_feedback` | `review` |
| 009 | `eng_feedback_item` | `review` detail or `term` link |
| 009 | `eng_certificate_download` | `event` |
| 010 | `cms_zone` | `term` |
| 010 | `cms_layout`, `cms_block`, `cms_block_slot`, `cms_block_variant` | Keep, composer |
| 010 | `cms_cta_style` | `term` |
| 012 | 8 `cms_archive_*` | Move to `legacy_archive` schema |
| 013 | 5 lookup lists | `term` |
| 013 | `ctx_visitors`, `ctx_visits` | Keep |
| 013 | `ctx_intent_state`, `ctx_intent_dimension`, `ctx_conversation_exchange`, `ctx_conversation_signal` | Keep |
| 013 | `usr_learner_profile`, `usr_profile_interest`, `usr_profile_journey` | Keep. Interests become `party_term` |
| 021 to 032 | Unmapped (section 4) | As section 4 |
| 031 | 10 `txn_discount_*` tables | `offer` and its five child tables |

Estimate: about 105 tables today, about 80 after the change, with the eight archive tables moved out. This is a count of the product schema only. It is not verified.

## 6. What the shape costs

- **Terms lose typed foreign keys.** A link to `term` cannot by itself say the term belongs to the right scheme. Mitigate with a check in the app, a trigger where MySQL allows it, and a nightly validator that reports wrong links.
- **`meta` is loosely typed.** The app validates each scheme's keys against a known list. Schemes that need strict types can keep a typed table.
- **Attachments and history are polymorphic.** An `owner_kind` plus an id cannot have a database foreign key. It is checked in the app and by the nightly validator.

These are the usual costs of an extensible model. The alternative is a new table for every new category.

## 7. Principles this shape follows

- **One shape for every link.** Item, party, offer and attachment relate to things the same way.
- **Facts are not edited.** Money, events and history are appended. A correction is a new row.
- **Derived values are not truth.** Counts, statistics and interest scores can be stored for speed but must be rebuildable from events.
- **The app user can only insert into `history` and money tables.** This follows from the append-only rule and is a grant change for `natya_app`.
- **Legacy trace lives in one table.**

## 8. Migration path

Dev holds data, and each applied migration is permanent. So the change is additive, and nothing is dropped until it is proven unused:

1. Add `term` and `term_scheme`, and copy each `dim_` table into them.
2. Point new code at `term`. Leave the old tables in place.
3. Repeat one domain at a time: offers, then money, then reviews, then the identity split (`party`, `login`, `contact_point`).
4. Drop an old table only after nothing reads it and a row count confirms the copy.
5. Move the archive tables to their own schema last, after the legacy load is finished.

Each step is a new migration file after `056`. None edits an applied file. A step that drops a table is allowed only in the file that drops it, and the test checks that the replacement exists first. The coupon tables were already removed in the baseline, so the discount replacement needs no drop migration.

## 9. Decisions needed

1. **Terms without typed keys.** Accept the trade-off in section 6 for all lists, or keep typed tables for the few with the most foreign keys (language and contributor role)?
2. **Archive timing.** Move the archive out of the product schema now, or after the legacy load is finished?
3. **History.** One generic `history` table for everything, or separate tables for orders, content and admin? One table is simpler to query. Separate tables are simpler to grant and to keep small.
4. **`cnt_site_page`.** Is this a content item, or its own `page` concept for SEO and routing? It is the one unmapped table with no clear home.
5. **`usr_contributor_area` guru level.** Is guru level a term, or a fixed enum? It is currently an enum.

## 10. Status and checks

- No files have been changed for this proposal.
- `studio/docs/schema-overview.md` was changed upstream after the first version of this proposal. Check its counts against the baseline before using them.
- The coupon removal planned as `032_drop_coupons.sql` was not committed. The baseline `000_06_shop.sql` already lacks the coupon tables, so that file would have failed on a database built from the baseline.
- The counts in section 5 come from reading the DDL. A live schema pull (`information_schema` plus a row count per table) is needed to confirm them and to find empty tables.
- Nothing here has been applied to MySQL. The first real check is the CI job `Admin on real MySQL 8.4` when the migrations are pushed.
