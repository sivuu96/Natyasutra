"""Who may see and do what.

The permissions are defined here and seeded into usr_permissions (006 and 015). Policies bundle
them (usr_policies), and an admin holds policies through usr_policy_assignments.

How an account's permissions are worked out:
- A superadmin has every permission.
- An admin with one or more active policies has exactly the permissions of those policies.
- An admin with no policy has every permission that is not sensitive. This keeps today's admins
  working as before, and lets a superadmin narrow someone down by giving them a policy.

Sensitive permissions (prices, refunds, payouts, bank details, revenue rules, access control)
also need a recent confirmation: the admin signed in, or re-entered an emailed code, within the
last STEPUP_MINUTES. See web.require().
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import AccountRole, Permission, Policy, PolicyAssignment, PolicyPermission

STEPUP_MINUTES = 10

# code: (plain description, sensitive)
PERMISSIONS: dict[str, tuple[str, bool]] = {
    # catalogue
    "programme.view": ("See classes, music, galleries, products, articles and media", False),
    "programme.update": ("Edit catalogue content", False),
    "programme.publish": ("Make catalogue content live", False),
    "price.view": ("See prices", False),
    "price.update": ("Change prices", True),
    "contributor.update": ("Add and edit gurus and artists", False),
    # people
    "customer.view": ("See customer accounts", False),
    "customer.update": ("Edit customer details and account status", False),
    "password_reset.initiate": ("Start a password reset for a customer", True),
    "bank_details.reveal": ("See a full bank account number", True),
    "bank_details.update": ("Add and change bank details", True),
    # sales
    "transaction.view": ("See orders, payments, coupons and shipments", False),
    "purchase.view": ("See what a customer bought and their access", False),
    "order.update": ("Record offline sales, mark orders paid, cancel orders, ship products", False),
    "entitlement.update": ("Give, extend and take away access", False),
    "coupon.manage": ("Create and change coupons", False),
    "refund.create": ("Refund an order", True),
    # money
    "payout.view": ("See revenue and payouts", False),
    "payout.request": ("Request a payout", False),
    "payout.approve": ("Approve and pay a payout. Not your own", True),
    "revenue.manage": ("Change deduction heads and revenue split rules", True),
    # community
    "feedback.view": ("Read reviews and feedback", False),
    "feedback.respond": ("Approve reviews and reply to feedback", False),
    "feedback.hide": ("Reject or hide a review, close feedback", False),
    # insights, site, settings
    "report.view": ("See reports", False),
    "report.export": ("Export reports", False),
    "composer.manage": ("Change page blocks and zones", False),
    "settings.manage": ("Change reference lists", False),
    "audit.view": ("See the activity and sign-in logs", False),
    "policy.manage": ("Give and take away admin access and policies", True),
}

SENSITIVE = {code for code, (_, sensitive) in PERMISSIONS.items() if sensitive}
DEFAULT_ADMIN = {code for code in PERMISSIONS if code not in SENSITIVE}


def is_superadmin(db: Session, account_id: int) -> bool:
    return db.execute(select(AccountRole.role).where(
        AccountRole.account_id == account_id, AccountRole.revoked_at.is_(None),
        AccountRole.role == "superadmin")).first() is not None


def active_policy_ids(db: Session, account_id: int) -> list[int]:
    now = datetime.utcnow()
    return list(db.execute(select(PolicyAssignment.policy_id).where(
        PolicyAssignment.account_id == account_id, PolicyAssignment.revoked_at.is_(None),
        or_(PolicyAssignment.expires_at.is_(None), PolicyAssignment.expires_at > now))).scalars())


def active_roles(db: Session, account_id: int) -> set[str]:
    return set(db.execute(select(AccountRole.role).where(
        AccountRole.account_id == account_id, AccountRole.revoked_at.is_(None))).scalars())


def effective_permissions(db: Session, account_id: int, superadmin: bool | None = None) -> set[str]:
    if superadmin if superadmin is not None else is_superadmin(db, account_id):
        return set(PERMISSIONS)
    policy_ids = active_policy_ids(db, account_id)
    if not policy_ids:
        return set(DEFAULT_ADMIN)
    codes = db.execute(
        select(Permission.code).join(PolicyPermission, PolicyPermission.permission_id == Permission.id)
        .join(Policy, Policy.id == PolicyPermission.policy_id)
        .where(Policy.id.in_(policy_ids))).scalars()
    return {code for code in codes if code in PERMISSIONS}


# Stands in the sidebar for one entry per class section (Dance classes, Music classes, ...), read from
# dim_class_area, so a section added in Settings > Lists shows here with no code change.
CLASS_SECTIONS = "@class-sections"


def class_areas(db: Session) -> list[tuple[str, str]]:
    from app.models import DimClassArea
    return [tuple(r) for r in db.execute(
        select(DimClassArea.code, DimClassArea.label).where(DimClassArea.is_active.is_(True))
        .order_by(DimClassArea.sort_order, DimClassArea.label)).all()]


# The sidebar. Each entry: (label, path, permission needed to see it).
NAV: list[tuple[str, list[tuple[str, str, str | None]]]] = [
    ("", [("Home", "/", None)]),
    ("Catalogue", [
        (CLASS_SECTIONS, "", "programme.view"),
        ("Workshops", "/workshops", "programme.view"),
        ("Art forms", "/art-forms", "programme.view"),
        ("Programmes", "/programmes", "programme.view"),
        ("Free", "/free", "programme.view"),
        ("Latest", "/latest", "programme.view"),
        ("Music", "/music", "programme.view"),
        ("Galleries", "/galleries", "programme.view"),
        ("Products", "/products", "programme.view"),
        ("Articles and pages", "/articles", "programme.view"),
        ("Collections and projects", "/collections", "programme.view"),
        ("Media library", "/media", "programme.view"),
    ]),
    ("People", [
        ("Gurus and artists", "/people", "programme.view"),
        ("Customers", "/customers", "customer.view"),
    ]),
    ("Sales", [
        ("Orders", "/orders", "transaction.view"),
        ("Access", "/access", "purchase.view"),
        ("Coupons", "/coupons", "transaction.view"),
        ("Shipments", "/shipments", "transaction.view"),
        ("Carts", "/carts", "transaction.view"),
    ]),
    ("Money", [
        ("Revenue", "/revenue", "payout.view"),
        ("Split rules", "/revenue/rules", "payout.view"),
        ("Payouts", "/payouts", "payout.view"),
    ]),
    ("Community", [
        ("Reviews", "/reviews", "feedback.view"),
        ("Feedback", "/feedback", "feedback.view"),
        ("Certificates", "/certificates", "customer.view"),
    ]),
    ("Insights", [
        ("Sales summary", "/insights/sales", "report.view"),
        ("Catalogue health", "/insights/catalogue", "report.view"),
        ("Visitors", "/insights/visitors", "report.view"),
    ]),
    ("Site", [
        ("Page blocks", "/site", "programme.view"),
    ]),
    ("Settings", [
        ("Lists", "/settings/lists", "settings.manage"),
        ("Admins and policies", "/admins", "policy.manage"),
        ("Activity log", "/activity", "audit.view"),
    ]),
]


def visible_nav(perms: set[str], areas: list[tuple[str, str]] = ()) -> list[tuple[str, list[tuple[str, str]]]]:
    groups = []
    for title, entries in NAV:
        shown = []
        for label, path, perm in entries:
            if perm is not None and perm not in perms:
                continue
            if label == CLASS_SECTIONS:
                shown += [(area_label, f"/classes/section/{code}") for code, area_label in areas]
            else:
                shown.append((label, path))
        if shown:
            groups.append((title, shown))
    return groups
