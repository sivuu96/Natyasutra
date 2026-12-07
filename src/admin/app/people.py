"""Gurus, artists and producers (contributors), and customers.

Contributors:
- Profile, biography sections, social links, the dance forms each teaches, and bank accounts.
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
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import richtext
from app.content import ValidationError
from app.forms import Field
from app.models import (
    Account, AccountInterest, AccountRole, BankAccount, CertificateDownload, Contributor, ContributorCategory,
    ContributorDescription, ContributorLink, ContributorProfile, ContributorSocialLink, DimCategory, DimCountry,
    DimMaritalStatus, DimState, Entitlement, Feedback, Item, ItemContributor, LearnerProfile, LoginAttempt, Order,
    Profile, RatingReview,
)
from app.security import decrypt_account_number, encrypt_account_number
from app.web import audit

CONTRIBUTOR_TYPES = {"guru": "Guru", "artist": "Artist", "producer": "Producer"}
SOCIAL_TYPES = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook", "x": "X (Twitter)",
                "linkedin": "LinkedIn", "website": "Website", "other": "Other"}


# ---------- contributors ----------

def contributor_fields() -> list[Field]:
    return [
        Field("display_name", "Name as shown on the site", required=True, max=255),
        Field("contributor_type", "What they are", "choice", required=True, choices=CONTRIBUTOR_TYPES),
        Field("status", "Status", "choice", required=True, choices={"active": "Active", "inactive": "Inactive"},
              help="Inactive people can't be chosen for new classes."),
    ]


def profile_fields() -> list[Field]:
    return [
        Field("short_bio", "Short biography (shown on the site)", "textarea", max=500),
        Field("website", "Website", "url", max=500),
        Field("profile_image_key", "Profile picture (link or storage key)", max=500),
        Field("banner_image_key", "Banner picture (link or storage key)", max=500),
        Field("email", "Email (private)", "email", max=255),
        Field("mobile", "Mobile (private)", max=20),
        Field("whatsapp", "WhatsApp (private)", max=20),
        Field("address", "Address (private)", "textarea", max=500),
        Field("meta_title", "Title for search engines", max=255),
        Field("meta_description", "Description for search engines", "textarea", max=500),
        Field("share_image_key", "Share picture (link or storage key)", max=500),
    ]


def contributors_query(q: str = "", ctype: str = "", status: str = "", category_id: int | None = None):
    stmt = select(Contributor)
    if q.strip():
        stmt = stmt.where(Contributor.display_name.like(f"%{q.strip()}%"))
    if ctype in CONTRIBUTOR_TYPES:
        stmt = stmt.where(Contributor.contributor_type == ctype)
    if status in ("active", "inactive"):
        stmt = stmt.where(Contributor.status == status)
    if category_id:
        stmt = stmt.where(Contributor.id.in_(select(ContributorCategory.contributor_id)
                                             .where(ContributorCategory.category_id == category_id)))
    return stmt.order_by(Contributor.display_name)


def credit_counts(db: Session, ids: list[int]) -> dict[int, int]:
    return dict(db.execute(select(ItemContributor.contributor_id, func.count(func.distinct(ItemContributor.item_id)))
                           .where(ItemContributor.contributor_id.in_(ids or [0]))
                           .group_by(ItemContributor.contributor_id)).all())


def forms_for(db: Session, ids: list[int]) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    for cid, label in db.execute(select(ContributorCategory.contributor_id, DimCategory.label)
                                 .join(DimCategory, DimCategory.id == ContributorCategory.category_id)
                                 .where(ContributorCategory.contributor_id.in_(ids or [0]),
                                        ContributorCategory.is_active.is_(True))):
        result.setdefault(cid, []).append(label)
    return result


def get_contributor(db: Session, contributor_id: int) -> Contributor:
    person = db.get(Contributor, contributor_id)
    if person is None:
        raise LookupError("person")
    return person


def create_contributor(db: Session, actor: Account, data: dict) -> Contributor:
    duplicate = db.execute(select(Contributor).where(Contributor.display_name == data["display_name"],
                                                     Contributor.contributor_type == data["contributor_type"])).first()
    if duplicate:
        raise ValidationError("Someone with that name and type already exists. Open them from the list instead.")
    person = Contributor(display_name=data["display_name"], contributor_type=data["contributor_type"],
                         status=data.get("status") or "active", created_at=datetime.utcnow())
    db.add(person)
    db.flush()
    audit(db, actor, "contributor.create", "contributor", person.id, after=data)
    db.commit()
    return person


def profile_of(db: Session, contributor_id: int) -> ContributorProfile:
    profile = db.get(ContributorProfile, contributor_id)
    if profile is None:
        profile = ContributorProfile(contributor_id=contributor_id)
    return profile


def contributor_detail(db: Session, person: Contributor) -> dict:
    from app import items
    credited = [tuple(r) for r in db.execute(
        select(Item, func.min(ItemContributor.role_id)).join(ItemContributor, ItemContributor.item_id == Item.id)
        .where(ItemContributor.contributor_id == person.id, Item.deleted_at.is_(None))
        .group_by(Item.id).order_by(Item.title)).all()]
    return {
        "person": person,
        "profile": profile_of(db, person.id),
        "descriptions": list(db.execute(select(ContributorDescription).where(
            ContributorDescription.contributor_id == person.id).order_by(ContributorDescription.id)).scalars()),
        "links": list(db.execute(select(ContributorSocialLink).where(
            ContributorSocialLink.contributor_id == person.id).order_by(ContributorSocialLink.id)).scalars()),
        "forms": [tuple(r) for r in db.execute(
            select(ContributorCategory, DimCategory).join(DimCategory, DimCategory.id == ContributorCategory.category_id)
            .where(ContributorCategory.contributor_id == person.id).order_by(DimCategory.label)).all()],
        "credited": credited,
        "credited_urls": items.item_urls(db, [c[0] for c in credited]),
        "banks": list(db.execute(select(BankAccount).where(BankAccount.contributor_id == person.id)
                                 .order_by(BankAccount.is_active.desc(), BankAccount.id.desc())).scalars()),
        "logins": [tuple(r) for r in db.execute(
            select(ContributorLink, Account).join(Account, Account.id == ContributorLink.account_id)
            .where(ContributorLink.contributor_id == person.id)).all()],
    }


def save_contributor(db: Session, actor: Account, person: Contributor, details: dict, profile_data: dict) -> None:
    from app.forms import apply
    changed = apply(person, details)
    profile = profile_of(db, person.id)
    if profile not in db:
        db.add(profile)
    changed.update(apply(profile, profile_data))
    profile.updated_at = datetime.utcnow()
    if changed:
        audit(db, actor, "contributor.update", "contributor", person.id,
              before={k: v[0] for k, v in changed.items()}, after={k: v[1] for k, v in changed.items()})
    db.commit()


def add_description(db: Session, actor: Account, person: Contributor, title: str | None, text_value: str) -> None:
    from app.items import html_from_text
    if richtext.is_empty(text_value):
        raise ValidationError("Write the biography text.")
    db.add(ContributorDescription(contributor_id=person.id, title=(title or "").strip()[:255] or None,
                                  html_text=html_from_text(text_value), is_active=True))
    audit(db, actor, "contributor.add_biography", "contributor", person.id, after={"title": title})
    db.commit()


def update_description(db: Session, actor: Account, person: Contributor, desc_id: int, title: str | None,
                       text_value: str, active: bool) -> None:
    from app.items import html_from_text
    desc = db.get(ContributorDescription, desc_id)
    if desc is None or desc.contributor_id != person.id:
        raise ValidationError("That biography section is not on this person.")
    if richtext.is_empty(text_value):
        raise ValidationError("Write the biography text, or hide the section instead.")
    desc.title, desc.html_text, desc.is_active = (title or "").strip()[:255] or None, html_from_text(text_value), active
    audit(db, actor, "contributor.update_biography", "contributor", person.id, after={"section": desc_id})
    db.commit()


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


def add_form(db: Session, actor: Account, person: Contributor, category_id: int | None, video_url: str | None) -> None:
    category = db.get(DimCategory, category_id) if category_id else None
    if category is None:
        raise ValidationError("Choose a dance form.")
    if db.get(ContributorCategory, (person.id, category.id)) is not None:
        raise ValidationError("That dance form is already listed.")
    if video_url and not video_url.startswith("https://"):
        raise ValidationError("The video link must start with https://.")
    db.add(ContributorCategory(contributor_id=person.id, category_id=category.id,
                               profile_video_url=(video_url or None), is_active=True))
    audit(db, actor, "contributor.add_dance_form", "contributor", person.id, after={"dance_form": category.label})
    db.commit()


def remove_form(db: Session, actor: Account, person: Contributor, category_id: int) -> None:
    link = db.get(ContributorCategory, (person.id, category_id))
    if link is None:
        raise ValidationError("That dance form is not listed.")
    db.delete(link)
    audit(db, actor, "contributor.remove_dance_form", "contributor", person.id, before={"category_id": category_id})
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


def customers_query(q: str = "", status: str = ""):
    customer_ids = select(AccountRole.account_id).where(AccountRole.role == "customer", AccountRole.revoked_at.is_(None))
    stmt = (select(Account, Profile).outerjoin(Profile, Profile.account_id == Account.id)
            .where(Account.id.in_(customer_ids)))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Account.email.like(like), Profile.full_name.like(like), Profile.phone.like(like),
                              Account.phone.like(like)))
    if status:
        stmt = stmt.where(Account.status == status)
    return stmt.order_by(Account.created_at.desc(), Account.id.desc())


def order_counts(db: Session, ids: list[int]) -> dict[int, int]:
    return dict(db.execute(select(Order.account_id, func.count()).where(
        Order.account_id.in_(ids or [0]), Order.status.in_(("paid", "refunded"))).group_by(Order.account_id)).all())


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
        data["certificates"] = list(db.execute(select(CertificateDownload).where(
            CertificateDownload.account_id == account.id).order_by(CertificateDownload.downloaded_at.desc())).scalars())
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
