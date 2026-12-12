"""Settings: the reference lists, who can sign in and with which policies, and the activity log.

Reference lists are never deleted from here, because content, people and orders point at them.
A value that is no longer wanted is made inactive: it stays on existing records and can't be chosen
for new ones. Codes can't be changed once a value exists, because code and imports use them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import perms
from app.content import ValidationError
from app.forms import Field
from app.models import (
    Account, AccountRole, AdminAction, ContentChange, DeductionHead, DimAttributeKey, DimCategory,
    DimClassArea,
    DimCountry, DimLanguage, DimMaritalStatus, DimRole, DimSectionType, DimState, DimTrackType, Item,
    LoginAttempt, Permission, Policy, PolicyAssignment, PolicyPermission, Publication,
)
from app.web import audit


@dataclass
class RefList:
    name: str
    title: str
    model: type
    fields: list[Field]
    label_attr: str = "label"
    code_attr: str | None = "code"
    help: str = ""
    order_by: tuple = ()


def _parents(db: Session, model) -> dict:
    return {r.id: r.label for r in db.execute(select(model).order_by(model.label)).scalars()}


def ref_lists(db: Session | None = None) -> dict[str, RefList]:
    cats = _parents(db, DimCategory) if db else {}
    countries = ({c.id: c.name for c in db.execute(select(DimCountry).order_by(DimCountry.name)).scalars()}
                 if db else {})
    domains = {"dance": "Dance", "music": "Music", "product": "Products", "theme": "Themes"}
    if db:
        for a in db.execute(select(DimClassArea).order_by(DimClassArea.sort_order)).scalars():
            domains.setdefault(a.category_domain, a.short_label)
    active = Field("is_active", "Can be chosen", "bool")
    order = Field("sort_order", "Order in lists", "int", min=0, max=9999)
    return {
        "categories": RefList("categories", "Categories and dance forms", DimCategory, [
            Field("code", "Code", required=True, max=60, help="Lower case, for example dance-kathak. Can't be changed later."),
            Field("label", "Name", required=True, max=120),
            Field("domain", "Used for", "choice", required=True,
                  choices=domains),
            Field("parent_id", "Inside", "choice", choices=cats),
            Field("description", "Description", "textarea", max=500), order, active],
            help="Beyond Dance topics, product categories and themes. A class section's "
                 "categories are the ones used for its kind. Art forms are easier to manage under "
                 "Dance > Art forms, with their pages; programmes are under Dance > Programmes; music "
                 "categories under Music > Categories, with their web addresses and search-engine text.",
            order_by=(DimCategory.domain, DimCategory.sort_order, DimCategory.label)),
        "class-sections": RefList("class-sections", "Class sections", DimClassArea, [
            Field("code", "Code", required=True, max=40,
                  help="Lower case, for example yoga. It is part of the page address. Can't be changed later."),
            Field("label", "Name in the sidebar", required=True, max=80, placeholder="Yoga classes"),
            Field("short_label", "Short name", required=True, max=40, placeholder="Yoga"),
            Field("category_domain", "Kind of category its classes use", required=True, max=30, placeholder="yoga",
                  help="Lower case. dance, music and culture exist already. A new word starts a new kind: add "
                       "its categories under Categories and dance forms, choosing it as 'Used for'."),
            Field("category_label", "What a category is called", required=True, max=40, placeholder="Yoga style"),
            Field("item_noun", "What one of its things is called", required=True, max=40, placeholder="class",
                  help="Lower case: class for Dance, series for Beyond Dance. Shown as \"Add a ...\"."),
            Field("item_noun_plural", "What several are called", required=True, max=40, placeholder="classes",
                  help="Lower case: classes, series. Shown in the sidebar and on Home."),
            Field("audio_download_after_days", "Days after buying before practice audio can be downloaded", "int",
                  required=True, placeholder="14",
                  help="The usual rule for this section's classes. A class can have its own on its Audio tab."),
            order, active],
            help="The sections of classes in the sidebar: Dance classes, Music classes and so on. A new one "
                 "appears in the sidebar, in Free and in the class form at once. Workshops are a separate list.",
            order_by=(DimClassArea.sort_order, DimClassArea.label)),
        "languages": RefList("languages", "Languages", DimLanguage, [
            Field("code", "Code", required=True, max=10, help="A language tag, for example en, ml, hi."),
            Field("label", "Name", required=True, max=120), order, active],
            order_by=(DimLanguage.sort_order, DimLanguage.label)),
        "contributor-roles": RefList("contributor-roles", "Credit roles", DimRole, [
            Field("code", "Code", required=True, max=60), Field("label", "Name", required=True, max=120), order, active],
            help="How a person is credited: primary guru, co-teacher, artist and so on. "
                 "The class checklist looks for the code 'primary'.",
            order_by=(DimRole.sort_order, DimRole.label)),
        # Articles are two fixed kinds, Latest updates and Media coverage, each with its own list (review,
        # 2026-12-13), so their types are not a list to change here; the newspapers are.
        "publications": RefList("publications", "Newspapers and channels", Publication, [
            Field("name", "Name", required=True, max=160), active],
            label_attr="name", code_attr=None, order_by=(Publication.name,),
            help="Where media coverage appeared. Picked from this list on Media coverage; a new one can also "
                 "be typed in there. Hiding one keeps it on the coverage that has it."),
        "track-types": RefList("track-types", "Music track types", DimTrackType, [
            Field("code", "Code", required=True, max=60), Field("label", "Name", required=True, max=120), order, active],
            order_by=(DimTrackType.sort_order, DimTrackType.label)),
        "section-types": RefList("section-types", "Text section types", DimSectionType, [
            Field("code", "Code", required=True, max=60), Field("label", "Name", required=True, max=120), order, active],
            help="Kinds of text on a page. The code 'description' is the main description.",
            order_by=(DimSectionType.sort_order, DimSectionType.label)),
        "attribute-keys": RefList("attribute-keys", "Extra fields", DimAttributeKey, [
            Field("code", "Code", required=True, max=60),
            Field("value_type", "Kind of value", "choice", required=True,
                  choices={"string": "Text", "number": "Number", "boolean": "Yes or no", "date": "Date"}),
            Field("is_filterable", "Visitors can filter by it", "bool"),
            Field("description", "Description", "textarea", max=500), active],
            label_attr="code", order_by=(DimAttributeKey.code,)),
        "countries": RefList("countries", "Countries", DimCountry, [
            Field("alpha_2", "Two-letter code", required=True, max=2, help="ISO code, for example IN."),
            Field("alpha_3", "Three-letter code", max=3), Field("name", "Name", required=True, max=120),
            Field("dial_code", "Phone code", max=8, placeholder="+91"), active],
            label_attr="name", code_attr="alpha_2", order_by=(DimCountry.name,)),
        "states": RefList("states", "States", DimState, [
            Field("name", "Name", required=True, max=120),
            Field("country_id", "Country", "choice", choices=countries), active],
            label_attr="name", code_attr=None, order_by=(DimState.name,),
            help="The old data had no country for states (open question 4). Set it here."),
        "marital-status": RefList("marital-status", "Marital status", DimMaritalStatus, [
            Field("code", "Code", required=True, max=60), Field("label", "Name", required=True, max=120), order, active],
            order_by=(DimMaritalStatus.sort_order, DimMaritalStatus.label)),
        "deduction-heads": RefList("deduction-heads", "Revenue deduction heads", DeductionHead, [
            Field("code", "Code", required=True, max=40), Field("title", "Name", required=True, max=120),
            Field("stage", "How it is taken", "choice", required=True,
                  choices={"off_the_top": "Taken off the top", "share": "A share of what is left",
                           "from_share": "Taken from a share (for example TDS)"}),
            Field("is_payee_line", "Paid to a guru or artist", "bool"), order, active],
            label_attr="title", order_by=(DeductionHead.sort_order, DeductionHead.title),
            help="Changing these changes how future sales are split. Needs the revenue permission."),
    }


def list_counts(db: Session) -> dict[str, int]:
    return {name: db.execute(select(func.count()).select_from(spec.model)).scalar_one()
            for name, spec in ref_lists().items()}


def save_ref(db: Session, actor: Account, spec: RefList, row, data: dict):
    if spec.model is DimClassArea:
        for key in ("item_noun", "item_noun_plural"):
            if data.get(key):
                data[key] = data[key].strip().lower()
        for key, what in (("code", "The code"), ("category_domain", "The kind of category")):
            if data.get(key):
                data[key] = data[key].strip().lower()
                if not re.fullmatch(r"[a-z][a-z0-9-]*", data[key]):
                    raise ValidationError(f"{what} is one lower-case word, for example yoga.")
    if spec.code_attr and spec.code_attr in data:
        code = data[spec.code_attr]
        if spec.code_attr != "alpha_2":
            code = code.strip().lower()
        else:
            code = code.strip().upper()
        data[spec.code_attr] = code
        if row is not None and getattr(row, spec.code_attr) != code:
            raise ValidationError("The code can't be changed once it exists. Add a new value instead.")
        clash = db.execute(select(spec.model).where(getattr(spec.model, spec.code_attr) == code)).scalars().first()
        if clash is not None and (row is None or clash.id != row.id):
            raise ValidationError("That code is already used.")
    if "parent_id" in data and row is not None and data["parent_id"] == row.id:
        raise ValidationError("A value can't be inside itself.")
    creating = row is None
    if creating:
        row = spec.model()
        db.add(row)
    before = {k: getattr(row, k, None) for k in data} if not creating else None
    for key, value in data.items():
        setattr(row, key, 0 if key == "sort_order" and value is None else value)
    db.flush()
    audit(db, actor, f"list.{'add' if creating else 'update'}", spec.name, row.id, before=before, after=data)
    db.commit()
    return row


# ---------- admins and policies ----------

def admins(db: Session) -> list[dict]:
    rows = db.execute(select(Account, AccountRole.role).join(AccountRole, AccountRole.account_id == Account.id)
                      .where(AccountRole.revoked_at.is_(None), AccountRole.role.in_(("admin", "superadmin")))
                      .order_by(Account.email)).all()
    people: dict[int, dict] = {}
    for account, role in rows:
        entry = people.setdefault(account.id, {"account": account, "superadmin": False})
        entry["superadmin"] = entry["superadmin"] or role == "superadmin"
    names = policy_names_for(db, list(people))
    for account_id, entry in people.items():
        entry["policies"] = names.get(account_id, [])
    return sorted(people.values(), key=lambda e: e["account"].email)


def policy_names_for(db: Session, account_ids: list[int]) -> dict[int, list[str]]:
    now = datetime.utcnow()
    result: dict[int, list[str]] = {}
    for account_id, name in db.execute(
            select(PolicyAssignment.account_id, Policy.name).join(Policy, Policy.id == PolicyAssignment.policy_id)
            .where(PolicyAssignment.account_id.in_(account_ids or [0]), PolicyAssignment.revoked_at.is_(None),
                   (PolicyAssignment.expires_at.is_(None)) | (PolicyAssignment.expires_at > now))):
        result.setdefault(account_id, []).append(name)
    return result


def policies(db: Session) -> list[tuple[Policy, list[str]]]:
    result = []
    for policy in db.execute(select(Policy).where(Policy.actor_role == "admin").order_by(Policy.name)).scalars():
        codes = list(db.execute(select(Permission.code).join(PolicyPermission, PolicyPermission.permission_id == Permission.id)
                                .where(PolicyPermission.policy_id == policy.id).order_by(Permission.code)).scalars())
        result.append((policy, codes))
    return result


def assignments(db: Session, account_id: int) -> list[tuple[PolicyAssignment, Policy, Account | None]]:
    return [tuple(r) for r in db.execute(
        select(PolicyAssignment, Policy, Account).join(Policy, Policy.id == PolicyAssignment.policy_id)
        .outerjoin(Account, Account.id == PolicyAssignment.granted_by)
        .where(PolicyAssignment.account_id == account_id)
        .order_by(PolicyAssignment.revoked_at.is_not(None), PolicyAssignment.granted_at.desc())).all()]


def give_policy(db: Session, actor: Account, account: Account, policy_id: int | None, expires: datetime | None,
                reason: str | None) -> None:
    policy = db.get(Policy, policy_id) if policy_id else None
    if policy is None or policy.actor_role != "admin":
        raise ValidationError("Choose a policy from the list.")
    if not (reason or "").strip():
        raise ValidationError("Say why, for the record.")
    if expires is not None and expires <= datetime.utcnow():
        raise ValidationError("The end date must be in the future.")
    if policy.id in perms.active_policy_ids(db, account.id):
        raise ValidationError("They already have that policy.")
    db.add(PolicyAssignment(account_id=account.id, policy_id=policy.id, scope="all", granted_by=actor.id,
                            granted_at=datetime.utcnow(), expires_at=expires, reason=reason.strip()[:255]))
    audit(db, actor, "policy.give", "account", account.id, after={"policy": policy.name, "expires": expires,
                                                                   "reason": reason.strip()[:200]})
    db.commit()


def take_policy(db: Session, actor: Account, account: Account, assignment_id: int) -> None:
    assignment = db.get(PolicyAssignment, assignment_id)
    if assignment is None or assignment.account_id != account.id or assignment.revoked_at is not None:
        raise ValidationError("That policy is not active for this person.")
    assignment.revoked_at, assignment.revoked_by = datetime.utcnow(), actor.id
    audit(db, actor, "policy.take", "account", account.id, before={"policy_id": assignment.policy_id})
    db.commit()


def set_superadmin(db: Session, actor: Account, account: Account, make: bool) -> None:
    if account.id == actor.id:
        raise ValidationError("You can't change your own role.")
    existing = db.get(AccountRole, (account.id, "superadmin"))
    if make:
        if existing is None:
            db.add(AccountRole(account_id=account.id, role="superadmin", granted_by=actor.id))
        else:
            existing.revoked_at, existing.granted_by = None, actor.id
        admin_role = db.get(AccountRole, (account.id, "admin"))
        if admin_role is None:
            db.add(AccountRole(account_id=account.id, role="admin", granted_by=actor.id))
        else:
            admin_role.revoked_at = None
    else:
        remaining = db.execute(select(func.count()).select_from(AccountRole).where(
            AccountRole.role == "superadmin", AccountRole.revoked_at.is_(None))).scalar_one()
        if remaining <= 1:
            raise ValidationError("There must always be at least one superadmin.")
        if existing is not None:
            existing.revoked_at = datetime.utcnow()
        admin_role = db.get(AccountRole, (account.id, "admin"))
        if admin_role is None:
            db.add(AccountRole(account_id=account.id, role="admin", granted_by=actor.id))
        else:
            admin_role.revoked_at = None
    audit(db, actor, "admin.superadmin_on" if make else "admin.superadmin_off", "account", account.id)
    db.commit()


def add_admin(db: Session, actor: Account, email: str) -> Account:
    email = (email or "").strip().lower()
    if "@" not in email:
        raise ValidationError("Please enter a valid email address.")
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None:
        account = Account(email=email, status="active", created_at=datetime.utcnow())
        db.add(account)
        db.flush()
    else:
        account.status = "active"
    existing = db.get(AccountRole, (account.id, "admin"))
    if existing is None:
        db.add(AccountRole(account_id=account.id, role="admin", granted_by=actor.id))
    else:
        existing.revoked_at = None
    audit(db, actor, "admin.add", "account", account.id, after={"email": email, "role": "admin"})
    db.commit()
    return account


def remove_admin(db: Session, actor: Account, account_id: int) -> None:
    if account_id == actor.id:
        raise ValidationError("You cannot remove your own access.")
    roles = list(db.execute(select(AccountRole).where(
        AccountRole.account_id == account_id, AccountRole.revoked_at.is_(None),
        AccountRole.role.in_(("admin", "superadmin")))).scalars())
    if not roles:
        raise ValidationError("That person is not an admin.")
    if any(r.role == "superadmin" for r in roles):
        remaining = db.execute(select(func.count()).select_from(AccountRole).where(
            AccountRole.role == "superadmin", AccountRole.revoked_at.is_(None))).scalar_one()
        if remaining <= 1:
            raise ValidationError("There must always be at least one superadmin.")
    db.execute(update(AccountRole).where(AccountRole.account_id == account_id, AccountRole.revoked_at.is_(None),
                                         AccountRole.role.in_(("admin", "superadmin")))
               .values(revoked_at=datetime.utcnow()))
    now = datetime.utcnow()
    db.execute(update(PolicyAssignment).where(PolicyAssignment.account_id == account_id,
                                              PolicyAssignment.revoked_at.is_(None))
               .values(revoked_at=now, revoked_by=actor.id))
    audit(db, actor, "admin.remove", "account", account_id)
    db.commit()


# ---------- activity ----------

def activity_query(actor_id: int | None = None, action: str = ""):
    stmt = select(AdminAction, Account).join(Account, Account.id == AdminAction.actor_id)
    if actor_id:
        stmt = stmt.where(AdminAction.actor_id == actor_id)
    if action:
        stmt = stmt.where(AdminAction.action.like(f"{action}%"))
    return stmt.order_by(AdminAction.created_at.desc(), AdminAction.id.desc())


def content_activity_query(actor_id: int | None = None):
    stmt = (select(ContentChange, Item, Account).join(Item, Item.id == ContentChange.item_id)
            .join(Account, Account.id == ContentChange.actor_account_id))
    if actor_id:
        stmt = stmt.where(ContentChange.actor_account_id == actor_id)
    return stmt.order_by(ContentChange.created_at.desc(), ContentChange.id.desc())


def signins_query(outcome: str = ""):
    stmt = select(LoginAttempt)
    if outcome:
        stmt = stmt.where(LoginAttempt.outcome == outcome)
    return stmt.order_by(LoginAttempt.created_at.desc(), LoginAttempt.id.desc())


def action_prefixes(db: Session) -> list[str]:
    actions = db.execute(select(AdminAction.action).distinct()).scalars()
    return sorted({a.split(".")[0] for a in actions})
