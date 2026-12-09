# Product discounts

Status: **built and run on MySQL 8.4 (a fresh load and a copy of a database loaded before 031).** The tables are in `src/db/ddl/031_discounts.sql`. `032_drop_coupons.sql`
copies any coupon still in the old tables (with its code, items, customers and the orders that used it) into the
discount tables, then removes the coupon tables from `007_commerce.sql`. The admin app's coupon pages now manage
discounts. The sales loader records an old order's coupon as an order discount, and a paid order as a use of it.

## What a discount is

One discount is one offer. It has an effect (what it takes off), a validity period, constraints (when it may
apply), filters (to whom and when), and the items it covers. It is either:

- **automatic:** every eligible cart gets it without a code, or
- **coupon:** the customer types one of its codes. One offer can have many codes, for example a batch of
  single-use codes for a partner, each with its own usage limit.

Courses, albums, products and other cart items are all `cnt_item`, so one link table covers all of them.

## The tables

| Table | Holds | Why it is a separate table |
|---|---|---|
| `txn_discount` | The offer: name, kind, status, effect, validity, constraints, stacking, priority, item scope | The one row every other table points at |
| `txn_discount_item` | Many-to-many with items: one discount covers many courses, albums, products or collections, and one item is in many discounts. An exclusion is a row with `mode = 'exclude'` |
| `txn_discount_category` | Many-to-many with dance forms and other categories, for example "every Kathak class". Same include and exclude rules as items |
| `txn_discount_code` | Codes, each with its own limit and count | Codes are many per offer, and each needs a unique key to be found by typing |
| `txn_discount_audience` | Rules about the customer: new or returning, has bought item X, interest, learning state, country | Rules are a list, and several combine with AND |
| `txn_discount_account` | A named list of customers | For hand-picked audiences, such as a batch of invited students |
| `txn_discount_window` | Time windows: weekdays and hours in the store's time zone | An offer can run on weekday evenings only, and a window is a row |
| `txn_discount_redemption` | One row each time an offer is used on a paid order | This is what enforces usage limits, and it is written only when the order is paid |
| `txn_order_discount` | Which offers an order used, and what they took off | One order can use several offers |
| `txn_order_item_discount` | The discount on each order line | Refunds and the revenue split need the line-level amount, not the order total |

## Constraints, and why each exists

| Column | Why |
|---|---|
| `min_order_inr` / `min_order_usd` | "Spend 5,000 and get 10 percent off" |
| `min_quantity`, `min_distinct_items` | Bundles: "buy any three classes" |
| `max_discount_inr` / `max_discount_usd` | A cap on a percentage offer, so 30 percent off a 50,000 course cannot exceed the cap |
| `max_uses_total` | Offer-wide budget |
| `max_uses_per_account` | Stops one customer using a code many times |
| `max_per_order` | "Once per order" by default. Without it, a discount could apply to every line of a large cart |
| `stacking`, `priority` | Decides what happens when two offers qualify. See below |
| `applies_to_price_kind` | Whether the offer touches renewal prices. A renewal discount is a separate decision (see open questions) |

Limits on codes live on `txn_discount_code`, so a batch can have one total and each code can have its own count.

## How an offer is applied

1. **Find candidates.** Offers that are active, inside their validity window and inside a time window, and whose
   audience rules match the customer. Coupons are candidates only if their code was typed.
2. **Filter by cart.** Keep only offers whose minimum order, minimum quantity and item scope the cart meets.
3. **Order.** Sort by `priority`. Offers with `stacking = 'alone'` cannot combine with anything else.
4. **Apply and cap.** Work out each offer's amount on the eligible lines, then apply `max_discount_*`.
5. **Allocate to lines.** Split each offer's amount across the order lines, and write `txn_order_item_discount`.
   The rounding rule decides which line takes the paisa left over. This must be fixed before launch.
6. **Record on payment, not on display.** A redemption row and the usage counts are written only when the order is
   paid. Carts that are abandoned do not use up a limit.

Steps 1 to 5 are shown to the customer as a price. Step 6 is the only place usage is counted.

## Concurrency

Usage limits are checked and counted in the same transaction as the payment. Each code row is locked with
`SELECT ... FOR UPDATE` while its `times_used` is read and incremented. Without this, two customers paying at the
same moment can both take the last use of a code. The check constraints `times_used <= max_uses` are a backstop, not the
main protection, because a violation would fail the payment.

## Refunds and reversal

A refund returns the discount share on each line (`txn_order_item_discount`), not the discount on the whole order. A
cancelled or fully refunded order marks its redemptions `reversed`, which gives the usage back to the limits. A partial
refund does not reverse the redemption.

## Revenue

The revenue split (`008_revenue.sql`) must be calculated on the amount after discount, from
`txn_order_item_discount`. Calculating it on the list price would pay contributors on money the store never received.
`rev_revenue_entry.gross_amount` is therefore the net amount. This needs a change in the revenue design, noted below.

## Migrating the old coupons

| Legacy | New |
|---|---|
| `tb_coupon` (12 rows) | `txn_discount`, with `legacy_coupon_id`. Coupons with a code also get a `txn_discount_code` row |
| `tb_coupon.discount_type` 1 (percent) and 2 (amount) | `effect_type` `percent_off` and `amount_off` |
| `tb_coupon.coupon_for` 0 (everyone) and 1 (assigned) | No audience rule, or `txn_discount_account` rows |
| `tb_coupon_link` (6 rows) | `txn_discount_item` |
| `tb_coupon_student_link` (1,786 rows; 575 given, 1,211 used) | `txn_discount_account` for the given ones. The used ones become `txn_discount_redemption` rows once their orders exist, which the dump does not have |
| `tb_coupon.status` 0, 1, 2 | `paused`, `active` and `archived` (0 is private, so it is kept but not offered) |

Legacy `validity_type` (four coupons set it to 3) and the other unused fields are not carried over until someone confirms
what they meant. They are listed in `open-questions.md`.

## What is still missing, and what the analyst would ask next

- **Buy-X-get-Y** and tiered offers ("the second course is half price"). The effect table has one effect per offer, so these
  need an effect-tier table. Not built, because nothing in the plan asks for it yet.
- **Bundles** ("these three programmes together"). The minimum-quantity and distinct-item rules cover "any three". A fixed bundle
  would need its own table.
- **Renewal discounts.** `applies_to_price_kind` is in place, but the rule for a renewal discount is undecided.
- **`txn_order.coupon_id`** is removed by `019`. An order's discounts are in `txn_order_discount` instead.
- **Stock and free-item rules** are not modelled.
- **Per-item caps on the usage of a discount** (for example "first 50 buyers of this course") are only possible as a
  `max_uses_total` on a single-item offer. Good enough for now.

## Decisions to confirm with the business

1. Does a discount apply before or after tax? (Tax is per line in `007`, so this changes the order of steps 4 and 5.)
2. Are stacking offers allowed at all, and if so, what is the default?
3. Rounding: which line takes the leftover paisa?
4. Are renewal prices discounted?
5. Are time windows in India time, or in the customer's time zone?
