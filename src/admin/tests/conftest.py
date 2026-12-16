"""Test setup: an in-memory SQLite database, so no MySQL server is needed to run the tests.

The app code uses only SQLAlchemy and generic column types, so the same logic runs on
MySQL in production. The DDL itself is checked separately (db/tests).
"""

import os

# Always the in-memory database, whatever the shell has set: every test starts by dropping and creating
# the tables, so pointed at a real database it would wipe it (2026-12-16: it dropped eight tables of a
# local copy when DATABASE_URL was left set).
os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-for-tests-only")
os.environ.setdefault("APP_ENV", "development")

import pytest  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import mailer, perms  # noqa: E402
from app.db import engine  # noqa: E402
from app.models import Account, AccountRole, Base, Item  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    mailer._outbox.clear()
    yield


@pytest.fixture
def db():
    with Session(engine, expire_on_commit=False) as session:
        yield session


def make_account(db: Session, email: str, role: str | None, status: str = "active",
                 policy: str | None = "staff") -> Account:
    """An account. An admin gets the test policy "staff" (every permission that is not sensitive) unless
    policy=None: an admin with no policy can only look (perms.py)."""
    account = Account(email=email, status=status)
    db.add(account)
    db.flush()
    if role:
        db.add(AccountRole(account_id=account.id, role=role))
    if role == "admin" and policy:
        give_policy(db, account, policy, [c for c in perms.PERMISSIONS if c not in perms.SENSITIVE])
    db.commit()
    return account


def give_policy(db: Session, account: Account, code: str, permission_codes: list[str]) -> None:
    """Give the account a policy with these permissions (made if it doesn't exist)."""
    from app.models import Permission, Policy, PolicyAssignment, PolicyPermission
    policy = db.query(Policy).filter_by(code=code).one_or_none()
    if policy is None:
        policy = Policy(code=code, name=code.replace("_", " ").capitalize(), actor_role="admin", max_scope="all")
        db.add(policy)
        db.flush()
    for permission_code in permission_codes:
        permission = db.query(Permission).filter_by(code=permission_code).one_or_none()
        if permission is None:
            resource, action = permission_code.split(".")
            permission = Permission(code=permission_code, resource=resource, action=action,
                                    is_sensitive=permission_code in perms.SENSITIVE)
            db.add(permission)
            db.flush()
        if db.get(PolicyPermission, (policy.id, permission.id)) is None:
            db.add(PolicyPermission(policy_id=policy.id, permission_id=permission.id))
    db.add(PolicyAssignment(account_id=account.id, policy_id=policy.id, scope="all", granted_by=account.id))
    db.flush()


def make_item(db: Session, title: str = "Beginners Lessons", status: str = "draft") -> Item:
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status=status,
                visibility="hidden")
    db.add(item)
    db.commit()
    return item


def seed_reference(db: Session) -> dict:
    """Reference rows every class and article needs. Returns the ids the tests use."""
    from app.models import (
        Contributor, DimArticleType, DimCategory, DimLevel, DimRole, DimSectionType,
    )
    primary = DimRole(code="primary", label="Primary guru")
    co = DimRole(code="co_teacher", label="Co-teacher")
    description = DimSectionType(code="description", label="Description")
    latest = DimArticleType(code="latest_update", label="Latest Updates")
    media = DimArticleType(code="media", label="Media")
    level = DimLevel(code="beginner", label="Beginner")
    kathak = DimCategory(code="dance-kathak", domain="dance", label="Kathak")
    guru = Contributor(contributor_type="guru", display_name="Guru Test", status="active")
    from app.models import DimClassArea
    dance = DimClassArea(code="dance", label="Dance classes", short_label="Dance", category_domain="dance",
                         category_label="Art form", sort_order=1)
    music = DimClassArea(code="music", label="Music classes", short_label="Music", category_domain="music",
                         category_label="Music style", sort_order=2)
    db.add_all([primary, co, description, latest, media, level, kathak, guru, dance, music])
    db.commit()
    return {"primary": primary.id, "description": description.id, "latest": latest.id,
            "media": media.id, "level": level.id, "kathak": kathak.id, "guru": guru.id,
            "dance": dance.id, "music": music.id}


@pytest.fixture
def refs(db):
    return seed_reference(db)


def make_video(db: Session, title: str, status: str = "published") -> Item:
    from app.models import Media
    item = Item(kind="media", slug=title.lower().replace(" ", "-") + "-" + str(abs(hash(title)) % 10**6),
                title=title, status=status, visibility="public")
    db.add(item)
    db.flush()
    db.add(Media(item_id=item.id, media_type="video", source="vimeo", external_ref="https://player.vimeo.com/video/1"))
    db.commit()
    return item


def make_class(db: Session, actor: Account, title: str = "Kathak Beginners") -> Item:
    from app.models import Collection
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status="draft",
                visibility="hidden", created_by=actor.id)
    db.add(item)
    db.flush()
    db.add(Collection(item_id=item.id, kind="programme"))
    db.commit()
    return item


def make_collection(db: Session, actor: Account, kind: str, title: str) -> Item:
    from app.models import Collection
    item = Item(kind="collection", slug=title.lower().replace(" ", "-"), title=title, status="draft",
                visibility="hidden", created_by=actor.id)
    db.add(item)
    db.flush()
    db.add(Collection(item_id=item.id, kind=kind))
    db.commit()
    return item


@pytest.fixture
def world(db, refs):
    """A small shop: a class with a price and a split rule, an album, a gallery, a project, a product,
    a customer with paid orders, a review, feedback, a coupon, a payout request and page blocks."""
    from datetime import date, datetime, timedelta
    from decimal import Decimal

    from app import revenue, sales
    from app.models import (
        BankAccount, CertificateDownload, Cart, CartItem, CmsBlock, CmsBlockSlot, CmsBlockVariant, CmsCtaStyle,
        CmsLayout, CmsZone, Discount, DiscountCode, DeductionHead, DeliveryAddress, DimLearningState, Feedback, Media, Membership,
        Policy, Product, RatingReview, Shipment, SplitRuleLine, Visit, Visitor,
    )
    from app.pricing import set_price
    boss = make_account(db, "sudheesh@invis.in", "superadmin")
    admin = make_account(db, "anitha@invis.in", "admin")
    customer = make_account(db, "meera@example.org", "customer")

    cls = make_class(db, admin, "Kathak Beginners")
    video = make_video(db, "Lesson 1")
    db.add(Membership(collection_item_id=cls.id, item_id=video.id, display_order=1))
    db.commit()
    set_price(db, cls, boss, {"access": "subscription", "price": "1500", "price_usd": "25",
                              "period_value": "1", "period_unit": "years"})

    album = make_collection(db, admin, "album", "Ragas of the Dawn")
    track = Item(kind="media", slug="track-1", title="Bhairavi", status="published", visibility="public")
    db.add(track)
    db.flush()
    db.add(Media(item_id=track.id, media_type="track", source="external", external_ref="https://files.example/1.mp3"))
    db.add(Membership(collection_item_id=album.id, item_id=track.id, display_order=1))
    db.commit()
    set_price(db, album, boss, {"access": "pay_once", "price": "300"})
    gallery = make_collection(db, admin, "photo_gallery", "Festival 2025")
    project = make_collection(db, admin, "project", "Gita Govindam")

    product = Item(kind="product", slug="planner", title="Dance planner", status="draft", visibility="hidden")
    db.add(product)
    db.flush()
    db.add(Product(item_id=product.id, sku="NS01/2021", weight_g=300))
    db.commit()
    set_price(db, product, boss, {"access": "pay_once", "price": "499"})

    stage = {"gst": ("off_the_top", False), "guru": ("share", True), "admin": ("share", False),
             "tds": ("from_share", False)}
    heads = {}
    for code, (s, payee) in stage.items():
        heads[code] = DeductionHead(code=code, title=code.upper(), stage=s, is_payee_line=payee, sort_order=len(heads))
        db.add(heads[code])
    db.commit()
    # An old site rule (every line given), as the loads make them.
    rule = revenue.create_rule(db, boss, cls.id, None, date(2020, 1, 1), None, kind="full")
    for code, who, percent in (("gst", None, "18"), ("guru", refs["guru"], "60"), ("admin", None, "40"),
                               ("tds", refs["guru"], "10")):
        db.add(SplitRuleLine(rule_id=rule.id, head_id=heads[code].id, contributor_id=who, percent=Decimal(percent),
                             is_active=True))
    db.commit()

    order = sales.record_offline_sale(db, admin, {"email": customer.email, "item_id": cls.id, "price_kind": "fresh",
                                                  "currency": "INR", "amount": None, "reference": "UTR123",
                                                  "free": False})
    product_order = sales.record_offline_sale(db, admin, {"email": customer.email, "item_id": product.id,
                                                          "price_kind": "fresh", "currency": "INR", "amount": None,
                                                          "reference": "CASH1", "free": False})
    address = DeliveryAddress(account_id=customer.id, recipient_name="Meera", address_line="1 MG Road", city="Kochi")
    db.add(address)
    db.flush()
    product_order.delivery_address_id = address.id
    db.add(Shipment(order_id=product_order.id, address_id=address.id, status="preparing"))

    db.add(RatingReview(item_id=cls.id, account_id=customer.id, rating=5, review_text="Lovely", moderation_status="pending"))
    db.add(Feedback(name="Meera", email=customer.email, comments="Please add Mohiniyattam.", status="new"))
    diwali = Discount(name="Diwali 25 percent", kind="coupon", status="active", effect_type="percent_off",
                      value_percent=25, max_per_order=1, priority=100)
    db.add(diwali)
    db.flush()
    db.add(DiscountCode(discount_id=diwali.id, code="DIWALI25"))
    db.add(CertificateDownload(account_id=customer.id, item_id=cls.id, name_on_certificate="Meera K", downloaded_at=datetime.utcnow()))
    cart = Cart(account_id=customer.id, status="open")
    db.add(cart)
    db.flush()
    db.add(CartItem(cart_id=cart.id, item_id=album.id))
    db.add(BankAccount(contributor_id=refs["guru"], holder_name="Guru Test", account_number_enc=b"x",
                       account_last4="1234", is_verified=True, is_active=True))
    db.add(Policy(code="finance", name="Finance", actor_role="admin", max_scope="all"))

    layout = CmsLayout(code="hero", name="Hero")
    db.add(layout)
    db.add(CmsZone(code="top", name="Top", sort_order=1))
    db.add(CmsCtaStyle(code="soft", label="Soft", aggressiveness=1, confidence_band="low"))
    db.add(DimLearningState(state_no=1, code="curious", name="Curious"))
    db.flush()
    block = CmsBlock(slug="hero-class", name="Hero class", layout_id=layout.id, conversion_weight=Decimal("0.5"))
    db.add(block)
    db.flush()
    db.add(CmsBlockSlot(block_id=block.id, slug="title", slot_type="text", label="Title"))
    db.add(CmsBlockVariant(block_id=block.id, slug="hero-a", label="A"))
    visitor = Visitor(cookie_id="c-1", first_seen_at=datetime.utcnow(), last_seen_at=datetime.utcnow())
    db.add(visitor)
    db.flush()
    db.add(Visit(visitor_id=visitor.id, started_at=datetime.utcnow() - timedelta(hours=1), landing_url="/classes",
                 device_class="mobile", converted=True, is_bounce=False))
    db.commit()

    shares = revenue.unpaid_shares(db, refs["guru"], "INR")
    payout = revenue.record_payment(db, admin, refs["guru"], "INR", [s["line"].id for s in shares], None,
                                    paid_on=revenue.today())
    return {"class": cls, "video": video, "album": album, "gallery": gallery, "project": project, "product": product,
            "track": track, "order": order, "customer": customer, "rule": rule, "payout": payout, "block": block,
            "guru": refs["guru"], "boss": boss, "admin": admin}


