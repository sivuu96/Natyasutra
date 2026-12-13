"""Artists and producers (contributors), and customers.

Artists (fifth review, 2026-12-07): everyone is an artist. "Guru" is only the word the live site uses
for dance artists. An artist is one or more kinds, one per section of the catalogue (dim_class_area):
a Dance artist, a Music artist, a Beyond Dance artist, and a kind for any section added later. For each
kind they have one main category from that section's list (their main dance form, music category or
topic), and a dance artist has a level: Veteran Guru, Contemporary Guru or Art Practitioner.
Producers (a company such as Invis Multimedia) are their own kind. "Can be chosen" (status) says
whether they can be picked for new work; whether their page is on the site is its Live state.

Contributors:
- Profile, biography sections, social links, kinds, and bank accounts.
- Contact details are private: shown in the admin, never on the site.
- Bank account numbers are encrypted (security.encrypt_account_number). Lists show the last four
  digits. Seeing the full number needs bank_details.reveal and a recent confirmation, and is logged.

Customers:
- An account with the customer role, with a personal profile. Admins can add a customer (for an
  offline sale), correct their details, verify their email by hand, and suspend, reactivate or close
  the account. The account is never deleted, so orders and history stay intact.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from dataclasses import dataclass

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import richtext
from app.content import ValidationError
from app.forms import Field
from app.models import (
    Account, AccountInterest, AccountRole, BankAccount, Contributor, ContributorArea, ContributorCategory, ContributorTag,
    ContributorLink, ContributorPicture, ContributorProfile, ContributorSocialLink, DimCategory, DimClassArea, DimCountry,
    DimMaritalStatus, DimState, Entitlement, Feedback, Item, ItemContributor, LearnerProfile, LoginAttempt, Order,
    Profile, RatingReview,
)
from app.security import decrypt_account_number, encrypt_account_number
from app.web import audit

CONTRIBUTOR_TYPES = {"guru": "Guru", "artist": "Artist", "producer": "Producer"}  # the loader's record type
SOCIAL_TYPES = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook", "x": "X (Twitter)",
                "linkedin": "LinkedIn", "website": "Website", "other": "Other"}
LEVEL_AREA = "dance"  # only dance artists have a level
GURU_LEVELS = {
    "veteran": ("Veteran Guru", "Respected masters with years of experience, known for their valuable contributions, "
                                "deep knowledge, and guidance."),
    "contemporary": ("Contemporary Guru", "Active artists of today who continue to perform and share their creativity "
                                          "and evolving interpretations."),
    "practitioner": ("Art Practitioner", "Committed individuals who teach, practice, and support the art, helping to "
                                         "pass on knowledge to the next generation."),
}
PRODUCER = "producer"


# ---------- kinds of artist ----------

def kinds(db: Session) -> list[DimClassArea]:
    """One kind of artist per section, switched off or not: Music has artists though its classes are off."""
    return list(db.execute(select(DimClassArea).order_by(DimClassArea.sort_order, DimClassArea.id)).scalars())


def kind_label(area: DimClassArea, plural: bool = False) -> str:
    return f"{area.short_label} artist{'s' if plural else ''}"


@dataclass
class KindRow:
    area: DimClassArea
    main: DimCategory | None
    level: str | None

    @property
    def level_label(self) -> str:
        return GURU_LEVELS[self.level][0] if self.level in GURU_LEVELS else ""


def kinds_of(db: Session, ids: list[int]) -> dict[int, list[KindRow]]:
    result: dict[int, list[KindRow]] = {}
    for link, area, main in db.execute(
            select(ContributorArea, DimClassArea, DimCategory)
            .join(DimClassArea, DimClassArea.id == ContributorArea.area_id)
            .outerjoin(DimCategory, DimCategory.id == ContributorArea.main_category_id)
            .where(ContributorArea.contributor_id.in_(ids or [0]))
            .order_by(DimClassArea.sort_order, DimClassArea.id)).all():
        result.setdefault(link.contributor_id, []).append(KindRow(area, main, link.guru_level))
    return result


def old_categories(db: Session, person_id: int) -> dict[str, list[str]]:
    """What the old site listed for them, per list (dance, music, culture): a hint for choosing the main one."""
    parents = {c.id: c for c in db.execute(select(DimCategory)).scalars()}
    result: dict[str, list[str]] = {}
    for c in db.execute(select(DimCategory).join(ContributorCategory, ContributorCategory.category_id == DimCategory.id)
                        .where(ContributorCategory.contributor_id == person_id,
                               ContributorCategory.is_active.is_(True), DimCategory.is_active.is_(True))
                        .order_by(DimCategory.label)).scalars():
        name = category_name(c, parents)
        if name not in result.setdefault(c.domain, []):
            result[c.domain].append(name)
    return result


def category_name(c: DimCategory, parents: dict[int, DimCategory]) -> str:
    """A category with its group where the list is grouped (Carnatic: Vocal), so two "Vocal"s differ.
    Dance forms sit inside the one "Dance" row, so they show alone."""
    parent = parents.get(c.parent_id) if c.parent_id else None
    return f"{parent.label}: {c.label}" if parent is not None and parent.parent_id is None and c.domain != "dance" else c.label


def category_choices(db: Session) -> dict[str, list[tuple[int, str]]]:
    """Each section's list, for the main category: what can be chosen, as (id, name), groups left out."""
    rows = list(db.execute(select(DimCategory).where(DimCategory.is_active.is_(True))).scalars())
    parents = {c.id: c for c in db.execute(select(DimCategory)).scalars()}
    groups = {c.parent_id for c in rows if c.parent_id}
    result: dict[str, list[tuple[int, str]]] = {}
    for c in rows:
        if c.id in groups and c.domain != "dance":
            continue  # a group (Carnatic) is not a category of its own
        if c.domain == "dance" and c.parent_id is None:
            continue  # the "Dance" row that holds the dance forms
        result.setdefault(c.domain, []).append((c.id, category_name(c, parents)))
    for choices in result.values():
        choices.sort(key=lambda pair: pair[1].lower())
    return result


def save_kinds(db: Session, actor: Account, person: Contributor, form) -> None:
    if person.contributor_type == PRODUCER:
        raise ValidationError("A producer has no kind of artist.")
    current = {k.area_id: k for k in db.execute(select(ContributorArea).where(
        ContributorArea.contributor_id == person.id)).scalars()}
    wanted: dict[int, tuple[int | None, str | None]] = {}
    for area in kinds(db):
        if form.get(f"kind_{area.code}") not in ("1", "on"):
            continue
        main_id = _int(form.get(f"main_{area.code}"))
        if main_id is not None:
            main = db.get(DimCategory, main_id)
            if main is None or main.domain != area.category_domain:
                raise ValidationError(f"Choose their main {area.category_label.lower()} from the list.")
            if not main.is_active and (area.id not in current or current[area.id].main_category_id != main_id):
                raise ValidationError(f"{main.label} is hidden, so it can't be chosen. Choose another.")
        level = (form.get(f"level_{area.code}") or None) if area.code == LEVEL_AREA else None
        if level is not None and level not in GURU_LEVELS:
            raise ValidationError("Choose their level from the list.")
        wanted[area.id] = (main_id, level)
    if not wanted:
        raise ValidationError("Tick at least one kind of artist.")
    before = {a: (c.main_category_id, c.guru_level) for a, c in current.items()}
    for area_id, link in current.items():
        if area_id not in wanted:
            db.delete(link)
    for area_id, (main_id, level) in wanted.items():
        link = current.get(area_id)
        if link is None:
            db.add(ContributorArea(contributor_id=person.id, area_id=area_id, main_category_id=main_id, guru_level=level))
        else:
            link.main_category_id, link.guru_level = main_id, level
    if before != wanted:
        audit(db, actor, "contributor.kinds", "contributor", person.id,
              before={str(k): list(v) for k, v in before.items()}, after={str(k): list(v) for k, v in wanted.items()})
    db.commit()


def _int(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ---------- contributors ----------

def contributor_fields() -> list[Field]:
    return [
        Field("display_name", "Name as shown on the site", required=True, max=255),
        Field("can_be_chosen", "Can be chosen", "bool",
              help="Untick to stop them being picked as a teacher or credited on new work. Their page is set apart, on the right."),
    ]


def profile_fields() -> list[Field]:
    return [
        Field("short_bio", "Short biography (shown on the site)", "textarea", max=500),
        Field("website", "Website", "url", max=500),
        Field("profile_image_key", "Profile picture", "picture", max=500),
        Field("banner_image_key", "Banner picture", "picture", max=500),
        Field("email", "Email (private)", "email", max=255),
        Field("mobile", "Mobile (private)", max=20),
        Field("whatsapp", "WhatsApp (private)", max=20),
        Field("address", "Address (private)", "textarea", max=500),
        Field("meta_title", "Title for search engines", max=255),
        Field("meta_description", "Description for search engines", "textarea", max=500),
        Field("share_image_key", "Share picture", "picture", max=500),
    ]


def _live(now):
    return and_(Contributor.profile_status == "published",
                or_(Contributor.published_from.is_(None), Contributor.published_from <= now))


def contributors_query(q: str = "", kind: str = "", page: str = "", category_id: int | None = None,
                       now: datetime | None = None):
    """kind: a section's code, or 'producer'. page: 'live' or 'not_live'. (Every artist has a kind: adding one
    needs it, and the old site's few without one were sorted out on 2026-12-13, so there is no "No kind yet".)"""
    from app.publishing import india_now
    stmt = select(Contributor).where(Contributor.merged_into_id.is_(None), Contributor.deleted_at.is_(None))
    if q.strip():
        stmt = stmt.where(Contributor.display_name.like(f"%{q.strip()}%"))
    has_kind = select(ContributorArea.contributor_id).join(DimClassArea, DimClassArea.id == ContributorArea.area_id)
    if kind == PRODUCER:
        stmt = stmt.where(Contributor.contributor_type == PRODUCER)
    elif kind:
        stmt = stmt.where(Contributor.id.in_(has_kind.where(DimClassArea.code == kind)))
    if page == "live":
        stmt = stmt.where(_live(now or india_now()))
    elif page == "not_live":
        stmt = stmt.where(~_live(now or india_now()))
    if category_id:
        stmt = stmt.where(Contributor.id.in_(select(ContributorArea.contributor_id)
                                             .where(ContributorArea.main_category_id == category_id)))
    return stmt.order_by(Contributor.display_name)


def kind_counts(db: Session) -> dict[str, int]:
    counts = {code: n for code, n in db.execute(
        select(DimClassArea.code, func.count(ContributorArea.contributor_id))
        .join(ContributorArea, ContributorArea.area_id == DimClassArea.id)
        .join(Contributor, Contributor.id == ContributorArea.contributor_id)
        .where(Contributor.merged_into_id.is_(None), Contributor.deleted_at.is_(None)).group_by(DimClassArea.code)).all()}
    for name in (PRODUCER,):
        counts[name] = db.execute(select(func.count()).select_from(contributors_query(kind=name).subquery())).scalar()
    counts[""] = db.execute(select(func.count()).select_from(contributors_query().subquery())).scalar()
    return counts


def teachers(db: Session, area_id: int | None = None) -> list[Contributor]:
    """Artists who can be chosen as a class's teacher: of the class's section's kind (any section's if not given)."""
    kind = select(ContributorArea.contributor_id)
    if area_id:
        kind = kind.where(ContributorArea.area_id == area_id)
    return list(db.execute(select(Contributor).where(Contributor.status == "active", Contributor.merged_into_id.is_(None),
                                                     Contributor.deleted_at.is_(None),
                                                     Contributor.id.in_(kind))
                           .order_by(Contributor.display_name)).scalars())


def credit_counts(db: Session, ids: list[int]) -> dict[int, int]:
    """What each is credited on, as their Credited on tab counts it: deleted things left out."""
    return dict(db.execute(select(ItemContributor.contributor_id, func.count(func.distinct(ItemContributor.item_id)))
                           .join(Item, Item.id == ItemContributor.item_id)
                           .where(ItemContributor.contributor_id.in_(ids or [0]), Item.deleted_at.is_(None))
                           .group_by(ItemContributor.contributor_id)).all())


def get_contributor(db: Session, contributor_id: int) -> Contributor:
    person = db.get(Contributor, contributor_id)
    if person is None or person.deleted_at is not None:
        raise LookupError("person")
    return person


# ---------- deleting an artist (eighth review, 2026-12-10) ----------
# Like a class: only one the accounts don't need. Earnings, payouts, bank accounts and revenue splits stay
# for the books, so an artist with any of them is taken off the site instead (Unpublish). Their class
# credits are taken off; the row stays (deleted_at) with its history, and leaves every list and the site.

def delete_blockers(db: Session, person: Contributor) -> list[str]:
    from app.models import Payout, RevenueLine, SplitRuleLine

    def count(model, *where) -> int:
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()
    checks = [
        (count(RevenueLine, RevenueLine.contributor_id == person.id), "earning", "earnings"),
        (count(Payout, Payout.contributor_id == person.id), "payout", "payouts"),
        (count(BankAccount, BankAccount.contributor_id == person.id), "bank account", "bank accounts"),
        (count(SplitRuleLine, SplitRuleLine.contributor_id == person.id), "revenue split", "revenue splits"),
        (count(ContributorLink, ContributorLink.contributor_id == person.id), "sign-in", "sign-ins"),
    ]
    found = [f"{n} {one if n == 1 else many}" for n, one, many in checks if n]
    if person.is_in_house:
        found.insert(0, "the platform's own production credit")
    return found


def delete_contributor(db: Session, actor: Account, person: Contributor) -> None:
    from app.models import ArtFormQuote
    blockers = delete_blockers(db, person)
    if blockers:
        raise ValidationError(f"{person.display_name} can't be deleted: they have {', '.join(blockers)}. "
                              "Take their page off the site instead (Unpublish); it is kept with its history.")
    credits = list(db.execute(select(ItemContributor).where(ItemContributor.contributor_id == person.id)).scalars())
    for credit in credits:
        db.delete(credit)
    for quote in db.execute(select(ArtFormQuote).where(ArtFormQuote.contributor_id == person.id)).scalars():
        db.delete(quote)
    before = {"status": person.status, "page": person.profile_status, "credits": len(credits)}
    person.status, person.profile_status, person.deleted_at = "inactive", "draft", datetime.utcnow()
    audit(db, actor, "contributor.delete", "contributor", person.id, before=before,
          after={"deleted": True, "name": person.display_name})
    db.commit()


def create_contributor(db: Session, actor: Account, name: str, kind_codes: list[str], producer: bool = False) -> Contributor:
    name = (name or "").strip()[:255]
    if not name:
        raise ValidationError("Enter their name as shown on the site.")
    areas = {a.code: a for a in kinds(db)}
    chosen = [areas[c] for c in kind_codes if c in areas]
    if producer and chosen:
        raise ValidationError("A producer is a company, not a kind of artist. Choose one or the other.")
    if not producer and not chosen:
        raise ValidationError("Tick at least one kind of artist, or choose Producer.")
    duplicate = db.execute(select(Contributor).where(Contributor.display_name == name,
                                                     Contributor.merged_into_id.is_(None), Contributor.deleted_at.is_(None))).first()
    if duplicate:
        raise ValidationError("Someone with that name already exists. Open them from the list instead, "
                              "and tick another kind there if they are one.")
    ctype = PRODUCER if producer else ("guru" if any(a.code == LEVEL_AREA for a in chosen) else "artist")
    person = Contributor(display_name=name, contributor_type=ctype, status="active", created_at=datetime.utcnow())
    db.add(person)
    db.flush()
    for area in chosen:
        db.add(ContributorArea(contributor_id=person.id, area_id=area.id))
    audit(db, actor, "contributor.create", "contributor", person.id,
          after={"display_name": name, "kinds": [a.code for a in chosen], "producer": producer})
    db.commit()
    return person


def profile_of(db: Session, contributor_id: int) -> ContributorProfile:
    profile = db.get(ContributorProfile, contributor_id)
    if profile is None:
        profile = ContributorProfile(contributor_id=contributor_id)
    return profile


# The groups of their Credited on tab (twelfth review, 2026-12-12: a workshop such as KATHA is not a class).
CREDIT_GROUPS = {"classes": "Classes", "events": "Workshops and webinars", "free": "Free videos",
                 "albums": "Music albums", "other": "Other"}


def credit_group(kind: str | None, ckind: str | None, cformat: str | None) -> str:
    if ckind == "programme":
        return "events" if cformat in ("workshop", "webinar") else "classes"
    if ckind == "video_playlist":
        return "free"
    if ckind == "album":
        return "albums"
    return "other"


def credited_groups(db: Session, person_id: int) -> list[tuple[str, list[tuple[Item, int | None, str | None]]]]:
    """(group label, [(item, role id, its kind in words)]) for each group with something in it, in order."""
    from app.fmt import COLLECTION_KINDS, label
    from app.models import Collection
    rows = db.execute(
        select(Item, func.min(ItemContributor.role_id), Collection.kind, Collection.format)
        .join(ItemContributor, ItemContributor.item_id == Item.id)
        .outerjoin(Collection, Collection.item_id == Item.id)
        .where(ItemContributor.contributor_id == person_id, Item.deleted_at.is_(None))
        .group_by(Item.id, Collection.kind, Collection.format).order_by(Item.title)).all()
    grouped: dict[str, list] = {key: [] for key in CREDIT_GROUPS}
    for item, role_id, ckind, cformat in rows:
        key = credit_group(item.kind, ckind, cformat)
        what = (cformat.capitalize() if ckind == "programme" and cformat in ("workshop", "webinar")
                else label(COLLECTION_KINDS, ckind) if ckind else item.kind.capitalize())
        grouped[key].append((item, role_id, what))
    return [(CREDIT_GROUPS[k], v) for k, v in grouped.items() if v]


def contributor_detail(db: Session, person: Contributor) -> dict:
    from app import items
    groups = credited_groups(db, person.id)
    credited = [(it, role_id) for _, rows in groups for it, role_id, _ in rows]
    return {
        "person": person,
        "profile": profile_of(db, person.id),
        "biography": biography_text(db, person.id),
        "pictures": pictures_of(db, person.id),
        "links": list(db.execute(select(ContributorSocialLink).where(
            ContributorSocialLink.contributor_id == person.id).order_by(ContributorSocialLink.id)).scalars()),
        "kinds": kinds_of(db, [person.id]).get(person.id, []),
        "old_categories": old_categories(db, person.id),
        "merged_from": list(db.execute(select(Contributor).where(Contributor.merged_into_id == person.id)).scalars()),
        "credited": credited,
        "credited_groups": groups,
        "credited_urls": items.item_urls(db, [c[0] for c in credited]),
        "banks": list(db.execute(select(BankAccount).where(BankAccount.contributor_id == person.id)
                                 .order_by(BankAccount.is_active.desc(), BankAccount.id.desc())).scalars()),
        "logins": [tuple(r) for r in db.execute(
            select(ContributorLink, Account).join(Account, Account.id == ContributorLink.account_id)
            .where(ContributorLink.contributor_id == person.id)).all()],
    }


def contributor_tags(db: Session, contributor_id: int) -> str:
    """An artist's tags as typed in their Tags box."""
    from app.models import Tag
    return ", ".join(db.execute(select(Tag.label).join(ContributorTag, ContributorTag.tag_id == Tag.id)
                                .where(ContributorTag.contributor_id == contributor_id).order_by(Tag.label)).scalars())


def set_contributor_tags(db: Session, person: Contributor, typed: str | None) -> tuple[str, str] | None:
    """Give the artist the tags typed. Returns (before, after) if they changed."""
    from sqlalchemy import delete
    from app import items
    before = contributor_tags(db, person.id)
    wanted = items.typed_tags(typed)
    if sorted(wanted) == sorted(t for t in before.split(", ") if t):
        return None
    db.execute(delete(ContributorTag).where(ContributorTag.contributor_id == person.id))
    for label in wanted:
        db.add(ContributorTag(contributor_id=person.id, tag_id=items.tag_named(db, label).id))
    db.flush()
    return before, ", ".join(sorted(wanted))


def save_contributor(db: Session, actor: Account, person: Contributor, details: dict, profile_data: dict,
                     tags: str | None = None) -> None:
    from app.forms import apply
    changed = apply(person, details)
    profile = profile_of(db, person.id)
    if profile not in db:
        db.add(profile)
    changed.update(apply(profile, profile_data))
    if tags is not None:
        tag_change = set_contributor_tags(db, person, tags)
        if tag_change:
            changed["tags"] = tag_change
    profile.updated_at = datetime.utcnow()
    if changed:
        audit(db, actor, "contributor.update", "contributor", person.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()


# ---------- biography and pictures ----------
# One biography text with headings in it, as a class's description (twelfth review, 2026-12-12; 050 merged
# the old sections into it). The old sections' pictures are the artist's pictures, in order.

def biography_text(db: Session, person_id: int) -> str:
    profile = db.get(ContributorProfile, person_id)
    return richtext.clean(profile.biography) if profile and profile.biography else ""


def save_biography(db: Session, actor: Account, person: Contributor, text_value: str | None) -> bool:
    """Set the biography; True if it changed. Empty takes it off."""
    from app.items import html_from_text
    if len(text_value or "") > 100000:
        raise ValidationError("The biography is too long.")
    body = None if richtext.is_empty(text_value or "") else html_from_text(text_value or "")
    profile = profile_of(db, person.id)
    if (profile.biography or None) == body:
        return False
    before = richtext.plain(profile.biography) if profile.biography else None
    profile.biography, profile.updated_at = body, datetime.utcnow()
    db.add(profile)
    audit(db, actor, "contributor.update_biography", "contributor", person.id,
          before={"biography": (before or "")[:200]}, after={"biography": richtext.plain(body)[:200] if body else None})
    db.commit()
    return True


def pictures_of(db: Session, person_id: int) -> list[ContributorPicture]:
    return list(db.execute(select(ContributorPicture).where(ContributorPicture.contributor_id == person_id)
                           .order_by(ContributorPicture.display_order, ContributorPicture.id)).scalars())


def add_picture(db: Session, actor: Account, person: Contributor, value: str | None, alt_text: str | None) -> None:
    from app.uploads import picture_value
    key = picture_value(value, "The picture")
    if not key:
        raise ValidationError("Give the picture's link, or upload one.")
    last = max([p.display_order for p in pictures_of(db, person.id)] or [0])
    db.add(ContributorPicture(contributor_id=person.id, image_key=key,
                              alt_text=(alt_text or "").strip()[:255] or None, display_order=last + 1))
    audit(db, actor, "contributor.add_picture", "contributor", person.id, after={"picture": key})
    db.commit()


def _picture(db: Session, person: Contributor, picture_id: int) -> ContributorPicture:
    picture = db.get(ContributorPicture, picture_id)
    if picture is None or picture.contributor_id != person.id:
        raise ValidationError("That picture is not on this artist.")
    return picture


def remove_picture(db: Session, actor: Account, person: Contributor, picture_id: int) -> None:
    picture = _picture(db, person, picture_id)
    audit(db, actor, "contributor.remove_picture", "contributor", person.id, before={"picture": picture.image_key})
    db.delete(picture)
    db.commit()


def move_picture(db: Session, actor: Account, person: Contributor, picture_id: int, direction: str) -> bool:
    _picture(db, person, picture_id)
    rows = pictures_of(db, person.id)
    at = next(i for i, p in enumerate(rows) if p.id == picture_id)
    to = at - 1 if direction == "up" else at + 1 if direction == "down" else at
    if to == at or not 0 <= to < len(rows):
        return False
    rows[at], rows[to] = rows[to], rows[at]
    for n, p in enumerate(rows, start=1):
        p.display_order = n
    db.commit()
    return True


def add_link(db: Session, actor: Account, person: Contributor, social_type: str, url: str) -> None:
    if social_type not in SOCIAL_TYPES:
        raise ValidationError("Choose where the link goes.")
    if not (url or "").startswith("https://"):
        raise ValidationError("The link must start with https://.")
    db.add(ContributorSocialLink(contributor_id=person.id, social_type=social_type, url=url.strip()[:500],
                                 is_active=True))
    audit(db, actor, "contributor.add_link", "contributor", person.id, after={"type": social_type, "url": url})
    db.commit()


def remove_link(db: Session, actor: Account, person: Contributor, link_id: int) -> None:
    link = db.get(ContributorSocialLink, link_id)
    if link is None or link.contributor_id != person.id:
        raise ValidationError("That link is not on this person.")
    db.delete(link)
    audit(db, actor, "contributor.remove_link", "contributor", person.id, before={"url": link.url})
    db.commit()


def link_login(db: Session, actor: Account, person: Contributor, email: str) -> None:
    email = (email or "").strip().lower()
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None:
        raise ValidationError("No account has that email. They need to register on the site first.")
    if db.get(ContributorLink, (account.id, person.id)) is not None:
        raise ValidationError("That account is already linked.")
    db.add(ContributorLink(account_id=account.id, contributor_id=person.id, verified_at=datetime.utcnow()))
    existing = db.get(AccountRole, (account.id, "contributor"))
    if existing is None:
        db.add(AccountRole(account_id=account.id, role="contributor", granted_by=actor.id))
    else:
        existing.revoked_at = None
    audit(db, actor, "contributor.link_login", "contributor", person.id, after={"email": email})
    db.commit()


# ---------- bank accounts ----------

IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def add_bank(db: Session, actor: Account, person: Contributor, data: dict) -> BankAccount:
    number = re.sub(r"[\s-]", "", data.get("account_number") or "")
    if not number.isdigit() or not (6 <= len(number) <= 20):
        raise ValidationError("The account number must be 6 to 20 digits.")
    if number != re.sub(r"[\s-]", "", data.get("account_number_again") or ""):
        raise ValidationError("The two account numbers don't match. Type it again.")
    ifsc = (data.get("ifsc") or "").strip().upper()
    if ifsc and not IFSC.match(ifsc):
        raise ValidationError("The IFSC code should look like SBIN0001234.")
    holder = (data.get("holder_name") or "").strip()
    if not holder:
        raise ValidationError("Enter the account holder's name as the bank has it.")
    bank = BankAccount(contributor_id=person.id, holder_name=holder[:255],
                       bank_name=(data.get("bank_name") or "").strip()[:255] or None,
                       branch_name=(data.get("branch_name") or "").strip()[:255] or None, ifsc=ifsc or None,
                       account_number_enc=encrypt_account_number(number), account_last4=number[-4:],
                       is_verified=False, is_active=True, created_at=datetime.utcnow())
    db.add(bank)
    db.flush()
    audit(db, actor, "bank.add", "bank_account", bank.id, after={"contributor": person.display_name,
                                                                  "last4": number[-4:], "ifsc": ifsc})
    db.commit()
    return bank


def get_bank(db: Session, person: Contributor, bank_id: int) -> BankAccount:
    bank = db.get(BankAccount, bank_id)
    if bank is None or bank.contributor_id != person.id:
        raise ValidationError("That bank account is not this person's.")
    return bank


def reveal_bank(db: Session, actor: Account, person: Contributor, bank_id: int) -> str:
    bank = get_bank(db, person, bank_id)
    number = decrypt_account_number(bank.account_number_enc)
    audit(db, actor, "bank.reveal", "bank_account", bank.id, after={"contributor": person.display_name})
    db.commit()
    return number


def set_bank_state(db: Session, actor: Account, person: Contributor, bank_id: int, verified: bool | None = None,
                   active: bool | None = None) -> None:
    bank = get_bank(db, person, bank_id)
    if verified is not None:
        bank.is_verified = verified
    if active is not None:
        bank.is_active = active
    audit(db, actor, "bank.update", "bank_account", bank.id, after={"verified": bank.is_verified,
                                                                     "active": bank.is_active})
    db.commit()


# ---------- customers ----------

def customer_profile_fields(db: Session) -> list[Field]:
    countries = {c.id: c.name for c in db.execute(select(DimCountry).where(DimCountry.is_active.is_(True))
                                                  .order_by(DimCountry.name)).scalars()}
    states = {s.id: s.name for s in db.execute(select(DimState).where(DimState.is_active.is_(True))
                                               .order_by(DimState.name)).scalars()}
    marital = {m.id: m.label for m in db.execute(select(DimMaritalStatus).where(DimMaritalStatus.is_active.is_(True))
                                                 .order_by(DimMaritalStatus.sort_order)).scalars()}
    return [
        Field("full_name", "Full name", max=255),
        Field("gender", "Gender", max=30),
        Field("date_of_birth", "Date of birth", "date"),
        Field("marital_status_id", "Marital status", "choice", choices=marital),
        Field("phone_country_code", "Country code", max=8, placeholder="+91"),
        Field("phone", "Phone", max=20),
        Field("address_line", "Address", "textarea", max=500),
        Field("city", "City", max=120),
        Field("state_id", "State", "choice", choices=states),
        Field("state_text", "State (if not in the list)", max=120),
        Field("country_id", "Country", "choice", choices=countries),
        Field("pincode", "PIN or postal code", max=12),
    ]


# The customer list's filters (twelfth review, 2026-12-12): what they bought and where they paid from,
# since everyone loaded from the old site is "Not verified yet" until they sign in to the new one.
BUYING = {"access_now": "Has access now", "ending": "Access ends in the next 30 days",
          "lapsed": "Had access, ended, not renewed", "bought": "Bought something",
          "free_only": "Free sign-ups only, never paid", "never": "Never bought or signed up",
          "unfinished": "Started paying, never finished"}
PAID_IN = {"inr": "Rupees (India)", "usd": "Dollars (abroad)"}
# How many paid orders (paid or later refunded, as the list's Paid orders column counts them): review
# 2026-12-13. Free sign-ups (orders that came to nothing) are not paid orders: "Free sign-ups only" finds
# people who joined free and never paid (review, 2026-12-13, third round). "Bought something" and "Never bought" under Buying cover one or more, and none.
PAID_ORDERS = {"1": "More than 1", "5": "More than 5", "10": "More than 10"}


def customer_countries(db: Session) -> list[tuple[int, str, int]]:
    """The countries customers' profiles give, A to Z, each with how many customers: for the Country filter."""
    customer_ids = select(AccountRole.account_id).where(AccountRole.role == "customer", AccountRole.revoked_at.is_(None))
    return [tuple(r) for r in db.execute(
        select(DimCountry.id, DimCountry.name, func.count()).join(Profile, Profile.country_id == DimCountry.id)
        .where(Profile.account_id.in_(customer_ids)).group_by(DimCountry.id, DimCountry.name)
        .order_by(DimCountry.name)).all()]


def _buying_where(buying: str, now: datetime):
    from app.models import Entitlement, Order
    open_access = select(Entitlement.account_id).where(
        Entitlement.status == "active", or_(Entitlement.access_end.is_(None), Entitlement.access_end > now))
    from app.sales import free_order, paid_for
    paid = select(Order.account_id).where(paid_for())
    free = select(Order.account_id).where(free_order())
    if buying == "access_now":
        return Account.id.in_(open_access)
    if buying == "ending":
        return Account.id.in_(select(Entitlement.account_id).where(
            Entitlement.status == "active", Entitlement.access_end > now,
            Entitlement.access_end <= now + timedelta(days=30)))
    if buying == "lapsed":
        return and_(Account.id.in_(select(Entitlement.account_id)), Account.id.not_in(open_access))
    if buying == "bought":  # the other side of "never" (review, 2026-12-12)
        return Account.id.in_(paid)
    if buying == "free_only":
        return and_(Account.id.in_(free), Account.id.not_in(paid))
    if buying == "never":
        return and_(Account.id.not_in(paid), Account.id.not_in(free))
    if buying == "unfinished":
        return and_(Account.id.in_(select(Order.account_id).where(Order.status.not_in(("paid", "refunded")))),
                    Account.id.not_in(paid))
    return None


def customers_query(q: str = "", status: str = "", buying: str = "", paid_in: str = "", now: datetime | None = None,
                    country_id: int | None = None, paid_orders: str = ""):
    from app.models import Order
    from app.sales import paid_for
    customer_ids = select(AccountRole.account_id).where(AccountRole.role == "customer", AccountRole.revoked_at.is_(None))
    stmt = (select(Account, Profile).outerjoin(Profile, Profile.account_id == Account.id)
            .where(Account.id.in_(customer_ids)))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Account.email.like(like), Profile.full_name.like(like), Profile.phone.like(like),
                              Account.phone.like(like)))
    if status:
        stmt = stmt.where(Account.status == status)
    where = _buying_where(buying, now or datetime.utcnow()) if buying in BUYING else None
    if where is not None:
        stmt = stmt.where(where)
    if paid_in in PAID_IN:
        currency = Order.currency == "USD" if paid_in == "usd" else Order.currency != "USD"
        stmt = stmt.where(Account.id.in_(select(Order.account_id).where(paid_for(), currency)))
    if country_id:
        stmt = stmt.where(Profile.country_id == country_id)
    if paid_orders in PAID_ORDERS:
        stmt = stmt.where(Account.id.in_(
            select(Order.account_id).where(paid_for()).group_by(Order.account_id)
            .having(func.count() > int(paid_orders))))
    return stmt.order_by(Account.created_at.desc(), Account.id.desc())


def order_counts(db: Session, ids: list[int]) -> dict[int, int]:
    """Paid orders per customer (paid or later refunded; free sign-ups not counted)."""
    from app.sales import paid_for
    return dict(db.execute(select(Order.account_id, func.count()).where(
        Order.account_id.in_(ids or [0]), paid_for()).group_by(Order.account_id)).all())


def get_customer(db: Session, account_id: int) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise LookupError("customer")
    return account


def create_customer(db: Session, actor: Account, email: str, full_name: str | None, phone: str | None) -> Account:
    email = (email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValidationError("Enter a valid email address.")
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is not None:
        raise ValidationError("An account with that email already exists. Search for it instead.")
    account = Account(email=email, status="active", created_at=datetime.utcnow())
    db.add(account)
    db.flush()
    db.add(AccountRole(account_id=account.id, role="customer", granted_by=actor.id))
    db.add(Profile(account_id=account.id, full_name=(full_name or "").strip()[:255] or None,
                   phone=(phone or "").strip()[:20] or None))
    audit(db, actor, "customer.create", "account", account.id, after={"email": email})
    db.commit()
    return account


def customer_detail(db: Session, account: Account, tab: str) -> dict:
    from app import sales
    data = {"account": account, "profile": db.get(Profile, account.id) or Profile(account_id=account.id),
            "roles": list(db.execute(select(AccountRole).where(AccountRole.account_id == account.id)).scalars())}
    data["interests"] = [tuple(r) for r in db.execute(
        select(AccountInterest, DimCategory).join(DimCategory, DimCategory.id == AccountInterest.category_id)
        .where(AccountInterest.account_id == account.id)).all()]
    data["learner"] = db.execute(select(LearnerProfile).where(LearnerProfile.account_id == account.id)).scalars().first()
    data["counts"] = {
        "orders": db.execute(select(func.count()).select_from(Order).where(Order.account_id == account.id)).scalar_one(),
        "access": db.execute(select(func.count()).select_from(Entitlement)
                             .where(Entitlement.account_id == account.id)).scalar_one(),
        "reviews": db.execute(select(func.count()).select_from(RatingReview)
                              .where(RatingReview.account_id == account.id)).scalar_one(),
    }
    if tab == "orders":
        data["orders"] = [tuple(r) for r in db.execute(sales.orders_query(account_id=account.id)).all()]
    if tab == "access":
        data["access"] = [tuple(r) for r in db.execute(sales.access_query(account_id=account.id)).all()]
    if tab == "activity":
        data["reviews"] = [tuple(r) for r in db.execute(
            select(RatingReview, Item).join(Item, Item.id == RatingReview.item_id)
            .where(RatingReview.account_id == account.id).order_by(RatingReview.created_at.desc())).all()]
        data["feedback"] = list(db.execute(select(Feedback).where(Feedback.account_id == account.id)
                                           .order_by(Feedback.created_at.desc())).scalars())
        from app.community import certificates_query
        data["certificates"] = [tuple(r) for r in db.execute(certificates_query(account_id=account.id)).all()]
    if tab == "signins":
        data["signins"] = list(db.execute(select(LoginAttempt).where(LoginAttempt.account_id == account.id)
                                          .order_by(LoginAttempt.created_at.desc()).limit(50)).scalars())
    return data


def save_customer_profile(db: Session, actor: Account, account: Account, data: dict) -> None:
    from app.forms import apply
    profile = db.get(Profile, account.id)
    if profile is None:
        profile = Profile(account_id=account.id)
        db.add(profile)
    changed = apply(profile, data)
    profile.updated_at = datetime.utcnow()
    if changed:
        audit(db, actor, "customer.update_profile", "account", account.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()


ACCOUNT_ACTIONS = {
    "verify": ("Mark the email as verified", "pending", "active"),
    "suspend": ("Suspend the account", "active", "suspended"),
    "reactivate": ("Reactivate the account", "suspended", "active"),
    "close": ("Close the account", None, "closed"),
}


def account_action(db: Session, actor: Account, account: Account, action: str, reason: str) -> None:
    if action not in ACCOUNT_ACTIONS:
        raise ValidationError("Unknown action.")
    if not (reason or "").strip():
        raise ValidationError("Say why, for the record.")
    _, needs, to = ACCOUNT_ACTIONS[action]
    if needs and account.status != needs:
        raise ValidationError("That can't be done to an account in this state.")
    if account.id == actor.id:
        raise ValidationError("You can't change your own account here.")
    before = account.status
    account.status = to
    if action == "verify":
        account.email_verified_at = datetime.utcnow()
    audit(db, actor, f"customer.{action}", "account", account.id, before={"status": before},
          after={"status": to, "reason": reason.strip()[:200]})
    db.commit()


def change_email(db: Session, actor: Account, account: Account, email: str, reason: str) -> None:
    email = (email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValidationError("Enter a valid email address.")
    if not (reason or "").strip():
        raise ValidationError("Say why the email is changing, for the record.")
    if db.execute(select(Account.id).where(Account.email == email, Account.id != account.id)).first():
        raise ValidationError("Another account already uses that email.")
    before = account.email
    account.email, account.email_verified_at = email, None
    audit(db, actor, "customer.change_email", "account", account.id, before={"email": before},
          after={"email": email, "reason": reason.strip()[:200]})
    db.commit()
