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
- **The legacy load covers what the export holds.** Since 8 December 2026 dev is rebuilt from the old site's full
  export: three loads, every row loaded or listed with its reason. What is still missing (media files, the 2024
  and 2025 payments to gurus) and every row set aside are in "Legacy data: action items" below.

**Checked against real data (2026-12-08)**
- Real order history: 8,006 orders, payments, access and 3,865 sale splits from the full export now load (1).
- The revenue head codes: off the top, a share, and taken from a share (TDS) are right. Off-the-top heads come off
  one after another; this reproduces 3,834 of the old site's 3,880 splits exactly (21).

**Built on a reading of the data that may be wrong**
- Coupon rules: the legacy coupon has about ten fields that `txn_coupon` does not carry. If any was in use, the
  new table loses a rule (12).
- Coupon discount types (1 percent, 2 fixed amount) come from you, but have not been checked against real coupons.
- The revenue entry is one per order line, calculated at payment. The old site split sales in batches instead
  (its last run was 24 October 2026). Calculating at payment is my assumption (22).
- New dollar sales are split in dollars, while the old site split them in rupees on the rupee price (56).
- Entitlements start at payment and end automatically. Early renewal and grace periods are not decided (13).
- Ratings have no one-per-person rule, because the legacy data repeats them (29).
- Phase 7 columns are read from the PDF's prose. The PDF names the tables but not their columns (42).

**Missing tables and fields**
- Refunds: the `refund.create` permission exists, and there is no refund table (15).
- Stock for physical products: the PDF lists it, and there is no table (17).
- A tax-rate table, if tax varies by item or country (10).
- Statements to contributors (28).
- `usr_tokens`: left out. Everyone signs in with a code sent to their email (customers too, decided
  2026-12-10), so there are no passwords to reset.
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

## Legacy data: action items

Where the move from the old database stands, and what is needed to finish it. On 8 December 2026 dev was rebuilt
from scratch from the old site's full export of that day, in four steps:

| Step | Loaded | Excluded | Held | To review |
|---|---|---|---|---|
| `db/legacy_restore_sold.py`: brings back, from the first export, the 64 classes and 1 album the old site's cleanup deleted after customers bought them | 65 items with their parts | | | |
| `db/migrate_legacy.py`: catalogue, people, customers, staff | 15,976 rows | 283 | 78 | 359 |
| `db/migrate_legacy_rest.py`: music, galleries, reviews, coupons, split settings | 34,656 rows | 342 | 7 | 66 |
| `db/migrate_legacy_sales.py`: orders, payments, access, splits, payouts, bank details, shipments, certificates | 71,486 rows | 1,035 | 0 | 14 |

Every row was either loaded or listed in a report with its reason. The reports are on the instance:
`/home/natya/migration-report.json`, `migration-report-rest.json` and `migration-report-sales.json`. What remains:
the media files (B), decisions on rows set aside (C), and the checks in part F.

### A. The business data: received and loaded (2026-12-08)

The full export had what the first dump lacked. How it was loaded, as the business decided on 8 December 2026:

| What | Loaded as | Business answer |
|---|---|---|
| Customers (`tb_student`) | 6,820 accounts | The 42 staff test accounts (`@invis.in`, `@invis1.in`, `@invis.innn`) are left out with everything they did. One email registered twice is one account, the newest record kept |
| Staff | anitha (superadmin), sudheesh and saju (admin) sign in. The 6 old `tb_admin` logins are kept as records that can't sign in | Only today's three staff |
| Orders (`tb_purchase_new`, `tb_purchase_items`) | 8,006 orders, 8,565 lines: 4,665 paid (879 of them free), 9 refunded, 297 failed, 3,035 abandoned | A checkout never paid is abandoned: kept, closed, off the main Orders list. New unpaid checkouts close after a time limit set in Settings (24 hours) |
| Currency | Orders paid through "pp" are in dollars (PayPal or Razorpay) | Confirmed |
| Dance As An Education | A free workshop; its sign-ups are free orders | Confirmed |
| Payments | 4,092, with PayPal's reference where it had one | |
| Access | 1,515 active, 3,371 expired, 31 taken back (refunds) | From the old site's dates |
| Revenue | 3,865 sale splits from the old site, plus the 66 sales after its last split run (24 Oct 2026), split in the load with its own settings, in rupees as it did | The 72 older sales it never split stay unsplit, as history |
| Payouts | 45 payments of share of sales and 6 workshop fees (2020 to 2023) | Gurus are paid yearly, per financial year (April to March). What is owed is a running balance: earned less paid. Workshop payments are fees, apart from sales |
| Pali Chandra | Her shares count from 1 April 2022 (the old site's `revenue_from`) | Confirmed |
| Bank details | 11 accounts, encrypted, marked not checked | |
| Carts | Not loaded | Left out |
| Sold classes the cleanup deleted | 64 classes and 1 album, kept hidden as Removed | Bring back as removed |
| "Invis" | The platform's own production credit: kept on its 25 items and 10 albums, never owed, no page on the site (`is_in_house`, DDL 027) | In-house producer |

Still to come from you: the payments made to gurus in 2024 and 2025, to enter as payouts.

### B. Media files: why none have been copied yet

The new database knows every file, but the files themselves have not moved. There are three reasons:

1. **The dump is the database only.** It holds each file's name, such as `Sivoham.mp3`, not the file. The files
   are in the old web server's upload folders, and we have no access to that server.
2. **Their new home isn't set up.** The plan (engineering synopsis, "Relational and object storage") puts files
   in S3, with an inventory recording each file's legacy location and new key. No bucket exists yet. Creating one
   per environment, deciding who can read it, and serving it through Cloudflare are a setup task of their own.
3. **The database is ready for them.** Every file is recorded with the key `legacy/<area>/<file name>`. If the
   files are copied into the bucket under the same keys, nothing in the database has to change.

Videos are not part of this. The 4,629 class and gallery videos are links to YouTube, Vimeo or a player, and
stay where they are.

| Files | How many | Key | Shown on |
|---|---|---|---|
| Video thumbnails and images | 3,493 | `legacy/video/...` | videos |
| Class images | 349 | `legacy/programme/...` | classes |
| Gallery photos and covers | 107 | `legacy/gallery/...` | photo galleries |
| Article images | 49 | `legacy/article/...` | articles |
| Album covers | 49 | `legacy/music/...` | albums |
| Dance-form page images | 27 | `legacy/category/...` | dance-form pages |
| Product images | 5 | `legacy/product/...` | products |
| Page images | 3 | `legacy/page/...` | pages |
| Music tracks | 568 (used by 8,988 tracks) | `legacy/music/...` | albums |
| Audio on videos | about 420 (used by 10,311 audio rows) | `legacy/audio/...` | videos |

About 5,070 files in all. The size is unknown until we see the folders.

**A gap found while writing this, now fixed.** The first version of the second load dropped the file names of
the audio on videos (`tb_music.url` holds a bare file name, and the load kept only web links). So on dev, about
10,300 audio rows have no file. The load is fixed, and `db/repair_video_audio.py` fills in the missing names on
dev without reloading.

Rows that have no usable file or link, for someone to check against the old site:
- 53 audio rows on videos with no file name, and 9 whose name has no extension (such as `sundara-syama`).
- 350 videos whose embed code has no player link.
- 8 gallery videos with no link.

*Asking:* (a) access to the old server's upload folders, or an archive of them; (b) which folder holds each
kind of file, especially the audio on videos; (c) agreement to create the S3 bucket for dev now and production
later. With those, a copy script can check every key against the files and report the missing ones before
anything goes live.

### C. Rows set aside on purpose, and why

The tables below are from the first loads (5 December, from the first dump); the counts against the full
export are in the table at the top of this section. The loads sort the rows they don't take as-is into three lists. **Excluded:** not loaded, and not meant to be.
**Held:** not loaded until someone decides. **To review:** loaded, but someone should look. The full lists, with
each row's legacy id, are in the two reports on the instance (`/home/natya/migration-report.json` and
`/home/natya/migration-report-rest.json`). Decision numbers point to `content-model.md`, section 12.

**Excluded: 1,454 report entries.** The rows tied to students or purchases missing from the dump count as one entry
per table, so they are listed separately at the end.

| Rows | What | Why |
|---|---|---|
| 1,296 | Audio rows on video 3 (`tb_music`) | Video 3 is a test video (your answer), so its audio goes with it. *Check:* that many audio rows on one test video is unusual. Please confirm video 3 is a test |
| 36 | Class packages on test items (`tb_cost_package`) | They price test videos or a test class (items 1, 2 and 96) |
| 7, 4, 3 | Test classes, test videos, and the class-video links to them | Your answer: test data |
| 7, 7 | Class descriptions and class gurus of those test classes | Their class was not loaded |
| 43 | Inactive dance-form cover images | Decision 16: only the 9 active ones load |
| 3 + 12 | Test products ("test", "testing", "test31") with their images, videos, descriptions and price | Decision 7 |
| 1 + 2 | Test project, and its 2 payments | Decision 4 |
| 1 + 1 | Test free class ("test title") and its video | Decision 19 |
| 1 | Test coupon | Test data |
| 2 | Profiles of two test gurus | Test data. The gurus load, so existing links still work, but they get no public profile |
| 4 | Reviews with no item type | Test rows |
| 2, 2 | Album-artist links and split settings whose album, artist or class was not loaded | Nothing to link to |
| 6 | Deleted album packages | Deleted on the old site |
| 3 | Album packages with no album | Nothing to price |
| 1 | A deleted class package | Deleted on the old site |
| 20 | Failed password sign-ins | The new sign-in log has no outcome for a wrong password, and the rows are mostly IP addresses, which the privacy rule doesn't keep |
| 20 | Carts | Abandoned in 2019, with no account |
| 2,624 rows | Playlists, coupon assignments, reviews, certificates and deliveries of students or purchases not in the dump (part A) | Loaded from the full export on 8 December 2026 |

**Held: 87 rows.**

| Rows | What | Why | Decision needed |
|---|---|---|---|
| 71 | Class packages with no rupee price | Every price needs a rupee amount; a zero would make the class free | Give them a price, or confirm they are retired |
| 9 | Class packages with no validity, or zero | Without one, access would never end, or end at once | The validity for each |
| 7 | Revenue split settings that end the day before they start | They never applied on the old site, and the new database rejects them | Confirm they can be dropped |

**To review: 443 entries, all loaded.**

| Rows | What | What to do |
|---|---|---|
| 350 | Videos whose embed code has no player link | Find the link on the old site, or retire the video |
| 18 | Revenue split settings whose off-the-top heads add up to 100% or more (for example 122%) | Answered by the full export: the heads come off one after another, so something is always left to share (21). Nothing to do |
| 13 | Album packages with no rupee price | Loaded as inactive. Price them, or leave them off |
| 15 | Coupons: none had a code on the old site, so each got `LEGACY<id>`; 4 were given to chosen students who aren't in the dump | Set real codes before use; assign the 4 again |
| 2 | Classes with several teachers linked and none named as main (legacy 42 with 6, legacy 58 with 2) | The first linked was made the main teacher. Check it is the right one |
| 13 | Free classes whose typed dance form matches no dance form | Set the dance form on each class |
| 12 | Teachers typed on 10 free classes who were never gurus or artists on the old site: Anita Ratnam, Manju Barggavee, Bimbavati Devi, Anita Sharma, Kalamandalam Geethanandan, Kalamandalam Sivan Namboodiri (2 classes), Margi Sathi, MSDY Kala Mandali, Inchakkadu Ramachandran Pillai, Kalamandalam Ratheesan, Margi Ramanunni | Add each person under Gurus and artists, then set them on the class. Should they be gurus or artists? |
| 1 | A free-class teacher matched by a near spelling ("Deepti Omcherry Bhalla" to Dr Deepti Omchery Bhalla) | Check it is the same person |
| 8 | Gallery videos with no link | Find the link, or remove them |
| 3 | Pages with a YouTube link in their text | Add the video as media on the page |
| 6,820 | The customers | Their old passwords are not carried over and none are needed: they will sign in with a code sent to their email |
| 1 | A music category code used twice | Renamed with a number; rename it if it matters |
| 4 | Files still on the old server: images, photos, tracks, and audio on videos | Part B |

**Classes that still show "needs attention".** The first loads left most classes with no main teacher,
because the old site kept the teacher in `tb_programme_artist`, not on the class. That is fixed (175 of 177
classes now have one). Free classes had only a typed teacher name; lists of names and near spellings now
match too. What remains reflects the old site's content, not the migration: 55 draft classes with no live
video, 10 published classes whose packages have no rupee price (the Held table), 9 free classes whose
teachers were never gurus or artists on the old site (the To review table), and "Webinar", a draft with no
teacher at all.

*Asking:* the decisions in the Held table, and confirming video 3 as test data. The rest are content tasks for
the team, done in the admin. *Affects:* the two load scripts and their reports.

### D. A loader bug, not fixed yet (found 2026-12-07)

`typed_names` in `db/legacy_rules.py` splits a typed teacher field ("A, B and C") into names. Its pattern was
meant to split on the word "and" (a word boundary, backslash b, on each side), but the file holds backspace
characters instead of the word boundaries, so it
never splits on "and": "Guru A and Guru B" stays one name, and that free class's teachers may not be matched to
gurus or artists. It splits on commas, `&`, `/` and `;` as it should. It is used by the second load
(`migrate_legacy_rest.py`, free classes' teachers).

Not fixed on purpose: fixing it changes which names a load matches, so it should be decided and tested before
the production load. *Asking:* fix it (and re-run the class-teachers repair on dev to see the difference)?
*Affects:* `db/legacy_rules.py`, `db/migrate_legacy_rest.py`, `db/repair_class_teachers.py`.

### E. Artists to check after the fifth review (2026-12-08)

The repair (`db/catalogue_review.py`, step 13) sorted everyone into kinds of artist and merged the two people the
old site kept twice. What it left for the team, in the admin under People > Artists:

| What | Who | What to do |
|---|---|---|
| No main art form chosen: the old site listed more than one | A. Jayadevan (Flute Recital, Violin Recital); Dr Deepti Omchery Bhalla, music (Classical: Vocal, Composer); Dr Rajashree Warrier, music (Classical: Vocal, Language: Vocal); Invis, music (Instrumental, Folk); Invis, Beyond Dance (Ayurveda, Heritage, Music Video) | Open each and choose the main one. The old list shows as a hint under the box. |
| No main art form: none on the old site | Margi Damu (music); the test records "test guru 28-12-2022", "tes test", "Loop test 10" (dance) | Choose one, or untick "Can be chosen" for the test records. |
| No kind yet: the old site's "other artists" (`tb_other_artist`, people paid for class music, all drafts, no credits) | Ajithkumar, Neena, Mayavarma.A.A, Kannan K P, Kottakkal Madhu, Sivaprasad Nandakumar | Tick their kind. Mayavarma.A.A looks like Maya Varma and Kottakkal Madhu like the music artist of the same name: say if they should be merged (not done: not approved). |
| Records named "Invis" | Invis | Answered (2026-12-08): the platform's own production credit. Marked in-house: credited, never owed, no page on the site. Rename it if it should show as the company's name. |
| Merged records' own "About" text | Dr Deepti Omchery Bhalla, Dr Rajashree Warrier | Moved to the kept record's Biography tab, switched off. Show it or leave it. |
| Levels | Every dance artist: Kalamandalam Gopi, Madhavi Mudgal and Bragha Bessell are Veteran Gurus (the old site's senior artists); everyone else is a Contemporary Guru | Change any who are Art Practitioners, or Veteran Gurus the old site didn't mark. |

*Affects:* artists' pages and the teacher lists of classes (a class's teacher is an artist of its section's kind
who can be chosen).

### F. To check after the full export (2026-12-08)

Loaded, and listed in `migration-report-sales.json` under "To review", or found while checking the numbers:

| What | Detail | What to do |
|---|---|---|
| Gita Govinda pre-publication | 51 of the 64 restored classes are Gita Govinda ashtapadi parts with no videos. 3 customers bought 49 of them; two bought the full 24-part set with the "Pre publication IV" coupon for Rs 28,800 each, with access until September 2028 | Will the parts be published? They are Removed now: their buyers keep access, but there is nothing to watch |
| Status 5 | 799 orders had the old status 5, which the old site doesn't explain. Loaded as abandoned, the code kept | You are checking what it meant (question 59) |
| Paid on PayPal, not on the old site | 4 abandoned orders where PayPal recorded a completed payment: old orders 4914 ($8), 5213 ($50), 6601 ($150), 7885 ($150). Order 7885 also has a sale split | Check each with PayPal. If the customer paid, mark the order paid in the admin and give access |
| Failed, with access | Old order line 258: the order failed, but the old site had access switched on. No access was given | Check whether the customer paid |
| Gurus paid ahead of their sales | Old payments to 6 gurus came to more than the sales before each payment, by Rs 220 to Rs 7,047 (who and how much: the sales report on the instance) | Nothing is lost: the balance counts every payment. The payout form shows the difference when paying |
| Bank details | 11 accounts loaded, all marked not checked | Check each with the guru, then mark it checked on their Bank tab |
| Certificates | 588 loaded without their order: the old site's purchase id on a certificate matches none of the student's orders | Nothing to do, unless certificates must point at an order |
| Orders of customers not in the export | 12 orders (and 21 lines) whose student is missing; 8 lines of an order that is missing | Not loaded. Say if any matter |
| Repeat PayPal notices | 231 PayPal rows repeat a payment already recorded (PayPal resent its notice for days in late 2020). 8 PayPal rows match no order: 5 "Camera" and 1 "Invisstock" test payments, and 2 orders not in the export | Nothing to do |
| Old splits that differ | 46 of the old site's 3,880 splits don't match their settings: the settings were changed after the sale | Kept as the old site recorded them |
| Media of deleted classes | Videos and audio of classes 44 and 45, deleted and never sold, are still in the export | Not loaded |

## Across all phases

1. **Real order history.** *Answered (2026-12-08):* the full export's orders, payments, access, splits and
   payouts load (`db/migrate_legacy_sales.py`, "Legacy data: action items", part A).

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
16. **Currency.** *Today:* orders carry rupee and dollar amounts. On the old site a foreign customer ("pp") paid
    in dollars (confirmed 2026-12-08). *Asking:* how is the currency chosen (by the customer's country, or by
    choice)? How dollar sales are split is question 56.
17. **Stock.** The PDF lists stock for physical products. *Today:* there is no stock or inventory table.
    *Asking:* are stock counts needed, or are the products always available?
18. **Carts.** *Answered (2026-12-08):* old carts are not loaded; what was bought is in the orders.
19. **Order numbers.** *Today:* `txn_order.order_number` is unique text; old orders keep the old site's
    transaction number. *Asking:* is there a required format for new ones?
20. **Shipments.** *Today:* one shipment per parcel, with a delivery photo. *Asking:* can one order be sent in
    several parcels?

## Phase 4: revenue and payouts (`008_revenue.sql`)

21. **What the head codes mean.** *Answered by the full export (2026-12-08):* `n` is off the top, `y` a share of
    what is left, `g` taken from a share (TDS). Off-the-top heads come off one after another, in the heads' order
    (gateway charge, then GST, then marketing): each is a percentage of what the ones before left. This matches
    3,834 of the old site's 3,880 splits exactly; the admin now splits the same way. The old site wrote a guru's
    line after TDS; the load puts TDS back on the share, as the admin keeps it.
22. **When is the split calculated?** *Today:* one revenue entry per order line, calculated when the order is
    paid. The old site split sales in batches (its last run was 24 October 2026). *Asking:* is calculating at
    payment right? What happens to the split when an order is refunded? Rounding is question 57.
23. **The admin's share.** In the legacy split, the admin line has no payee (guru id 0). *Today:* no contributor.
    *Asking:* where does the admin share go, and is it ever paid out?
24. **Several gurus on one class.** Ten legacy rules have two guru lines. *Asking:* how is the guru share divided
    between co-teachers, and must the lines add up to the guru percentage?
25. **TDS rates.** The legacy TDS rate varies (10, 7.5 or 0). *Today:* the rate is on each rule line. *Asking:* is
    it set per guru, or per class?
26. **Project payments.** The eight legacy artist payments have `paid_to_id` and `artiste_id` fields whose meaning
    depends on `paid_artist_type` (`g` or `a`). *Asking:* do `a` payments go to a music artist or to an "other
    artist"? This sets the contributor each payout links to.
27. **Payout approval.** *Today:* the database refuses a payout approved by its requester. The old site's payments
    had no approval step; they are loaded as approved by "the old site". *Asking:* who approves, and is there an
    amount above which a second approval is needed?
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
    *Proposed in `058` (2026-12-17), please confirm:* the video feature suits Exploration and Continuation, as in the
    PDF's guru and class pages. The guru profile also suits Context (it opens a guru's page). The class grid and
    dance form explorer also suit Continuation (related content). The new slots are: dance form explorer (title,
    items), recommendation (title, items), student story (title, one review as the story) and event feature
    (eyebrow, headline, subheadline, picture, button, the workshop). Student stories and testimonials come from
    reviews (`eng_rating_review`); no new table.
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
    enough for admins. *Asking:* is it also enough for contributors when they start signing in? Customers will sign
    in the same way, by emailed code, with no passwords (decided 2026-12-10).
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

## Raised by the full export (2026-12-08)

56. **Dollar sales: split in dollars or rupees?** The old site split every dollar sale in rupees, on the item's
    rupee price (all 255 dollar sales in 2026). The 66 sales split in the load follow it. *Today:* the admin
    splits a new dollar sale in dollars, so gurus would get a dollar balance beside their rupee one. *Asking:*
    keep the old way (rupees, on the rupee price), split in dollars, or convert the dollar amount at a rate?
    *Affects:* `revenue.gross_for` in the admin.
57. **Rounding.** The old site rounded each line of a split to whole rupees. *Today:* the admin rounds to the paisa
    (the 66 sales split in the load differ from the old way by under a rupee a line). *Asking:* paisa or whole
    rupees?
58. **Payments to gurus in 2024 and 2025.** The export's payouts stop in 2023. *Asking:* the payments made since
    (guru, amount, date, bank reference, financial year), to enter as payouts, so balances are right.
59. **Old order status 5.** 799 orders. *Today:* loaded as abandoned, the code kept on each order. *Asking:* what
    status 5 meant on the old site (you are checking).
60. **Gita Govinda pre-publication sets.** See part F. *Asking:* will the parts be published, and should their
    buyers be told?

## Product discounts (`031_discounts.sql`, `discounts.md`)

61. **Before or after tax.** A discount can come off the price before tax, or the tax is worked out on the discounted
    price. *Today:* tax is per line (007) and discounts are allocated per line (018); the order of the two steps is not
    decided. *Affects:* `txn_order_item_discount`, the tax columns on `txn_order_item`.
62. **Stacking.** Are two offers allowed on one order, and what is the default for a new offer? *Today:* `stacking`
    defaults to `alone`, with a `priority` for the order of offers. *Affects:* `txn_discount`.
63. **Rounding of allocated discounts.** Which line takes the leftover paisa when a discount is split across lines?
    *Affects:* `txn_order_item_discount`, and the revenue split, which must use the net amount.
64. **Discounting renewals.** Does a discount apply to renewal prices? *Today:* `applies_to_price_kind` allows it.
    *Affects:* `txn_discount`.
65. **Time zone of windows.** India time, or the customer's own time zone? *Today:* India time. *Affects:*
    `txn_discount_window`.
66. **Buy-X-get-Y and tiers.** Are they needed? They are not in the plan, and need an effect-tier table if they are.
67. **Legacy `validity_type` on coupons.** Four coupons set it to 3. What did it mean? *Affects:* the coupon migration.
68. **`txn_order.coupon_id`.** Resolved: `032_drop_coupons.sql` removes the column and the old coupon tables.
