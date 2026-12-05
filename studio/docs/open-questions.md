# Open questions for the business

Collected while designing the remaining tables (phases 3 to 7). Nothing here blocks the schema. Each question
says what the schema does today, so the answer is a change to a default, not a restart. Answers can be
recorded in `adr-log.md` and the relevant model document.

How to read an entry: **Today** is what the DDL assumes. **Asking** is what we need to know. **Affects** is
the table or file that changes.

## Where the design may be wrong, and known gaps

Read this first. These are the places where a table may be built on a guess, or where something is missing.
The numbers point to the questions below that would settle each one.

**Not yet checked**
- **No MySQL run.** None of `004` to `014` has been applied to a MySQL server by this work. The tests check the
  files without a database (shape, keys, seed data, parsing as MySQL). The CI job on real MySQL 8.4 is the first
  real test, and a file that fails partway leaves partial tables behind, because MySQL does not roll back schema
  changes.
- **The legacy load covers what the dump holds.** `db/migrate_legacy.py` and `db/migrate_legacy_rest.py` load
  every table with data, except those linked to students or purchases that the dump doesn't have, and 20 failed
  password sign-ins (no matching outcome in the new sign-in log, and mostly IP addresses). The 3,984 image,
  photo and track files are referenced as `legacy/<area>/<file>` and still have to be copied from the old server. Old split
  settings that take 100% or more off the top (18 of them, "Marketing Expense" at 100%) load as they were and
  are listed in the report: did the old site apply off-the-top deductions one after another, or each from the
  full price? Coupons had no codes, so each got a `LEGACY<id>` code.
- **No real order history** (question 1). Orders, payments and revenue are designed from column layouts and can
  only be tested on generated rows.

**Built on a reading of the data that may be wrong**
- The revenue head codes `n`, `y` and `g` read as off the top, a share, and taken from a share (21).
- Coupon rules: the legacy coupon has about ten fields that `txn_coupon` does not carry. If any was in use, the
  new table loses a rule (12).
- Coupon discount types (1 percent, 2 fixed amount) come from you, but have not been checked against real coupons.
- The revenue entry is one per order line, calculated at payment. That timing is my assumption (22).
- Entitlements start at payment and end automatically. Early renewal and grace periods are not decided (13).
- Ratings have no one-per-person rule, because the legacy data repeats them (29).
- Phase 7 columns are read from the PDF's prose. The PDF names the tables but not their columns (42).

**Missing tables and fields**
- Refunds: the `refund.create` permission exists, and there is no refund table (15).
- Stock for physical products: the PDF lists it, and there is no table (17).
- A tax-rate table, if tax varies by item or country (10).
- Statements to contributors (28), and any currency conversion for dollar sales (16).
- `usr_tokens` for customer activation and password reset: left out because only admins sign in today. It is
  needed once customers can sign in.
- Discussions and evaluations: on hold (33).

**Found when checking the finished model against the plan and vision** (entries 49 to 55)
- Fields the PDF names for content that no table has: guru lineage and teaching style, article author and
  difficulty, and the learning-state fit that feeds the recommendation score (49 to 51).
- Not built, by decision or by omission: MFA and token tables, a consent history, a saved wishlist, and the
  PDF's other log tables (52 to 55).
- Also still open from the same check: discussions and evaluations (33), renewal reminders (14), refunds (15),
  stock (17) and the archive list (39).

**Differences from the architecture PDF**
- 99 tables here against the PDF's 113. The PDF's full list is in an addendum that is not in the repository (2).
- The archive has 8 tables, not 16 (39).
- Journey steps and the conversation agent's configuration are deliberately not tables, as the PDF says (47, 48).

## Across all phases

1. **Real order history.** The legacy dump has no rows in `tb_purchase_new`, `tb_purchase_items` or
   `tb_transaction_log`. *Today:* orders, payments and revenue tables are designed from the legacy columns and
   have only been tested on generated rows. *Asking:* when a production export of orders, payments and
   transactions is available, we will test the load against it. *Affects:* `007_commerce.sql`, `008_revenue.sql`.

   **What the dump does not have, table by table.** The dump holds 3 of the old site's students, so everything that
   belongs to the others can't be loaded either. Until a full export arrives, these admin screens stay empty or
   nearly empty: Orders, Access, Revenue per sale, Sales payouts, Carts, Shipments, Certificates, and most of
   Customers and Reviews.

   | Legacy table | Rows in the dump | Why it can't load | New table it would fill |
   |---|---|---|---|
   | `tb_purchase_new` | 0 | Empty | `txn_order`, `txn_payment` |
   | `tb_purchase_items` | 0 | Empty | `txn_order_item`, `txn_entitlement` |
   | `tb_transaction_log` | 0 | Empty | `txn_payment`, `log_order_status` |
   | `tb_revenue_generate`, `tb_revenue_generate_sub` | 0 | Empty | `rev_revenue_entry`, `rev_revenue_line` |
   | `tb_guru_bank` | 0 | Empty | `usr_bank_accounts` |
   | `tb_student` | 3 | Only 3 students; the other tables point at thousands more (ids up to 6,873) | `usr_accounts`, `usr_profiles` |
   | `tb_rating_review` | 169 | 163 are by students not in the dump (2 loaded, 4 test rows) | `eng_rating_review` |
   | `tb_certificate_download` | 20 | Students and purchases not in the dump | `eng_certificate_download` |
   | `tb_coupon_student_link` | 1,786 | Students not in the dump | `txn_coupon_account` |
   | `tb_music_list` (rows with a user) | 591 | Students not in the dump, so no playlists | `cnt_collection` (playlist) |
   | `tb_delivery_address` | 2 | Student not in the dump | `txn_delivery_address` |
   | `tb_delivery_details`, `tb_shipping_details`, `tb_product_delivery` | 2, 20, 40 | Linked to purchases | `txn_shipment` |
   | `tb_cart` | 20 | 2019 carts with no account | `txn_cart` |
   | `tb_student_login_log` | 0 | Empty | `log_login_attempts` |

   *Asking:* a full export of the old site's database, including all students and the purchase, transaction,
   revenue and bank tables. With it, the two load scripts can be extended to fill these screens.
2. **The domain model addendum.** The PDF says the full table list (113 tables) is in a separate addendum. It is
   not in the repository. *Today:* tables are designed from the legacy data and the PDF text, and
   `schema-overview.md` maps our names to the PDF's. *Asking:* if the addendum exists, please share it so we can
   compare.

## Phase 1: people and reference lists (`004_people.sql`)

3. **Gender, age and marital status codes.** *Today:* gender is stored as written in the legacy data.
   *Asking:* the meaning of the legacy codes (gender 1 and 2, marital status ids), so they can become lists.
4. **States have no country.** The legacy `tb_states` has no country column. *Today:* `dim_states.country_id` is
   empty. *Asking:* are all 37 states Indian states? *Affects:* `dim_states`.
5. **Bank details.** *Today:* the account number is stored encrypted, and only the last four digits show in
   lists. *Asking:* who holds the encryption key, and who may reveal a full number? *Affects:* `usr_bank_accounts`,
   the `bank_details.reveal` permission.
6. **Teacher contact details.** Legacy teacher records hold email, mobile and WhatsApp. *Today:* kept private to
   the teacher and to admins with permission. *Asking:* is any of it meant to be public?
7. **Student status codes.** Legacy student status values (0 and 2) are not confirmed. *Today:* migrated customers
   start as pending and must verify their email.

## Phase 2: access control (`005_access_control.sql`, `006_access_seed.sql`)

8. **Permissions and policies.** *Today:* a starter list of 18 permissions and six policies, from `auth-rbac.md`.
   *Asking:* please review the list, and say which admins should hold which policy.
9. **When do policies take over?** *Today:* the admin app still checks only the roles admin and superadmin.
   *Asking:* when should the screens switch to permissions? *Affects:* the admin app, not the tables.

## Phase 3: products, orders, payments, coupons (`007_commerce.sql`)

10. **Tax.** *Today:* tax is stored per order line (label, rate, amount) and summed on the order, and the order
    total is subtotal minus discount plus tax. *Asking:* are the prices on classes and products tax-inclusive, or
    is tax added at checkout? Is there one rate, or does it vary by item or by country? A varying rate needs a
    rate table.
11. **Payment gateway.** *Today:* `txn_payment.gateway` is free text. The legacy table has a Razorpay order id.
    *Asking:* which gateway or gateways will be used?
12. **Coupon rules we did not carry over.** The legacy coupon has fields for rules such as `valid_for`,
    `no_classes`, `from_range`, `to_range`, `class_count`, `video_track_type_id` and `subscription_validity`.
    *Today:* `txn_coupon` models a percent or fixed discount, a date range, an audience and use limits, and links
    coupons to items. *Asking:* were those other fields in use (for example "valid for N classes")? Four of the 12
    coupons set `validity_type`. *Affects:* `txn_coupon`.
13. **Entitlements.** *Today:* access starts when an order line is paid and ends at `access_end`, as decided in
    ADR-008. *Asking:* what happens if a customer renews before access ends: extend the end date, or start a new
    period after it? Is there a grace period after expiry?
14. **Renewal reminders.** The legacy purchase lines hold `renewal_reminder` and `renewed_status`. *Today:* not
    modelled. *Asking:* should reminders be tracked, and how many are sent?
15. **Refunds.** *Today:* the order holds a refunded amount, and the `refund.create` permission exists, but there
    is no refund table. *Asking:* are partial refunds and per-item refunds needed? That needs a refund table.
16. **Currency.** *Today:* orders carry rupee and dollar amounts. *Asking:* how is the currency chosen (by the
    customer's country, or by choice)? How are dollar sales paid out to contributors?
17. **Stock.** The PDF lists stock for physical products. *Today:* there is no stock or inventory table.
    *Asking:* are stock counts needed, or are the products always available?
18. **Carts.** All 20 legacy carts have status 2. *Asking:* what does status 2 mean for a cart, and should old
    carts be loaded at all?
19. **Order numbers.** *Today:* `txn_order.order_number` is unique text. *Asking:* is there a required format?
20. **Shipments.** *Today:* one shipment per parcel, with a delivery photo. *Asking:* can one order be sent in
    several parcels?

## Phase 4: revenue and payouts (`008_revenue.sql`)

21. **What the head codes mean.** The legacy `after_total_deduction` values are `n`, `y` and `g`. *Today:* read as
    off the top (`n`), a share of what is left (`y`), and taken from a share (`g`, which is TDS). *Asking:* is
    that right? *Affects:* `rev_deduction_head.stage`.
22. **When is the split calculated?** *Today:* one revenue entry per order line, calculated when the order is
    paid. *Asking:* is it calculated per sale or on a schedule? What is the rounding rule? What happens to the
    split when an order is refunded?
23. **The admin's share.** In the legacy split, the admin line has no payee (guru id 0). *Today:* no contributor.
    *Asking:* where does the admin share go, and is it ever paid out?
24. **Several gurus on one class.** Ten legacy rules have two guru lines. *Asking:* how is the guru share divided
    between co-teachers, and must the lines add up to the guru percentage?
25. **TDS rates.** The legacy TDS rate varies (10, 7.5 or 0). *Today:* the rate is on each rule line. *Asking:* is
    it set per guru, or per class?
26. **Project payments.** The eight legacy artist payments have `paid_to_id` and `artiste_id` fields whose meaning
    depends on `paid_artist_type` (`g` or `a`). *Asking:* do `a` payments go to a music artist or to an "other
    artist"? This sets the contributor each payout links to.
27. **Payout approval.** *Today:* the database refuses a payout approved by its requester. *Asking:* who approves,
    and is there an amount above which a second approval is needed?
28. **Statements.** *Today:* no table for periodic statements to contributors. *Asking:* are they needed?

## Phase 5: engagement (`009_engagement.sql`)

29. **Rating more than once.** In the legacy data, a person rated the same class up to five times. *Today:* no
    unique key. *Asking:* should a newer rating replace an older one?
30. **Feedback form codes.** Age, gender and user type are codes (for example age 2 and 3). *Today:* kept as the
    legacy codes. *Asking:* what do they mean?
31. **Certificates.** The legacy table only logs downloads. *Today:* the same. *Asking:* is a record of each
    certificate issued needed, with a number?
32. **Event volume.** *Today:* `eng_events` is one table. *Asking:* how long are events kept? A long retention
    would need the table split by month.
33. **On hold.** Discussions and evaluations are not designed.

## Phase 6: page composer and archive (`010` to `012`)

34. **Zones for each block.** *Today:* blocks are placed in zones from the PDF's tables. The video feature block is
    not placed anywhere, so it is inactive. *Asking:* which zone does it belong in?
35. **Slots.** The PDF names slots for 7 of the 12 blocks. *Today:* only those, plus the conversation prompt, are
    seeded. *Asking:* the design team's slots for the dance form explorer, recommendation, student story and
    event feature blocks.
36. **Numbers for the PDF's words.** *Today:* conversion weights are Low 0.2 to High 0.9, and the call-to-action
    confidence ranges are placed against the PDF's bands. *Asking:* the real numbers.
37. **Layouts.** Only the card grid has a grid and responsive spec in the PDF. *Asking:* the specs and spacing
    tokens for the other seven.
38. **Learning states and confidence per block.** The PDF says blocks carry them but gives no values.
39. **Which tables are archived.** The PDF says 16. *Today:* eight, because the list of 16 is in the missing
    addendum: the old admin, menu, banner, what's-new list, settings, FAQ, editor images and the early payment
    log. *Asking:* is that right?
40. **What the archive keeps.** *Today:* passwords and raw IP addresses are not kept. Names and emails of staff
    are. *Asking:* may the archive keep staff names and emails? When may it be dropped?
41. **Character set.** The legacy dump is Latin-1. *Today:* the archive is utf8mb4. *Asking:* if names with
    accents or other scripts look wrong after loading, we will need to check how they were stored.

## Phase 7: visitors, intent and profile (`013`, `014`)

42. **Provisional columns.** The PDF names these tables but not their columns. *Today:* columns are read from its
    text. *Asking:* the intelligence team's list of columns and any extra fields.
43. **Consent and retention.** *Today:* a consent status per visitor, and a proposed retention of 12 months.
    *Asking:* what is recorded without consent, and for how long?
44. **Merging profiles.** *Today:* a visitor profile gains an account id when the person registers. *Asking:* what if
    the account already has a profile?
45. **Learning state rules.** *Asking:* what moves a person from one learning state to the next?
46. **Referral sources.** *Today:* the five examples from the PDF. *Asking:* the real list of sources.
47. **Journey steps.** *Today:* defined in code, as the PDF says. *Asking:* when do they become a table that
    the business can edit?
48. **The conversation agent.** Its configuration table is deferred in the PDF, and is not created.

## Gaps found against the plan and vision

Found by checking the finished 99-table model against the architecture PDF and the auth design. Entries 33, 14,
15, 17 and 39 above cover the other gaps from the same check.

49. **Guru lineage, specialisations and teaching style.** The PDF's content model lists them for a guru, and its
    guru block shows "biography, lineage, teaching philosophy". *Today:* `usr_contributor_profiles` has a short
    biography, longer text is in `usr_contributor_descriptions`, and the dance forms taught are in
    `usr_contributor_categories`. Lineage and teaching style have no field. *Asking:* do they need their own fields,
    for example to search or filter on, or are they sections of the biography? *Affects:*
    `usr_contributor_profiles`.
50. **Article author and difficulty.** The PDF's article lists both. *Today:* `cnt_article` has neither. The
    contributor roles have no `author` role, and only classes carry a level. *Asking:* is the author a
    contributor from our list, or free text? Does an article's difficulty use the same levels as classes?
    *Affects:* `cnt_article`, `dim_contributor_role`.
51. **Learning-state fit for content.** The recommendation score gives `learning_state_fit` 25% of its weight, and
    the PDF lists it, with `beginner_friendly`, as metadata for content. It marks both as deferred for programmes
    and videos until the content strategy is decided. *Today:* neither is modelled. Popularity comes from
    `cnt_item_stats`. *Asking:* once the content strategy is decided, should the fit be a link between an item and
    the learning states it suits, or an attribute? *Affects:* `cnt_attribute`, `dim_attribute_key`, or a new link table.
52. **MFA and tokens.** The auth design had `usr_mfa_factors`, `usr_mfa_recovery_codes` and `usr_tokens`, with
    two-factor sign-in required for admins and contributors. *Today:* none exists. You decided the emailed PIN is
    enough for admins. *Asking:* is it also enough for contributors when they start signing in? Customer sign-up,
    activation and password reset will need `usr_tokens` when the customer site is built.
53. **Consent history.** The auth design asks for a consent record and a retention rule. *Today:* a status and a
    timestamp on each visitor, and a proposed 12 months. *Asking:* do we need a history of consent changes (what
    was agreed, when, and under which version of the policy)? *Affects:* `ctx_visitors`.
54. **Saved wishlist.** The PDF records wishlist adds and removals as signals. *Today:* they would be events in
    `eng_events`, and no table holds a saved wishlist. *Asking:* does a wishlist need to persist and show on the
    site? If so it needs a table.
55. **Other log tables.** The PDF's audit logs total six, and it names login history, activity and order status
    history. *Today:* four, `log_login_attempts`, `log_admin_actions`, `log_content_changes` and
    `log_order_status`, with customer activity in `eng_events`. *Asking:* what are the other logs the PDF counts?
    The addendum that lists them is missing (2).
