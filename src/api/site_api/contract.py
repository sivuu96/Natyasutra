"""The shape of GET /api/compose and GET /api/sitemap (studio/docs/page-composer.md), as Pydantic models.

These models are the contract between the API and the website. ``compose_schema()`` and ``sitemap_schema()`` give
them as JSON Schemas; tests/test_contract.py keeps copies in contract/, which the website reads to build its
TypeScript types, so a change here that the website hasn't seen fails the tests.

Every object that can sit in a slot has a ``kind``, so the website can tell them apart without guessing.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

CtaStyle = Literal["ghost", "inline", "primary", "sticky", "floating"]


class _Out(BaseModel):
    # Every field is always sent (null when empty), so the schema marks them all required: the website's types
    # can then rely on ``kind`` and the other fields being there.
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


# ---------------------------------------------------------------------------------------------------------------
# Slot values
# ---------------------------------------------------------------------------------------------------------------

class Media(_Out):
    """A picture or a hosted video. ``key`` is the stored file's name (the website can ask for a web size of it);
    a picture given as a link, and every video, has no key."""
    kind: Literal["media"] = "media"
    type: Literal["image", "video"]
    url: str
    key: str | None = None
    alt: str | None = None


class Cta(_Out):
    kind: Literal["cta"] = "cta"
    label: str
    url: str
    style: CtaStyle


class Price(_Out):
    is_free: bool
    inr: float | None = None
    usd: float | None = None


class Rating(_Out):
    average: float
    count: int


class Card(_Out):
    """Anything that shows as a card: a class, an album, a video, a guru, a dance form, a mudra... ``subject``
    says which. Only the fields that suit the subject are set."""
    kind: Literal["card"] = "card"
    subject: str
    id: int | str                     # a mudra group's id is its code
    title: str
    url: str
    image: Media | None = None
    summary: str | None = None
    guru: str | None = None           # classes, albums, videos: the main guru or artist
    dance_form: str | None = None
    level: str | None = None
    format: Literal["class", "workshop", "webinar"] | None = None
    starts_at: datetime | None = None
    venue: str | None = None
    price: Price | None = None
    rating: Rating | None = None
    meaning: str | None = None        # mudras
    video: Media | None = None        # videos
    duration_s: int | None = None
    published_on: date | None = None  # articles
    count: int | None = None          # how many it holds (a mudra group's mudras, a series' videos)


class Testimonial(_Out):
    """An approved review, shown as a testimonial or a student story."""
    kind: Literal["testimonial"] = "testimonial"
    id: int
    rating: int
    text: str
    author: str
    about: str | None = None          # the title of what was reviewed
    about_url: str | None = None
    written_on: date


class Part(_Out):
    """A lesson of a class, a track of an album, or a piece of a collection, in order."""
    kind: Literal["part"] = "part"
    id: int
    position: int
    title: str
    summary: str | None = None
    duration_s: int | None = None
    is_preview: bool = False


class GalleryMedia(_Out):
    kind: Literal["gallery_media"] = "gallery_media"
    id: int
    title: str
    caption: str | None = None
    media: Media


Content = Annotated[Union[Card, Testimonial, Part, GalleryMedia], Field(discriminator="kind")]
SlotValue = Union[str, Media, Cta, Content, list[Content]]


# ---------------------------------------------------------------------------------------------------------------
# Listings: the visitor's filters and pages, for a slot filled by a query with facets
# ---------------------------------------------------------------------------------------------------------------

class FacetOption(_Out):
    value: str
    label: str


class Facet(_Out):
    name: str                         # the query parameter to send back, e.g. category
    label: str
    options: list[FacetOption]
    selected: str | None = None


class Listing(_Out):
    slot: str                         # the slot the listing fills
    total: int
    page: int
    page_size: int
    facets: list[Facet] = Field(default_factory=list)
    search: str | None = None         # the words searched for, on the search page


# ---------------------------------------------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------------------------------------------

class Block(_Out):
    placement_id: int                 # send it back with a click (eng_events.placement_id)
    block_slug: str
    zone: str
    layout: str
    variant: str | None = None
    variant_config: dict[str, Any] = Field(default_factory=dict)
    heading: str | None = None        # the placement's own heading, if the team gave one
    slots: dict[str, SlotValue]
    listing: Listing | None = None


class Dimension(_Out):
    dimension: str
    value: str
    probability: float


class Intent(_Out):
    personalization_depth: Literal["none", "hints", "partial", "full"]
    overall_confidence: float
    is_coherent: bool
    top_dimensions: list[Dimension] = Field(default_factory=list)


class PageSubject(_Out):
    type: str                         # class, guru, dance_form ...
    id: int | str
    title: str


class PageInfo(_Out):
    template: str                     # cms_page_template.code: home, class, guru ...
    path: str                         # as asked
    canonical_path: str               # where the page lives; redirect if it differs from path
    title: str
    meta_title: str | None = None
    meta_description: str | None = None
    share_image: Media | None = None
    subject: PageSubject | None = None


class ComposeResponse(_Out):
    page: PageInfo
    intent: Intent
    blocks: list[Block]


class ErrorResponse(_Out):
    detail: str


# ---------------------------------------------------------------------------------------------------------------
# The sitemap (GET /api/sitemap)
# ---------------------------------------------------------------------------------------------------------------

class SitemapEntry(_Out):
    path: str                         # as /api/compose takes it; the website makes it absolute
    subject: str | None = None        # class, guru ...; none for a fixed page
    updated_on: date | None = None    # last changed, if known (sitemap lastmod)


class SitemapResponse(_Out):
    pages: list[SitemapEntry]


def compose_schema() -> dict:
    return ComposeResponse.model_json_schema(mode="serialization")


def sitemap_schema() -> dict:
    return SitemapResponse.model_json_schema(mode="serialization")
