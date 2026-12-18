"""A small, believable site: two dance forms, two gurus, classes with pictures, lessons, a trailer and reviews,
a workshop to come. Used for the website's fixtures (test_web_fixtures.py) and by tools/demo_api.py, which serves
it so the website can be run end to end without the real database."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app import models as m
from conftest import a_class, category, guru, mudras_from_seed, picture, review

SECTIONS = {
    "what_you_learn": "<ul><li>The eight basic adavus, step by step</li><li>Araimandi and how to hold it</li>"
                      "<li>Counting in tisra and chatusra nadai</li></ul>",
    "requirements": "<p>Complete beginners. Wear clothes you can sit low in.</p>",
    "includes": "<ul><li>12 recorded lessons</li><li>A practice sheet for each lesson</li></ul>",
}
LESSONS = [("Namaskaram", 540, True), ("Tatta adavu", 1260, False), ("Natta adavu", 1500, False),
           ("Visharu adavu", 1380, False)]


# Rows the demo makes take their created_at and updated_at from the real clock; they are all set to this instead, a
# week before conftest.NOW, so the fixtures written from the demo stay the same whatever the day they run.
DEMO_CLOCK = datetime(2026, 12, 10, 9, 0)


def freeze_clock(db: Session, when: datetime = DEMO_CLOCK) -> None:
    for table in m.Base.metadata.sorted_tables:
        stamps = {c.name: when for c in table.columns if c.name in ("created_at", "updated_at")}
        if stamps:
            db.execute(table.update().values(**stamps))
    db.commit()


def build(db: Session) -> dict[str, m.Item]:
    items = _build(db)
    personalise(db)
    freeze_clock(db)
    return items


def personalised_placement(db: Session, replaces: int, configs: dict[str, dict], *, experience: str | None = None,
                           states: list[int] | None = None, low: float | None = None, high: float | None = None,
                           priority: int = 100) -> m.CmsPlacement:
    """A personalised placement standing in for a baseline one: its block and fills, with some fills' configs
    changed (``{"headline": {"text": …}}``). Shown only with intent (site_api.composer.Personaliser)."""
    base = db.get(m.CmsPlacement, replaces)
    exp_id = db.query(m.DimExperience).filter_by(code=experience).one().id if experience else None
    p = m.CmsPlacement(template_id=base.template_id, zone_id=base.zone_id, block_id=base.block_id,
                       variant_id=base.variant_id, sort_order=base.sort_order, replaces_placement_id=base.id,
                       experience_id=exp_id, learning_states=states, confidence_min=low, confidence_max=high,
                       priority=priority)
    db.add(p)
    db.flush()
    slots = {s.slug: s for s in db.query(m.CmsBlockSlot).filter_by(block_id=base.block_id)}
    fills = {}
    for f in db.query(m.CmsSlotFill).filter_by(placement_id=base.id):
        fills[f.slot_id] = m.CmsSlotFill(placement_id=p.id, slot_id=f.slot_id, source=f.source, config=f.config)
        db.add(fills[f.slot_id])
    for slug, config in configs.items():
        slot_id = slots[slug].id
        if slot_id in fills:
            fills[slot_id].source, fills[slot_id].config = "text", config
        else:
            db.add(m.CmsSlotFill(placement_id=p.id, slot_id=slot_id, source="text", config=config))
    db.commit()
    return p


def personalise(db: Session) -> None:
    """Personalised home page blocks for the mock's visitor states (site_api.intent.STATES), so each state shows a
    difference in the demo. Only in the demo: the admin can't manage personalised placements yet."""
    text = lambda t: {"text": t}  # noqa: E731
    personalised_placement(db, 9, {"eyebrow": text("You might like"),               # hints: continuation only
                                    "headline": text("A Kathak weekend for the curious")},
                           experience="explore-dance")
    personalised_placement(db, 2, {"headline": text("New to classical dance? Start here")}, states=[1, 2, 3],
                           experience="start-learning")
    personalised_placement(db, 8, {"headline": text("Try a class free before you decide"),
                                   "cta": {"label": "Start free", "url": "/free"}}, experience="start-learning")
    personalised_placement(db, 1, {"headline": text("Your Bharatanatyam classes are ready"),
                                   "cta_primary": {"label": "See the classes", "url": "/dance-classes"}},
                           experience="find-classes", low=0.65)
    personalised_placement(db, 8, {"headline": text("Enrol today: your first week is free"),
                                   "cta": {"label": "Enrol now", "url": "/classes/adavus"}},
                           experience="find-classes", low=0.65)
    personalised_placement(db, 1, {"headline": text("Welcome back"),
                                   "subheadline": text("Pick up where you left off."),
                                   "cta_primary": {"label": "Continue learning", "url": "/classes/adavus"}},
                           experience="continue-learning", states=[4, 5, 6])


def _build(db: Session) -> dict[str, m.Item]:
    bharatanatyam = category(db, "bharatanatyam", "Bharatanatyam")
    kathak = category(db, "kathak", "Kathak")
    leela = guru(db, "Leela Samson", bharatanatyam)
    birju = guru(db, "Pandit Birju", kathak)
    level = m.DimLevel(code="beginner", label="Beginner", sort_order=1)
    db.add(level)
    db.flush()

    adavus = a_class(db, "adavus", form=bharatanatyam, teacher=leela, views=120)
    adavus.short_description = "The foundation of Bharatanatyam, one adavu at a time."
    db.get(m.Collection, adavus.id).level_id = level.id
    picture(db, adavus, "cover")
    picture(db, adavus, "banner")
    for n, (code, html) in enumerate(SECTIONS.items()):
        kind = db.query(m.DimSectionType).filter_by(code=code).one()
        db.add(m.ContentSection(item_id=adavus.id, section_type_id=kind.id, html_text=html, display_order=n))
    for n, (title, seconds, preview) in enumerate(LESSONS):
        lesson = m.Item(kind="media", slug=f"adavus-{n + 1}", title=title, status="published", visibility="public",
                        short_description=f"Lesson {n + 1}")
        db.add(lesson)
        db.flush()
        db.add(m.Media(item_id=lesson.id, media_type="video", source="vimeo", external_ref=str(76979871 + n),
                       duration_s=seconds))
        db.add(m.Membership(collection_item_id=adavus.id, item_id=lesson.id, is_preview=preview, display_order=n))
    trailer = m.Item(kind="media", slug="adavus-trailer", title="Adavus trailer", status="published")
    db.add(trailer)
    db.flush()
    db.add(m.Media(item_id=trailer.id, media_type="video", source="youtube", external_ref="dQw4w9WgXcQ"))
    db.add(m.ItemMedia(item_id=adavus.id, media_id=trailer.id, role="trailer"))

    margam = a_class(db, "margam", form=bharatanatyam, teacher=leela, views=90, price=4999)
    picture(db, margam, "cover")
    tatkar = a_class(db, "tatkar", form=kathak, teacher=birju, views=80, price=0)
    picture(db, tatkar, "cover")
    workshop = a_class(db, "abhinaya-weekend", form=kathak, teacher=birju, fmt="workshop", price=1500,
                       starts_at=datetime(2027, 1, 9, 18, 30))
    picture(db, workshop, "cover")
    db.commit()

    review(db, adavus, 5, "She explains every step, and the counting finally makes sense.")
    review(db, adavus, 4, "Clear lessons. I would like more on araimandi.")
    review(db, tatkar, 5, "My feet have never worked this hard. Wonderful.")
    # The averages are kept in item_stats by the stats job, not worked out per page.
    for item, avg, count in ((adavus, 4.5, 2), (tatkar, 5, 1)):
        stats = db.get(m.ItemStats, item.id)
        stats.avg_rating, stats.ratings_count = avg, count
    db.commit()
    made = {"adavus": adavus, "margam": margam, "tatkar": tatkar, "workshop": workshop}
    made.update(_more(db, bharatanatyam, leela, birju, [adavus, margam]))
    return made


def _item(db: Session, kind: str, slug: str, title: str, summary: str | None = None) -> m.Item:
    item = m.Item(kind=kind, slug=slug, title=title, status="published", visibility="public",
                  short_description=summary)
    db.add(item)
    db.flush()
    return item


def _credit(db: Session, item: m.Item, person: m.Contributor) -> None:
    db.add(m.ItemContributor(item_id=item.id, contributor_id=person.id, role_id=1))


def _body(db: Session, item: m.Item, html: str) -> None:
    kind = db.query(m.DimSectionType).filter_by(code="description").one()
    db.add(m.ContentSection(item_id=item.id, section_type_id=kind.id, html_text=html, display_order=0))


def _video(db: Session, slug: str, title: str, ref: str, seconds: int, person: m.Contributor | None = None,
           form: m.DimCategory | None = None) -> m.Item:
    v = _item(db, "media", slug, title, f"{title}, filmed for NatyaSutra.")
    db.add(m.Media(item_id=v.id, media_type="video", source="youtube", external_ref=ref, duration_s=seconds))
    if person:
        _credit(db, v, person)
    if form:
        db.add(m.ItemCategory(item_id=v.id, category_id=form.id, is_primary=True))
    db.add(m.ItemStats(item_id=v.id, views_30d=10))
    return v


def _collection(db: Session, kind: str, slug: str, title: str, summary: str, price: float | None,
                members: list[m.Item], person: m.Contributor | None = None) -> m.Item:
    c = _item(db, "collection", slug, title, summary)
    db.add(m.Collection(item_id=c.id, kind=kind))
    for n, member in enumerate(members):
        db.add(m.Membership(collection_item_id=c.id, item_id=member.id, display_order=n, is_preview=n == 0))
    if price is not None:
        db.add(m.Price(item_id=c.id, access_model="free" if price == 0 else "purchase", price_inr=price,
                       valid_from=datetime(2026, 1, 1)))
    if person:
        _credit(db, c, person)
    db.add(m.ItemStats(item_id=c.id, views_30d=5))
    picture(db, c, "cover")
    return c


def _more(db: Session, form: m.DimCategory, leela: m.Contributor, birju: m.Contributor,
          classes: list[m.Item]) -> dict[str, m.Item]:
    """One of every other kind of page: Beyond Dance, videos, a free series, an album, a collection, a gallery,
    an article, a product, a page and the mudras."""
    culture = category(db, "temple-arts", "Temple arts", domain="culture", with_page=False)
    temples = a_class(db, "temples-of-tamil-nadu", form=culture, teacher=leela, area="culture", price=999, views=40)
    picture(db, temples, "cover")
    db.add(m.ArtFormQuote(category_id=form.id, contributor_id=leela.id,
                          quote_text="Bharatanatyam is geometry that has learnt to breathe."))

    alarippu = _video(db, "alarippu", "Alarippu", "aqz-KE-bpKQ", 420, leela, form)
    jatiswaram = _video(db, "jatiswaram", "Jatiswaram", "ScMzIvxBSi4", 610, leela, form)
    free = _collection(db, "video_playlist", "first-steps", "First steps in Bharatanatyam",
                       "Five short free lessons to begin.", 0, [alarippu, jatiswaram], leela)

    tracks = []
    for n, name in enumerate(("Mallari", "Thillana in Hindolam")):
        t = _item(db, "media", f"rhythms-{n + 1}", name)
        db.add(m.Media(item_id=t.id, media_type="audio", source="upload", storage_key=f"uploads/2026/12/t{n}.mp3",
                       duration_s=300 + 60 * n))
        tracks.append(t)
    album = _collection(db, "album", "rhythms-of-the-temple", "Rhythms of the temple",
                        "Live recordings for practice.", 499, tracks, birju)
    bundle = _collection(db, "collection", "complete-margam", "The complete margam",
                         "Every class you need, from adavus to tillana.", 9999, classes, leela)

    photos = []
    for n in range(3):
        ph = _item(db, "media", f"festival-{n + 1}", f"Festival {n + 1}", f"On stage, evening {n + 1}")
        db.add(m.Media(item_id=ph.id, media_type="photo", source="upload",
                       storage_key=f"uploads/2026/12/festival-{n + 1}.webp"))
        photos.append(ph)
    _collection(db, "video_gallery", "margam-on-stage", "The margam on stage",
                "A full recital, piece by piece.", None, [alarippu, jatiswaram])
    gallery = _collection(db, "photo_gallery", "december-festival", "December festival",
                          "The students' festival, in pictures.", None, photos)

    article = _item(db, "article", "why-adavus-matter", "Why adavus matter",
                    "Leela Samson on the steps every dancer returns to.")
    db.add(m.Article(item_id=article.id, published_on=datetime(2026, 12, 1).date(), read_minutes=6))
    _body(db, article, "<p>Every dancer returns to the adavus.</p><h2>Practice</h2><p>Ten minutes a day.</p>")
    _credit(db, article, leela)
    picture(db, article, "cover")

    product = _item(db, "product", "practice-ghungroo", "Practice ghungroo", "Brass bells on a cotton pad.")
    db.add(m.Product(item_id=product.id, sku="GH-001"))
    db.add(m.Price(item_id=product.id, access_model="purchase", price_inr=1200, valid_from=datetime(2026, 1, 1)))
    _body(db, product, "<p>Fifty bells on each pad, tied with cotton cords.</p>")
    picture(db, product, "cover")

    page = _item(db, "page", "our-story", "Our story", "How NatyaSutra began.")
    db.add(m.Page(item_id=page.id))
    _body(db, page, "<p>NatyaSutra began in a Chennai studio in 2012.</p>")
    db.commit()

    mudras_from_seed(db)
    return {"temples": temples, "alarippu": alarippu, "free": free, "album": album, "bundle": bundle,
            "gallery": gallery, "article": article, "product": product, "page": page}
