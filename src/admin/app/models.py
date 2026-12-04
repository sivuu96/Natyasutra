"""ORM models for the tables the admin app reads and writes.

The schema itself comes from db/ddl/*.sql. These classes only map the columns the
app uses, so the DDL stays the single source of truth.
"""

from datetime import datetime

from datetime import date

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# SQLite (used in tests) needs INTEGER for autoincrement; MySQL uses BIGINT UNSIGNED.
BigId = BigInteger().with_variant(Integer(), "sqlite")
SmallId = SmallInteger().with_variant(Integer(), "sqlite")


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "usr_accounts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    legacy_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigId, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AccountRole(Base):
    __tablename__ = "usr_account_roles"

    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    granted_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LoginPin(Base):
    __tablename__ = "usr_login_pins"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    pin_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LoginAttempt(Base):
    __tablename__ = "log_login_attempts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    identifier_tried: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(String(30))
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Contributor(Base):
    __tablename__ = "usr_contributors"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_type: Mapped[str] = mapped_column(String(20))
    display_name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")


class Item(Base):
    __tablename__ = "cnt_item"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20))
    slug: Mapped[str] = mapped_column(String(190))
    title: Mapped[str] = mapped_column(String(255))
    short_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    visibility: Mapped[str] = mapped_column(String(20), default="public")
    published_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Collection(Base):
    """A grouping. For classes, kind is 'programme'. The item row holds title and status."""
    __tablename__ = "cnt_collection"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    level_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_level.id"), nullable=True)
    category_id: Mapped[int | None] = mapped_column(SmallId, nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    trailer_item_id: Mapped[int | None] = mapped_column(BigId, nullable=True, unique=True)


class Media(Base):
    __tablename__ = "cnt_media"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    media_type: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    external_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Membership(Base):
    __tablename__ = "cnt_membership"

    collection_item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_collection.item_id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    is_preview: Mapped[bool] = mapped_column(Boolean, default=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class Price(Base):
    __tablename__ = "cnt_price"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    access_model: Mapped[str] = mapped_column(String(20))
    price_kind: Mapped[str] = mapped_column(String(10), default="fresh")
    price_inr: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    price_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    validity_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validity_unit: Mapped[str | None] = mapped_column(String(10), nullable=True)
    renew_before_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DimRole(Base):
    __tablename__ = "dim_contributor_role"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))


class ItemContributor(Base):
    __tablename__ = "cnt_item_contributor"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_contributor_role.id"), primary_key=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class ItemCategory(Base):
    __tablename__ = "cnt_item_category"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_category.id"), primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class DimLevel(Base):
    __tablename__ = "dim_level"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimCategory(Base):
    __tablename__ = "dim_category"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    domain: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimSectionType(Base):
    __tablename__ = "dim_section_type"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))


class DimArticleType(Base):
    __tablename__ = "dim_article_type"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))


class ContentSection(Base):
    __tablename__ = "cnt_content_section"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    section_type_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_section_type.id"))
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    html_text: Mapped[str] = mapped_column(Text)
    markdown_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class Article(Base):
    __tablename__ = "cnt_article"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    article_type_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_article_type.id"), nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    published_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    related_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)


class ContentChange(Base):
    __tablename__ = "log_content_changes"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    actor_account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    action: Mapped[str] = mapped_column(String(20))
    changed_fields: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    before_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AdminAction(Base):
    __tablename__ = "log_admin_actions"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    actor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
