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
- **The legacy load covers what the dump holds.** Both loads have run on real MySQL 8.4, in CI and on dev. What
  is still missing (business data, media files) and every row set aside, with the reason, are in "Legacy data:
  action items" below.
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

## Legacy data: action items

Where the move from the old database stands, and what is needed to finish it. Both loads have run on dev
(5 December 2026): 9,369 rows from `db/migrate_legacy.py` and 34,312 from `db/migrate_legacy_rest.py`. Every
row in the dump was either loaded or listed in a report with its reason (part C). Three things remain: the
business data the dump doesn't have (A), the media files (B), and decisions on the rows set aside (C).

### A. Data the admin needs that the dump doesn't have

The dump has the catalogue but not the business history. It has 3 of the old site's students and no orders,
payments, revenue or bank details. You hold this data separately. To make every admin screen work, we need the
tables below. The easiest form is the same tables from the old site's live database, exported like the dump. If
some come from somewhere else (a payment gateway report, the accounts), the minimum fields are listed.

**Keep the old student ids.** About 2,600 rows already in the dump (coupon assignments, reviews, playlists,
certificates) point at students by their old id. They load as soon as students with those ids exist. If the
customer list comes without the old ids, those rows can't be matched.

In order of priority:

| Admin screen | What it needs | Old site table | Minimum fields, if not from the old database | Fills |
|---|---|---|---|---|
| Customers | Every student | `tb_student` (ids up to 6,873; the dump has 3) | old id, name, email, phone, country, state, joined on, active or not | `usr_accounts`, `usr_profiles` |
| Orders | Every purchase, and what was in it | `tb_purchase_new`, `tb_purchase_items` (both empty in the dump) | order id, student id, date, each item bought (class package, album, product), price in INR or USD, coupon, status | `txn_order`, `txn_order_item` |
| Orders: payments | Each payment and its outcome | `tb_transaction_log` (empty) | order id, gateway, gateway payment id, amount, currency, status, date | `txn_payment`, `log_order_status` |
| Access | Who can watch what, and until when | Worked out from the purchase items and the packages already loaded | from orders: start and expiry per item, if they differ from the package validity | `txn_entitlement` |
| Revenue per sale, Sales payouts | How each sale was split, and what was paid out | `tb_revenue_generate`, `tb_revenue_generate_sub` (empty) | sale, payee (guru or artist), head, share, amount, paid or not, paid on | `rev_revenue_entry`, `rev_revenue_line`, `rev_payout` |
| Payee bank details | Where gurus and artists are paid | `tb_guru_bank` (empty) | contributor, account name, bank, account number, IFSC. Send these through a secure channel, never email or chat | `usr_bank_accounts` |
| Reviews | Reviews by students | `tb_rating_review`: 163 rows waiting | none: they load once the students exist | `eng_rating_review` |
| Coupons | Which students each coupon was given to | `tb_coupon_student_link`: 1,786 rows waiting | none: they load once the students exist | `txn_coupon_account` |
| Playlists | Students' saved music | `tb_music_list`: 591 rows waiting | none: they load once the students exist | `cnt_collection` (playlist) |
| Certificates | Certificates downloaded | `tb_certificate_download`: 20 rows waiting | none: need the students and purchases | `eng_certificate_download` |
| Shipments | Deliveries of physical products | `tb_delivery_address`, `tb_delivery_details`, `tb_shipping_details`, `tb_product_delivery`: 64 rows waiting | none: need the purchases | `txn_delivery_address`, `txn_shipment` |
| Sign-in history | Past sign-ins | `tb_student_login_log` (empty) | optional; useful only for support | `log_login_attempts` |

Not needed: `tb_cart` (20 abandoned carts from 2019 with no account) and the 20 failed password sign-ins.

*Asking:* (a) a full export of the live database now, so the loads can be extended and tested against real
orders; (b) a fresh one at go-live, which both loads run against into a clean database. *Affects:*
`db/migrate_legacy.py`, `db/migrate_legacy_rest.py`, and question 1.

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

The loads sort the rows they don't take as-is into three lists. **Excluded:** not loaded, and not meant to be.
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
| 2,624 rows | Playlists, coupon assignments, reviews, certificates and deliveries of students or purchases not in the dump (part A) | Nothing to attach them to yet. They load when the full export arrives |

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
| 18 | Revenue split settings that take 100% or more off the top (for example 122%), leaving nothing to share | Did the old site apply off-the-top heads one after another, or each from the full price? (21) |
| 13 | Album packages with no rupee price | Loaded as inactive. Price them, or leave them off |
| 15 | Coupons: none had a code on the old site, so each got `LEGACY<id>`; 4 were given to chosen students who aren't in the dump | Set real codes before use; assign the 4 again |
| 2 | Classes with several teachers linked and none named as main (legacy 42 with 6, legacy 58 with 2) | The first linked was made the main teacher. Check it is the right one |
| 13 | Free classes whose typed dance form matches no dance form | Set the dance form on each class |
| 12 | Teachers typed on 10 free classes who were never gurus or artists on the old site: Anita Ratnam, Manju Barggavee, Bimbavati Devi, Anita Sharma, Kalamandalam Geethanandan, Kalamandalam Sivan Namboodiri (2 classes), Margi Sathi, MSDY Kala Mandali, Inchakkadu Ramachandran Pillai, Kalamandalam Ratheesan, Margi Ramanunni | Add each person under Gurus and artists, then set them on the class. Should they be gurus or artists? |
| 1 | A free-class teacher matched by a near spelling ("Deepti Omcherry Bhalla" to Dr Deepti Omchery Bhalla) | Check it is the same person |
| 8 | Gallery videos with no link | Find the link, or remove them |
| 3 | Pages with a YouTube link in their text | Add the video as media on the page |
| 3 | The students in the dump | Their old passwords are not carried over. They must set a new one |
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
| Three records named "Invis" (one Dance and Beyond Dance, two music drafts that can't be chosen) | Invis | Say whether they are one, or the house producer Invis Multimedia. |
| Merged records' own "About" text | Dr Deepti Omchery Bhalla, Dr Rajashree Warrier | Moved to the kept record's Biography tab, switched off. Show it or leave it. |
| Levels | Every dance artist: Kalamandalam Gopi, Madhavi Mudgal and Bragha Bessell are Veteran Gurus (the old site's senior artists); everyone else is a Contemporary Guru | Change any who are Art Practitioners, or Veteran Gurus the old site didn't mark. |

*Affects:* artists' pages and the teacher lists of classes (a class's teacher is an artist of its section's kind
who can be chosen).

## Across all phases

1. **Real order history.** The legacy dump has no rows in `tb_purchase_new`, `tb_purchase_items` or
   `tb_transaction_log`. *Today:* orders, payments and revenue tables are designed from the legacy columns and
   have only been tested on generated rows. *Asking:* when a production export of orders, payments and
   transactions is available, we will test the load against it. *Affects:* `007_commerce.sql`, `008_revenue.sql`.

   What the dump lacks, and what each admin screen needs, is in "Legacy data: action items", part A.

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
