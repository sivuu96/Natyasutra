"""Who may see and do what.

The permissions are defined here and seeded into usr_permissions (006 and 015). Policies bundle
them (usr_policies), and an admin holds policies through usr_policy_assignments.

How an account's permissions are worked out:
- A superadmin has every permission.
- An admin with one or more active policies has exactly the permissions of those policies.
- An admin with no policy can only look: the view permissions (VIEW_ONLY). To change anything they
  need a policy (decided 2026-12-10; before, no policy meant every permission that is not sensitive).

Sensitive permissions (prices, refunds, payouts, bank details, revenue rules, access control, giving
access, a customer's email, marking an order paid) are never had by default, and also need a recent
confirmation: the admin signed in, or re-entered an emailed code, within the
last STEPUP_MINUTES. See web.require().
"""

from __future__ import annotations

from dataclasses import dataclass, field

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
    "customer.email": ("Change a customer's email, or mark it verified by hand", True),
    "bank_details.reveal": ("See a full bank account number", True),
    "bank_details.update": ("Add and change bank details", True),
    # sales
    "transaction.view": ("See orders, payments, discounts and shipments", False),
    "purchase.view": ("See what a customer bought and their access", False),
    "order.update": ("Record paid offline sales, cancel orders, ship products", False),
    "order.mark_paid": ("Mark an order paid, or record a sale given free", True),
    "entitlement.update": ("Give, extend and take away access", True),
    "coupon.manage": ("Create and change discounts and their codes", False),
    "refund.create": ("Refund an order", True),
    # money
    "payout.view": ("See revenue and payouts", False),
    # payments are recorded once made, with no request or approval (review, 2026-12-13); payout.request is gone
    "payout.approve": ("Record payments to gurus and artists", True),
    "revenue.manage": ("Change deduction heads, revenue rates, shares and class exceptions", True),
    # community
    "feedback.view": ("Read reviews and feedback", False),
    "feedback.respond": ("Approve reviews and reply to feedback", False),
    "feedback.hide": ("Reject a review, close feedback", False),
    # insights, site, settings
    "report.view": ("See reports", False),
    "report.export": ("Export reports", False),
    "composer.manage": ("Change page blocks and zones", False),
    "settings.manage": ("Change reference lists", False),
    "audit.view": ("See the activity and sign-in logs", False),
    "policy.manage": ("Give and take away admin access and policies", True),
}

SENSITIVE = {code for code, (_, sensitive) in PERMISSIONS.items() if sensitive}
VIEW_ONLY = {code for code in PERMISSIONS if code.endswith(".view")}
DEFAULT_ADMIN = VIEW_ONLY  # what an admin with no policy has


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


# The sidebar (reorganised 2026-12-07): NatyaSutra is first Dance and Music, so they lead, each with its
# own pages under it (sub-menus, shown while you are in that part, as in Shopify or WordPress).
#
# A class section (dim_class_area) stands in as "@area:<code>": Dance classes sits in Dance, Music classes
# in Music. Any other active section (Beyond Dance, and any added later in Settings > Lists) gets a group
# of its own after Music, so a new section shows here with no code change.
AREA = "@area:"
OTHER_AREAS = "@other-areas"
FREE_AREAS = "@free-areas"  # one "<section> videos" link per active class section, under Free
VIEW = "programme.view"


@dataclass
class NavLink:
    label: str
    path: str
    perm: str | None = None
    children: list["NavLink"] = field(default_factory=list)


# (group, links). A group's title is shown as a heading; "" has none.
NAV: list[tuple[str, list[NavLink]]] = [
    ("", [NavLink("Home", "/")]),
    ("Dance", [
        NavLink("Dance classes", AREA + "dance", VIEW, [
            NavLink("Art forms", "/art-forms", VIEW),
            NavLink("Programmes", "/programmes", VIEW),
        ]),
        NavLink("Workshops", "/workshops", VIEW),
    ]),
    # Music shows once its class section is switched on in Settings > Lists (twelfth review, 2026-12-12:
    # until music classes start, the albums are all free and are under Free).
    ("Music", [
        NavLink("Music classes", AREA + "music", VIEW),
    ]),
    (OTHER_AREAS, []),
    ("People", [  # after the class sections (ninth review, 2026-12-11)
        NavLink("Artists", "/people", VIEW),
        NavLink("Customers", "/customers", "customer.view"),
    ]),
    ("Free", [
        NavLink("Free videos", FREE_AREAS, VIEW),
        NavLink("Music albums", "/free/albums", VIEW, [NavLink("Categories", "/music/categories", VIEW)]),
    ]),
    ("Gallery", [
        NavLink("Photo gallery", "/photo-gallery", VIEW),
        NavLink("Video gallery", "/video-gallery", VIEW),
    ]),
    ("Content", [
        NavLink("Latest updates", "/articles/updates", VIEW),  # articles, as two lists (review, 2026-12-13)
        NavLink("Media coverage", "/articles/media", VIEW),
        NavLink("Pages", "/pages", VIEW),
        NavLink("Products", "/products", VIEW),
        NavLink("Collections and projects", "/collections", VIEW),
    ]),
    ("Sales", [
        NavLink("Orders", "/orders", "transaction.view"),
        NavLink("Access", "/access", "purchase.view"),
        NavLink("Discounts", "/discounts", "transaction.view"),
        NavLink("Shipments", "/shipments", "transaction.view"),
        NavLink("Carts", "/carts", "transaction.view"),
    ]),
    ("Money", [
        NavLink("Revenue", "/revenue", "payout.view"),
        NavLink("Rates", "/revenue/rates", "payout.view"),
        NavLink("Class exceptions", "/revenue/rules", "payout.view"),
        NavLink("Payouts", "/payouts", "payout.view"),
    ]),
    ("Community", [
        NavLink("Reviews", "/reviews", "feedback.view"),
        NavLink("Feedback", "/feedback", "feedback.view"),
        NavLink("Certificates", "/certificates", "customer.view"),
    ]),
    ("Insights", [
        NavLink("Sales summary", "/insights/sales", "report.view"),
        NavLink("Catalogue health", "/insights/catalogue", "report.view"),
        NavLink("Visitors", "/insights/visitors", "report.view"),
    ]),
    ("Site", [
        NavLink("Page layouts", "/site/layouts", VIEW),
        NavLink("Mudras", "/site/mudras", VIEW),
        NavLink("Site SEO", "/site/pages", VIEW),
        NavLink("Page blocks", "/site", VIEW),
    ]),
    ("Settings", [
        NavLink("Lists", "/settings/lists", "settings.manage"),
        NavLink("Admins and policies", "/admins", "policy.manage"),
        NavLink("Activity log", "/activity", "audit.view"),
    ]),
]
# The groups that are always open; the others fold shut unless you are in them (or opened them).
# A class section's own group (Beyond Dance) is one of the main ones too: see main_groups().
MAIN_GROUPS = ("", "Dance", "Music", "People", "Free", "Gallery")


def main_groups(nav: list[tuple[str, list[NavLink]]]) -> set[str]:
    return set(MAIN_GROUPS) | {title for title, links in nav
                               if any(link.path.startswith("/classes/section/") for link in links)}


def class_areas(db: Session) -> list[tuple[str, str, str]]:
    """(code, label, what its things are called: "classes", or "series" in Beyond Dance, short label) of each
    active section."""
    from app.models import DimClassArea
    return [tuple(r) for r in db.execute(
        select(DimClassArea.code, DimClassArea.label, DimClassArea.item_noun_plural, DimClassArea.short_label)
        .where(DimClassArea.is_active.is_(True))
        .order_by(DimClassArea.sort_order, DimClassArea.label)).all()]


def _allowed(link: NavLink, perms: set[str], areas: dict[str, str]) -> NavLink | None:
    if link.perm is not None and link.perm not in perms:
        return None
    path = link.path
    if path.startswith(AREA):
        code = path[len(AREA):]
        if code not in areas:
            return None  # the section is switched off in Settings > Lists
        path = f"/classes/section/{code}"
    children = [c for c in (_allowed(c, perms, areas) for c in link.children) if c is not None]
    return NavLink(link.label, path, link.perm, children)


def visible_nav(perms: set[str], areas: list[tuple] = ()) -> list[tuple[str, list[NavLink]]]:
    """The sidebar this admin sees: only what their policies allow, and only active class sections."""
    by_code = {a[0]: a[1] for a in areas}
    placed = {link.path[len(AREA):] for _, links in NAV for link in links if link.path.startswith(AREA)}
    groups = []
    for title, links in NAV:
        if title == OTHER_AREAS:
            if VIEW in perms:
                groups += [(a[1], [NavLink((a[2] if len(a) > 2 else "classes").capitalize(),
                                           f"/classes/section/{a[0]}", VIEW)])
                           for a in areas if a[0] not in placed]
            continue
        shown = []
        for link in links:
            if link.path == FREE_AREAS:
                if link.perm in perms:
                    shown += [NavLink(f"{a[3] if len(a) > 3 else a[1]} videos", f"/free/{a[0]}", link.perm) for a in areas]
                continue
            allowed = _allowed(link, perms, by_code)
            if allowed is not None:
                shown.append(allowed)
        if shown:
            groups.append((title, shown))
    return groups


def nav_paths(nav: list[tuple[str, list[NavLink]]]) -> set[str]:
    """Every address in the sidebar, sub-menus included."""
    return {p for _, links in nav for link in links for p in [link.path] + [c.path for c in link.children]}
