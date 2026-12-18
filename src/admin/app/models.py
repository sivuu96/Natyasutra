"""ORM models for the tables the admin app reads and writes.

The schema itself comes from db/ddl/*.sql. These classes only map the columns the app uses,
so the DDL stays the single source of truth. tests/test_models_match_ddl.py checks that every
table and column named here exists in the DDL, so a typo fails the tests, not production.
"""

from datetime import date, datetime, time

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, SmallInteger,
                        String, Text, Time, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# SQLite (used in tests) needs INTEGER for autoincrement; MySQL uses BIGINT UNSIGNED.
BigId = BigInteger().with_variant(Integer(), "sqlite")
SmallId = SmallInteger().with_variant(Integer(), "sqlite")


def _now() -> datetime:
    return datetime.utcnow()


class Base(DeclarativeBase):
    pass


def money(nullable: bool = False, scale: int = 10):
    return mapped_column(Numeric(scale, 2), nullable=nullable, default=None if nullable else 0)


# ======================================================================
# 001 auth
# ======================================================================

class Account(Base):
    __tablename__ = "usr_accounts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    legacy_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigId, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AccountRole(Base):
    __tablename__ = "usr_account_roles"

    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    granted_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LoginPin(Base):
    __tablename__ = "usr_login_pins"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    pin_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    browser_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signed_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LoginAttempt(Base):
    __tablename__ = "log_login_attempts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    identifier_tried: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(String(30))
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Contributor(Base):
    __tablename__ = "usr_contributors"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_type: Mapped[str] = mapped_column(String(20))
    display_name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")
    profile_status: Mapped[str] = mapped_column(String(10), default="draft")
    published_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # set when this record was merged into another (the old site kept some people twice)
    merged_into_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    # deleted in the admin (only one with no earnings, payouts, bank account or revenue split): kept, not shown
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # their share of sales counts as earned from this day (the old site's revenue_from); earlier shares are history
    shares_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # the platform itself, credited as producer of its own work: never owed a share, not on the site's artists list
    is_in_house: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    @property
    def can_be_chosen(self) -> bool:
        """Whether they can be picked as a teacher or credited on new work (status active)."""
        return self.status == "active"

    @can_be_chosen.setter
    def can_be_chosen(self, value: bool) -> None:
        self.status = "active" if value else "inactive"


class ContributorArea(Base):
    """One kind an artist is: a Dance artist, a Music artist, a Beyond Dance artist (one per section).
    main_category_id is their main dance form, music category or topic; guru_level is for dance only."""
    __tablename__ = "usr_contributor_area"

    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    area_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_class_area.id"), primary_key=True)
    main_category_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_category.id"), nullable=True)
    guru_level: Mapped[str | None] = mapped_column(String(20), nullable=True)


class ContributorLink(Base):
    __tablename__ = "usr_account_contributor"

    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AdminAction(Base):
    __tablename__ = "log_admin_actions"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    actor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ======================================================================
# 002 content: reference lists
# ======================================================================

class DimLanguage(Base):
    __tablename__ = "dim_language"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimCategory(Base):
    __tablename__ = "dim_category"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    domain: Mapped[str] = mapped_column(String(30))
    parent_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_category.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # A music category's page on the site (2026-12-07): its address and search-engine text.
    slug: Mapped[str | None] = mapped_column(String(190), nullable=True)
    meta_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    share_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimClassArea(Base):
    """A section of the catalogue in the admin: Dance classes, Music classes, Beyond Dance, and any added later."""
    __tablename__ = "dim_class_area"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    short_label: Mapped[str] = mapped_column(String(40))
    category_domain: Mapped[str] = mapped_column(String(30))
    category_label: Mapped[str] = mapped_column(String(40), default="Category")
    item_noun: Mapped[str] = mapped_column(String(40), default="class")  # Beyond Dance: "series"
    item_noun_plural: Mapped[str] = mapped_column(String(40), default="classes")
    audio_download_after_days: Mapped[int] = mapped_column(SmallInteger, default=14)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimLevel(Base):
    __tablename__ = "dim_level"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    parent_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_level.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True)  # web address of its page
    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # rich text (app/richtext.py)
    meta_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    share_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimTrackType(Base):
    __tablename__ = "dim_track_type"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimArticleType(Base):
    __tablename__ = "dim_article_type"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimRole(Base):
    __tablename__ = "dim_contributor_role"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimAttributeKey(Base):
    __tablename__ = "dim_attribute_key"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    value_type: Mapped[str] = mapped_column(String(10))
    is_filterable: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimSectionType(Base):
    __tablename__ = "dim_section_type"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ======================================================================
# 002 content: items
# ======================================================================

class Item(Base):
    __tablename__ = "cnt_item"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20))
    slug: Mapped[str] = mapped_column(String(190))
    title: Mapped[str] = mapped_column(String(255))
    short_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    visibility: Mapped[str] = mapped_column(String(20), default="public")
    language_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_language.id"), nullable=True)
    published_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    meta_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Collection(Base):
    """A grouping. kind: programme (a class), album, playlist, collection, project, category,
    video_playlist (free videos), photo_gallery and video_gallery (a section of the Photo or Video gallery)."""
    __tablename__ = "cnt_collection"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    # Classes only (kind 'programme'): the section, class/workshop/webinar, and how a workshop is attended.
    area_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_class_area.id"), nullable=True)
    format: Mapped[str] = mapped_column(String(10), default="class")
    delivery_mode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    audio_download_after_days: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    parent_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_collection.item_id"), nullable=True)
    level_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_level.id"), nullable=True)
    category_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_category.id"), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    max_participants: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # A gallery section's place on its gallery page, lower first (photo_gallery, video_gallery).
    sort_order: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class Media(Base):
    __tablename__ = "cnt_media"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    media_type: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    external_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alt_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    track_type_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_track_type.id"), nullable=True)


class Membership(Base):
    __tablename__ = "cnt_membership"

    collection_item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_collection.item_id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    is_preview: Mapped[bool] = mapped_column(Boolean, default=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    share_percent: Mapped[float | None] = mapped_column(Numeric(6, 3), nullable=True)  # a bundle's class (047)


class Publication(Base):
    """A newspaper, magazine or channel that covered NatyaSutra (052): picked from a list on Media coverage."""
    __tablename__ = "dim_publication"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Article(Base):
    __tablename__ = "cnt_article"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    article_type_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_article_type.id"), nullable=True)
    publication_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_publication.id"), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    clipping_key: Mapped[str | None] = mapped_column(String(500), nullable=True)  # the clipping, a PDF (052)
    published_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    read_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ArticleLink(Base):
    """What an article is about (052): one artist, art form (a dance category) or class per row."""
    __tablename__ = "cnt_article_link"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    article_item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_article.item_id"))
    contributor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    category_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_category.id"), nullable=True)
    class_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)


class Page(Base):
    """A page of the site's own long reading, in a tree (the Gita Govinda pages: Epic and the pages under it).
    A top page can belong to a collection or project; the pages under it follow it."""
    __tablename__ = "cnt_page"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    parent_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_page.item_id"), nullable=True)
    collection_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_collection.item_id"), nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0)


class ContentSection(Base):
    __tablename__ = "cnt_content_section"
    __table_args__ = (UniqueConstraint("item_id", "section_type_id", "display_order", name="uq_section_position"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    section_type_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_section_type.id"))
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    heading_level: Mapped[int] = mapped_column(SmallInteger, default=1)  # 1 heading, 2 sub-heading
    html_text: Mapped[str] = mapped_column(Text)
    markdown_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class Latest(Base):
    """What is ticked "Show in Latest" (classes, workshops, webinars, music albums), newest first."""
    __tablename__ = "cnt_latest"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    show_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # no longer used (2026-12-16)
    added_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ArtFormQuote(Base):
    """An art form page's quote from one of its artists, with the picture shown beside it."""
    __tablename__ = "cnt_art_form_quote"

    category_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_category.id"), primary_key=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    quote_text: Mapped[str] = mapped_column(String(1000))
    picture_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    display_order: Mapped[int] = mapped_column(SmallId, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)


class SitePage(Base):
    """A page of the site that is not one item or person (Home, Dance classes...): its SEO."""
    __tablename__ = "cnt_site_page"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    path: Mapped[str] = mapped_column(String(190))
    name: Mapped[str] = mapped_column(String(120))
    meta_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    share_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ItemMedia(Base):
    __tablename__ = "cnt_item_media"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    media_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_media.item_id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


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
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=_now)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Tag(Base):
    __tablename__ = "cnt_tag"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    label: Mapped[str] = mapped_column(String(120))


class ItemTag(Base):
    __tablename__ = "cnt_item_tag"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(Integer, ForeignKey("cnt_tag.id"), primary_key=True)


class LevelTag(Base):
    """A programme's tags, for the site's own search (ninth review, 2026-12-11)."""
    __tablename__ = "dim_level_tag"

    level_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_level.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(Integer, ForeignKey("cnt_tag.id"), primary_key=True)


class ContributorTag(Base):
    """An artist's tags, for the site's own search (review, 2026-12-12)."""
    __tablename__ = "usr_contributor_tag"

    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(Integer, ForeignKey("cnt_tag.id"), primary_key=True)


class ItemStats(Base):
    __tablename__ = "cnt_item_stats"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    views_total: Mapped[int] = mapped_column(Integer, default=0)
    views_30d: Mapped[int] = mapped_column(Integer, default=0)
    purchases_30d: Mapped[int] = mapped_column(Integer, default=0)
    ratings_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_rating: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ContentChange(Base):
    __tablename__ = "log_content_changes"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    actor_account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    action: Mapped[str] = mapped_column(String(20))
    changed_fields: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    before_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ======================================================================
# 004 people
# ======================================================================

class DimCountry(Base):
    __tablename__ = "dim_countries"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    alpha_2: Mapped[str] = mapped_column(String(2))
    alpha_3: Mapped[str | None] = mapped_column(String(3), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    dial_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimState(Base):
    __tablename__ = "dim_states"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    country_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_countries.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimMaritalStatus(Base):
    __tablename__ = "dim_marital_status"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Profile(Base):
    __tablename__ = "usr_customer_profile"

    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(30), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    marital_status_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_marital_status.id"), nullable=True)
    phone_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(500), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_countries.id"), nullable=True)
    state_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_states.id"), nullable=True)
    state_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AccountInterest(Base):
    __tablename__ = "usr_customer_interest"

    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_category.id"), primary_key=True)
    link_kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ContributorProfile(Base):
    __tablename__ = "usr_contributor_profiles"

    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    short_bio: Mapped[str | None] = mapped_column(String(500), nullable=True)
    biography: Mapped[str | None] = mapped_column(Text, nullable=True)  # one text with headings (050)
    meta_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(20), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    profile_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    banner_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    share_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ContributorPicture(Base):
    """A picture for an artist's page, in order (050: the old biography sections' pictures)."""
    __tablename__ = "usr_contributor_picture"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"))
    image_key: Mapped[str] = mapped_column(String(500))
    alt_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    display_order: Mapped[int] = mapped_column(SmallId, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ContributorDescription(Base):
    """No longer used (050): the old biography sections, kept until the next squash."""
    __tablename__ = "usr_contributor_descriptions"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"))
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    html_text: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ContributorSocialLink(Base):
    __tablename__ = "usr_contributor_social_links"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"))
    social_type: Mapped[str] = mapped_column(String(40))
    url: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ContributorCategory(Base):
    __tablename__ = "usr_contributor_categories"

    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_category.id"), primary_key=True)
    profile_video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class BankAccount(Base):
    __tablename__ = "usr_bank_accounts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"))
    holder_name: Mapped[str] = mapped_column(String(255))
    bank_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    branch_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ifsc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    account_number_enc: Mapped[bytes] = mapped_column(LargeBinary)
    account_last4: Mapped[str] = mapped_column(String(4))
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ======================================================================
# 005 access control
# ======================================================================

class Permission(Base):
    __tablename__ = "usr_permissions"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    resource: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(30))
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Policy(Base):
    __tablename__ = "usr_policies"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    actor_role: Mapped[str] = mapped_column(String(20))
    max_scope: Mapped[str] = mapped_column(String(10))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PolicyPermission(Base):
    __tablename__ = "usr_policy_permissions"

    policy_id: Mapped[int] = mapped_column(SmallId, ForeignKey("usr_policies.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(SmallId, ForeignKey("usr_permissions.id"), primary_key=True)


class PolicyAssignment(Base):
    __tablename__ = "usr_policy_assignments"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    policy_id: Mapped[int] = mapped_column(SmallId, ForeignKey("usr_policies.id"))
    scope: Mapped[str] = mapped_column(String(10), default="all")
    granted_by: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


# ======================================================================
# 007 commerce
# ======================================================================

class Product(Base):
    __tablename__ = "prd_product"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    weight_g: Mapped[int | None] = mapped_column(Integer, nullable=True)
    length_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    breadth_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Cart(Base):
    __tablename__ = "txn_cart"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CartItem(Base):
    __tablename__ = "txn_cart_item"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    cart_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_cart.id"))
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    price_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_price.id"), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Order(Base):
    __tablename__ = "txn_order"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    order_number: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="initiated")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    subtotal_inr = money()
    subtotal_usd = money(nullable=True)
    discount_inr = money()
    discount_usd = money(nullable=True)
    tax_inr = money()
    tax_usd = money(nullable=True)
    total_inr = money()
    total_usd = money(nullable=True)
    refunded_inr = money()
    refunded_usd = money(nullable=True)
    delivery_address_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("txn_delivery_address.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class OrderItem(Base):
    __tablename__ = "txn_order_item"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    price_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_price.id"), nullable=True)
    price_kind: Mapped[str] = mapped_column(String(10), default="fresh")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_inr = money()
    unit_price_usd = money(nullable=True)
    line_total_inr = money()
    line_total_usd = money(nullable=True)
    tax_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tax_rate_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    tax_inr = money()
    tax_usd = money(nullable=True)
    validity_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validity_unit: Mapped[str | None] = mapped_column(String(10), nullable=True)


class Payment(Base):
    __tablename__ = "txn_payment"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    gateway: Mapped[str] = mapped_column(String(30))
    gateway_order_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    gateway_payment_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    amount = money()
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class OrderStatusLog(Base):
    __tablename__ = "log_order_status"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Refund(Base):
    """One refund, with its own date and reason (029). txn_order.refunded_* is the running total."""
    __tablename__ = "txn_refund"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    amount = money()
    currency: Mapped[str] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(String(500))
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    took_access: Mapped[bool] = mapped_column(Boolean, default=False)
    actor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Entitlement(Base):
    __tablename__ = "txn_entitlement"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    order_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("txn_order_item.id"), nullable=True)
    access_start: Mapped[datetime] = mapped_column(DateTime)
    access_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="active")
    revoked_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Discount(Base):
    """One offer: automatic (no code) or coupon (one or more codes). The txn_discount tables are in db/ddl/000_06_shop.sql."""
    __tablename__ = "txn_discount"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160))
    public_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    kind: Mapped[str] = mapped_column(String(12), default="coupon")
    status: Mapped[str] = mapped_column(String(10), default="draft")
    effect_type: Mapped[str] = mapped_column(String(20), default="percent_off")
    value_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    value_inr: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    value_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    applies_to_price_kind: Mapped[str] = mapped_column(String(10), default="fresh")
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=_now)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    min_order_inr: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    min_order_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    min_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_distinct_items: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_discount_inr: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    max_discount_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    max_uses_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_uses_per_account: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_per_order: Mapped[int] = mapped_column(Integer, default=1)
    stacking: Mapped[str] = mapped_column(String(12), default="alone")
    priority: Mapped[int] = mapped_column(Integer, default=100)
    item_scope: Mapped[str] = mapped_column(String(16), default="listed_items")
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DiscountCode(Base):
    __tablename__ = "txn_discount_code"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"))
    code: Mapped[str] = mapped_column(String(40), unique=True)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    times_used: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class DiscountItem(Base):
    __tablename__ = "txn_discount_item"

    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), default="include")


class DiscountCategory(Base):
    __tablename__ = "txn_discount_category"

    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_category.id"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), default="include")


class DiscountAccount(Base):
    """Customers the discount is limited to. When a discount has any of these rows, only they may use it."""
    __tablename__ = "txn_discount_account"

    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"), primary_key=True)
    added_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class DiscountAudience(Base):
    """A rule about the customer. A discount with no rules is open to everyone; several rules combine with AND."""
    __tablename__ = "txn_discount_audience"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"))
    rule: Mapped[str] = mapped_column(String(30))
    item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)
    dimension_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    value_code: Mapped[str | None] = mapped_column(String(120), nullable=True)


class DiscountWindow(Base):
    """When in the week the discount works. No rows means at any time. weekdays: Monday 1, Tuesday 2 ... Sunday 64."""
    __tablename__ = "txn_discount_window"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"))
    weekdays: Mapped[int] = mapped_column(SmallInteger, default=127)
    start_time: Mapped[time] = mapped_column(Time, default=time(0, 0))
    end_time: Mapped[time] = mapped_column(Time, default=time(23, 59, 59))
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Kolkata")


class OrderDiscount(Base):
    """A discount an order used, with what it took off."""
    __tablename__ = "txn_order_discount"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    discount_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_discount.id"))
    amount_inr: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    amount_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)


class DeliveryAddress(Base):
    __tablename__ = "txn_delivery_address"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    recipient_name: Mapped[str] = mapped_column(String(255))
    phone_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address_line: Mapped[str] = mapped_column(String(500))
    landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_countries.id"), nullable=True)
    state_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(12), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Shipment(Base):
    __tablename__ = "txn_shipment"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order.id"))
    address_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("txn_delivery_address.id"), nullable=True)
    shipped_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    tracking_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    delivered_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="preparing")


# ======================================================================
# 008 revenue
# ======================================================================

class DeductionHead(Base):
    __tablename__ = "rev_deduction_head"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    stage: Mapped[str] = mapped_column(String(20))
    is_payee_line: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SplitRule(Base):
    __tablename__ = "rev_split_rule"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    # the class; NULL for a group exception, whose classes are in rev_split_rule_item and which has a name (054)
    item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)
    name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    price_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_price.id"), nullable=True)
    # 'full': every line, as the old site kept them (history). 'exception': a class's own marketing or
    # shares; the rest comes from the rates (046).
    kind: Mapped[str] = mapped_column(String(10), default="full")
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SplitRuleItem(Base):
    """A class covered by a group exception (054)."""
    __tablename__ = "rev_split_rule_item"

    rule_id: Mapped[int] = mapped_column(BigId, ForeignKey("rev_split_rule.id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)


class Rate(Base):
    """A percentage for a head from a date (046). No contributor: a site rate. A contributor: that
    person's own share; percent None there means back to the site's standard share."""
    __tablename__ = "rev_rate"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    head_id: Mapped[int] = mapped_column(SmallId, ForeignKey("rev_deduction_head.id"))
    contributor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    percent: Mapped[float | None] = mapped_column(Numeric(6, 3), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SplitRuleLine(Base):
    __tablename__ = "rev_split_rule_line"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(BigId, ForeignKey("rev_split_rule.id"))
    head_id: Mapped[int] = mapped_column(SmallId, ForeignKey("rev_deduction_head.id"))
    contributor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    percent: Mapped[float] = mapped_column(Numeric(6, 3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RevenueEntry(Base):
    __tablename__ = "rev_revenue_entry"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    order_item_id: Mapped[int] = mapped_column(BigId, ForeignKey("txn_order_item.id"), unique=True)
    rule_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("rev_split_rule.id"), nullable=True)
    gross_amount = money(scale=12)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(12), default="calculated")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class RevenueLine(Base):
    __tablename__ = "rev_revenue_line"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(BigId, ForeignKey("rev_revenue_entry.id"))
    item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)  # bundle's class (047)
    item_percent: Mapped[float | None] = mapped_column(Numeric(6, 3), nullable=True)
    head_id: Mapped[int] = mapped_column(SmallId, ForeignKey("rev_deduction_head.id"))
    contributor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    amount = money(scale=12)
    percent: Mapped[float | None] = mapped_column(Numeric(6, 3), nullable=True)  # what it used (046)
    rule_line_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("rev_split_rule_line.id"), nullable=True)
    rate_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("rev_rate.id"), nullable=True)


class Payout(Base):
    __tablename__ = "rev_payout"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    contributor_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_contributors.id"))
    bank_account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_bank_accounts.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="sales_share")
    project_item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)
    # the sales it covers, for a yearly payment (a financial year, April to March)
    period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount = money(scale=12)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(12), default="requested")
    requested_by: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    approved_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    remarks: Mapped[str | None] = mapped_column(String(500), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigId, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Setting(Base):
    """A setting that is one value for the whole site, such as how long an unpaid checkout stays open."""
    __tablename__ = "cfg_setting"

    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    int_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CustomerSession(Base):
    """Where a customer is signed in on the site (030). Only the token's SHA-256 is kept."""
    __tablename__ = "usr_customer_session"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ended_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)


class PayoutLine(Base):
    __tablename__ = "rev_payout_line"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    payout_id: Mapped[int] = mapped_column(BigId, ForeignKey("rev_payout.id"))
    revenue_line_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("rev_revenue_line.id"), nullable=True, unique=True)
    amount = money(scale=12)


# ======================================================================
# 009 engagement
# ======================================================================

class Event(Base):
    __tablename__ = "eng_events"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    visit_id: Mapped[int | None] = mapped_column(BigId, nullable=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40))
    subject_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    subject_id: Mapped[int | None] = mapped_column(BigId, nullable=True)
    placement_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cms_placement.id"), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime)


class RatingReview(Base):
    __tablename__ = "eng_rating_review"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"))
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    rating: Mapped[int] = mapped_column(SmallInteger)
    review_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    moderation_status: Mapped[str] = mapped_column(String(10), default="pending")
    moderated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigId, nullable=True)  # brought over from the old site
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Feedback(Base):
    __tablename__ = "eng_feedback"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_countries.id"), nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    wants_mailing_list: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="new")
    reply_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    replied_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class FeedbackItem(Base):
    __tablename__ = "eng_feedback_item"

    feedback_id: Mapped[int] = mapped_column(BigId, ForeignKey("eng_feedback.id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)


class CertificateDownload(Base):
    __tablename__ = "eng_certificate_download"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigId, ForeignKey("usr_accounts.id"))
    # the class it is for (054); NULL for an old-site download whose class can't be told
    item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)
    name_on_certificate: Mapped[str] = mapped_column(String(255))
    downloaded_at: Mapped[datetime] = mapped_column(DateTime)
    legacy_id: Mapped[int | None] = mapped_column(BigId, nullable=True)


# ======================================================================
# 010 composer
# ======================================================================

class CmsZone(Base):
    __tablename__ = "cms_zone"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    purpose: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger)
    can_skip: Mapped[bool] = mapped_column(Boolean, default=True)
    can_promote: Mapped[bool] = mapped_column(Boolean, default=False)
    promote_confidence: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)


class CmsLayout(Base):
    __tablename__ = "cms_layout"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    structure: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CmsBlock(Base):
    __tablename__ = "cms_block"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    purpose: Mapped[str | None] = mapped_column(String(500), nullable=True)
    layout_id: Mapped[int] = mapped_column(SmallId, ForeignKey("cms_layout.id"))
    suited_zones: Mapped[list | None] = mapped_column(JSON, nullable=True)
    suited_learning_states: Mapped[list | None] = mapped_column(JSON, nullable=True)
    confidence_min: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    confidence_max: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    conversion_weight: Mapped[float] = mapped_column(Numeric(3, 2), default=0)
    cta_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CmsBlockSlot(Base):
    __tablename__ = "cms_block_slot"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    block_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_block.id"))
    slug: Mapped[str] = mapped_column(String(60))
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    slot_type: Mapped[str] = mapped_column(String(20))
    content_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ranking_signal: Mapped[str | None] = mapped_column(String(60), nullable=True)
    max_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fallback_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_required: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)


class CmsBlockVariant(Base):
    __tablename__ = "cms_block_variant"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    block_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_block.id"))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    suited_learning_states: Mapped[list | None] = mapped_column(JSON, nullable=True)
    confidence_min: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    confidence_max: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, default=100)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CmsCtaStyle(Base):
    __tablename__ = "cms_cta_style"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    label: Mapped[str] = mapped_column(String(80))
    aggressiveness: Mapped[int] = mapped_column(SmallInteger)
    confidence_band: Mapped[str] = mapped_column(String(12))
    confidence_min: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    confidence_max: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    example_text: Mapped[str | None] = mapped_column(String(160), nullable=True)


class DimExperience(Base):
    """A visitor's top-level goal (PDF section 5.1). A personalised placement can be for one experience."""
    __tablename__ = "dim_experience"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CmsPageTemplate(Base):
    """A page the composer builds (058): a fixed page of the site, or the template for every page about one kind
    of subject. Exactly one of site_page_id and subject is set; a subject template has a route prefix."""
    __tablename__ = "cms_page_template"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    site_page_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("cnt_site_page.id"), nullable=True, unique=True)
    subject: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    route_prefix: Mapped[str | None] = mapped_column(String(190), nullable=True, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)


class CmsPlacement(Base):
    """A block in a zone of a page. With replaces_placement_id, a personalised placement that takes that baseline
    placement's place when the visitor matches its conditions (experience, learning states, confidence)."""
    __tablename__ = "cms_placement"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    template_id: Mapped[int] = mapped_column(SmallId, ForeignKey("cms_page_template.id"))
    zone_id: Mapped[int] = mapped_column(SmallId, ForeignKey("cms_zone.id"))
    block_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_block.id"))
    variant_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cms_block_variant.id"), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    heading: Mapped[str | None] = mapped_column(String(160), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replaces_placement_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cms_placement.id"), nullable=True)
    experience_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_experience.id"), nullable=True)
    learning_states: Mapped[list | None] = mapped_column(JSON, nullable=True)
    confidence_min: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    confidence_max: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)


class CmsSlotFill(Base):
    """Where one slot of one placement gets its content. app.fill_rules says what source and config are valid."""
    __tablename__ = "cms_slot_fill"
    __table_args__ = (UniqueConstraint("placement_id", "slot_id"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    placement_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_placement.id"))
    slot_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_block_slot.id"))
    source: Mapped[str] = mapped_column(String(10))
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CmsSlotPick(Base):
    """One row of a hand-picked list: exactly one of an item, a contributor or a review."""
    __tablename__ = "cms_slot_pick"
    __table_args__ = (UniqueConstraint("fill_id", "position"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    fill_id: Mapped[int] = mapped_column(BigId, ForeignKey("cms_slot_fill.id"))
    position: Mapped[int] = mapped_column(SmallInteger)
    item_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("cnt_item.id"), nullable=True)
    contributor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_contributors.id"), nullable=True)
    review_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("eng_rating_review.id"), nullable=True)


# ======================================================================
# 058 mudras
# ======================================================================

class DimMudraGroup(Base):
    """A group of mudras: single-hand (asamyuta) or two-hand (samyuta). Each has its own page."""
    __tablename__ = "dim_mudra_group"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    label: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Mudra(Base):
    """A mudra's own facts. Its name, slug, text, pictures and publish state are on cnt_item (kind 'mudra')."""
    __tablename__ = "cnt_mudra"

    item_id: Mapped[int] = mapped_column(BigId, ForeignKey("cnt_item.id"), primary_key=True)
    group_id: Mapped[int] = mapped_column(SmallId, ForeignKey("dim_mudra_group.id"))
    meaning: Mapped[str | None] = mapped_column(String(120), nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0)


# ======================================================================
# 013 visitors, intent and profile (read by Insights)
# ======================================================================

class DimIntentDimension(Base):
    """The kinds of interest the site tracks, for example dance_form (db/ddl/000_03_visitors.sql)."""
    __tablename__ = "dim_intent_dimension"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(80))
    example_values: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimLearningState(Base):
    __tablename__ = "dim_learning_state"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    state_no: Mapped[int] = mapped_column(SmallInteger)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(80))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DimReferralSource(Base):
    __tablename__ = "dim_referral_source"

    id: Mapped[int] = mapped_column(SmallId, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Visitor(Base):
    __tablename__ = "ctx_visitors"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    cookie_id: Mapped[str] = mapped_column(String(36))
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    device_class: Mapped[str] = mapped_column(String(10), default="unknown")
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    consent_status: Mapped[str] = mapped_column(String(10), default="unknown")


class Visit(Base):
    __tablename__ = "ctx_visits"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    visitor_id: Mapped[int] = mapped_column(BigId, ForeignKey("ctx_visitors.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime)
    referral_source_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_referral_source.id"), nullable=True)
    landing_url: Mapped[str] = mapped_column(String(500))
    device_class: Mapped[str] = mapped_column(String(10), default="unknown")
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    converted: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_bounce: Mapped[bool] = mapped_column(Boolean, default=False)


class LearnerProfile(Base):
    __tablename__ = "usr_learner_model"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("usr_accounts.id"), nullable=True)
    visitor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("ctx_visitors.id"), nullable=True)
    for_self_or_child: Mapped[str] = mapped_column(String(10), default="unknown")
    primary_device: Mapped[str] = mapped_column(String(10), default="unknown")
    learning_state_id: Mapped[int | None] = mapped_column(SmallId, ForeignKey("dim_learning_state.id"), nullable=True)
    visit_count: Mapped[int] = mapped_column(Integer, default=0)
    purchase_count: Mapped[int] = mapped_column(Integer, default=0)
    last_visit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
