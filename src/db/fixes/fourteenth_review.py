"""One-off data changes from the review of 2026-12-13. Kept out of db/ddl, as data fixes are.

1. Customers' joined dates: the load gave every customer the day it ran. Each gets the day they signed up
   on the old site (tb_student.added_on, in customer_join_dates.csv beside this file: the old customer
   number and the time only). Where an email had two old records, the earlier date.
2. Artists the old site listed as "other artists" (paid project fees in June 2023, no kind of artist):
   three were already artists here, and are merged into them, with their bank details and payouts
   (Kottakkal Madhu, Mayavarma.A.A into Maya Varma, Neena into Dr Neena Prasad); Ajithkumar, a test
   record, is deleted; Kannan K P and Sivaprasad Nandakumar are made music artists. The one fee dated
   20 Jun 2003 is dated 20 Jun 2023, as the other three are.
3. The old site's two projects (GG Mohiniyattam, Gita Govindam Mohiniyattam) were only labels for those
   fees. The fees keep the name in their note, and the projects are deleted.
4. Articles: the newspapers' names are tidied (one name per paper); the old site's own search-engine title
   and description for the latest updates that had real wording (not just the title again); and the old
   links between articles and gurus (both in article_extras.csv beside this file).

Each change is in the history under the account given. A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/fourteenth_review.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/fourteenth_review.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import func, select, text, update  # noqa: E402

from app import items, people  # noqa: E402
from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Account, Article, ArticleLink, BankAccount, Contributor, ContributorArea, DimClassArea, Item, Payout,
    Profile, Publication,
)
from app.web import audit  # noqa: E402

JOIN_DATES = HERE / "customer_join_dates.csv"
ARTICLE_EXTRAS = HERE / "article_extras.csv"

# (the record to fold in, the one kept): old-site table and number
MERGES = [(("tb_other_artist", 5), ("tb_music_artist", 9)),   # Kottakkal Madhu
          (("tb_other_artist", 3), ("tb_music_artist", 8)),   # Mayavarma.A.A -> Maya Varma
          (("tb_other_artist", 2), ("tb_guru_basics", 28))]   # Neena -> Dr Neena Prasad
DELETE = ("tb_other_artist", 1)                               # Ajithkumar
MUSIC = [("tb_other_artist", 4), ("tb_other_artist", 6)]      # Kannan K P, Sivaprasad Nandakumar
PROJECTS = [2, 3]                                             # tb_project: GG Mohiniyattam, Gita Govindam Mohiniyattam
# newspapers: the name kept for each name the old site used
PAPERS = {"New Indian Express": "The New Indian Express", "Times Of India": "The Times of India",
          "DECCAN HERALD": "Deccan Herald", "FINANCIAL EXPRESS": "Financial Express",
          "Better India": "The Better India"}
# what can point at an artist; a record is merged only when nothing but these points at it
MOVABLE = {"usr_bank_accounts", "rev_payout"}
POINTING = ["cnt_art_form_quote", "cnt_item_contributor", "rev_rate", "rev_revenue_line", "rev_split_rule_line",
            "usr_contributor_area", "usr_contributor_categories", "usr_contributor_descriptions",
            "usr_account_contributor", "usr_contributor_picture", "usr_contributor_profiles",
            "usr_contributor_social_links", "usr_contributor_tag", "cnt_article_link"]


def artist(db, ref) -> Contributor | None:
    found = db.execute(text("SELECT id FROM usr_contributors WHERE legacy_table = :t AND legacy_id = :i"),
                       {"t": ref[0], "i": ref[1]}).scalar()
    return db.get(Contributor, found) if found else None


def old_item(db, table: str, legacy_id: int) -> Item | None:
    found = db.execute(text("SELECT id FROM cnt_item WHERE legacy_table = :t AND legacy_id = :i AND deleted_at IS NULL"),
                       {"t": table, "i": legacy_id}).scalar()
    return db.get(Item, found) if found else None


# ---------- 1. joined dates ----------

def join_dates(db, actor, apply: bool) -> int:
    with open(JOIN_DATES, newline="", encoding="utf-8") as f:
        joined = {int(r["student_id"]): datetime.strptime(r["joined"], "%Y-%m-%d %H:%M:%S") for r in csv.DictReader(f)}
    rows = db.execute(select(Account.id, Account.legacy_id, Account.created_at)
                      .where(Account.legacy_source == "tb_student")).all()
    changes = [(aid, joined[lid]) for aid, lid, now in rows if lid in joined and now != joined[lid]]
    if changes:
        print(f"  {len(changes)} customers, such as account {changes[0][0]}: joined {changes[0][1]:%d %b %Y}")
    if apply and changes:
        for aid, when in changes:
            db.execute(update(Account).where(Account.id == aid).values(created_at=when))
            db.execute(update(Profile).where(Profile.account_id == aid).values(created_at=when))
        audit(db, actor, "customer.join_dates", "account", None, after={"customers": len(changes),
                                                                         "from": "tb_student.added_on"})
        db.commit()
    return len(changes)


# ---------- 2. artists ----------

def _pointing(db, person_id: int) -> list[str]:
    return [t for t in POINTING if db.execute(text(f"SELECT COUNT(*) FROM {t} WHERE contributor_id = :c"),
                                              {"c": person_id}).scalar()]


def merge_artists(db, actor, apply: bool) -> int:
    done = 0
    for gone_ref, kept_ref in MERGES:
        gone, kept = artist(db, gone_ref), artist(db, kept_ref)
        if gone is None or kept is None or gone.merged_into_id:
            continue
        blocking = _pointing(db, gone.id)
        if blocking:
            print(f"  NOT merged: {gone.display_name} (artist {gone.id}) also has rows in {', '.join(blocking)}")
            continue
        banks = db.execute(select(func.count()).select_from(BankAccount).where(BankAccount.contributor_id == gone.id)).scalar()
        payouts = db.execute(select(func.count()).select_from(Payout).where(Payout.contributor_id == gone.id)).scalar()
        print(f"  {gone.display_name} (artist {gone.id}) into {kept.display_name} (artist {kept.id}): "
              f"{banks} bank account(s), {payouts} payout(s) move")
        done += 1
        if apply:
            db.execute(update(BankAccount).where(BankAccount.contributor_id == gone.id).values(contributor_id=kept.id))
            db.execute(update(Payout).where(Payout.contributor_id == gone.id).values(contributor_id=kept.id))
            gone.merged_into_id, gone.status, gone.profile_status = kept.id, "inactive", "draft"
            audit(db, actor, "contributor.merge", "contributor", gone.id, before={"name": gone.display_name},
                  after={"merged_into": kept.id, "bank_accounts": banks, "payouts": payouts})
            db.commit()
    return done


def delete_test_artist(db, actor, apply: bool) -> int:
    person = artist(db, DELETE)
    if person is None or person.deleted_at is not None:
        return 0
    print(f"  delete {person.display_name} (artist {person.id})")
    if apply:
        people.delete_contributor(db, actor, person)  # refuses if anything is attached
    return 1


def music_kind(db, actor, apply: bool) -> int:
    music = db.execute(select(DimClassArea).where(DimClassArea.code == "music")).scalar_one()
    done = 0
    for ref in MUSIC:
        person = artist(db, ref)
        if person is None or db.get(ContributorArea, (person.id, music.id)):
            continue
        print(f"  {person.display_name} (artist {person.id}) becomes a music artist")
        done += 1
        if apply:
            db.add(ContributorArea(contributor_id=person.id, area_id=music.id))
            audit(db, actor, "contributor.update", "contributor", person.id, before={"kinds": []},
                  after={"kinds": [music.code]})
            db.commit()
    return done


def fee_date(db, actor, apply: bool) -> int:
    rows = list(db.execute(select(Payout).where(Payout.kind == "project_fee", Payout.paid_on == date(2003, 6, 20)))
                .scalars())
    for p in rows:
        print(f"  payout {p.id}: paid on 20 Jun 2003 -> 20 Jun 2023")
        if apply:
            p.paid_on = date(2023, 6, 20)
            audit(db, actor, "payout.update", "payout", p.id, before={"paid_on": date(2003, 6, 20)},
                  after={"paid_on": p.paid_on})
            db.commit()
    return len(rows)


# ---------- 3. the old projects ----------

def projects(db, actor, apply: bool) -> int:
    done = 0
    for legacy_id in PROJECTS:
        item = old_item(db, "tb_project", legacy_id)
        if item is None:
            continue
        fees = list(db.execute(select(Payout).where(Payout.project_item_id == item.id)).scalars())
        print(f"  delete the project {item.title} (item {item.id}); {len(fees)} fee(s) keep its name in their note")
        done += 1
        if apply:
            for p in fees:
                before = {"project": item.id, "remarks": p.remarks}
                p.remarks = f"{(p.remarks or '').strip()} Project fee for {item.title}.".strip()[:500]
                p.project_item_id = None
                audit(db, actor, "payout.update", "payout", p.id, before=before, after={"project": None,
                                                                                        "remarks": p.remarks})
            db.flush()
            items.delete_item(db, item, actor)
    return done


# ---------- 4. articles ----------

def papers(db, actor, apply: bool) -> int:
    done = 0
    for old, new in PAPERS.items():
        row = db.execute(select(Publication).where(Publication.name == old)).scalar()
        if row is None or row.name == new:  # (the collation ignores case, so compare exactly)
            continue
        same = db.execute(select(Publication).where(Publication.name == new, Publication.id != row.id)).scalar()
        print(f"  {old!r} -> {new!r}" + (" (merged)" if same else ""))
        done += 1
        if apply:
            if same:
                db.execute(update(Article).where(Article.publication_id == row.id).values(publication_id=same.id))
                db.delete(row)
            else:
                row.name = new
            audit(db, actor, "publication.update", "publication", row.id, before={"name": old}, after={"name": new})
            db.commit()
    return done


def _article(db, update_id: int) -> Item | None:
    item = old_item(db, "tb_latest_updates", update_id)
    return item if item is not None and item.kind == "article" else None


def article_extras(db, actor, apply: bool) -> tuple[int, int]:
    with open(ARTICLE_EXTRAS, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    seo = links = 0
    for row in rows:
        item = _article(db, int(row["update_id"]))
        if item is None:
            continue
        changed = {}
        for name in ("meta_title", "meta_description"):
            if row[name] and not getattr(item, name):
                changed[name] = (None, row[name])
        if changed:
            seo += 1
            print(f"  {item.title[:60]}: search-engine {' and '.join(k.split('_')[1] for k in changed)}")
            if apply:
                for name, (_, value) in changed.items():
                    setattr(item, name, value)
                log_change(db, item, actor, changed)
        if row["guru_id"]:
            guru = artist(db, ("tb_guru_basics", int(row["guru_id"])))
            while guru is not None and guru.merged_into_id:
                guru = db.get(Contributor, guru.merged_into_id)
            if guru is not None and not db.execute(select(ArticleLink.id).where(
                    ArticleLink.article_item_id == item.id, ArticleLink.contributor_id == guru.id)).first():
                links += 1
                print(f"  {item.title[:60]}: linked to {guru.display_name}")
                if apply:
                    db.add(ArticleLink(article_item_id=item.id, contributor_id=guru.id))
                    log_change(db, item, actor, {"linked to": (None, f"Artist: {guru.display_name}")})
        if apply:
            db.commit()
    return seo, links


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args[0].strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args[0]}.")
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    print(f"Customers given their old joined date: {join_dates(db, actor, apply)}")
    print(f"Artists merged into the record kept: {merge_artists(db, actor, apply)}")
    print(f"Test artist deleted: {delete_test_artist(db, actor, apply)}")
    print(f"Made music artists: {music_kind(db, actor, apply)}")
    print(f"Fee dates corrected: {fee_date(db, actor, apply)}")
    print(f"Old projects deleted: {projects(db, actor, apply)}")
    print(f"Newspaper names tidied: {papers(db, actor, apply)}")
    seo, links = article_extras(db, actor, apply)
    print(f"Latest updates given their old search-engine wording: {seo}")
    print(f"Article links to gurus brought back: {links}")
    db.close()


if __name__ == "__main__":
    main()
