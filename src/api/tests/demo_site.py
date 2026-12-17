"""A small, believable site: two dance forms, two gurus, classes with pictures, lessons, a trailer and reviews,
a workshop to come. Used for the website's fixtures (test_web_fixtures.py) and by tools/demo_api.py, which serves
it so the website can be run end to end without the real database."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app import models as m
from conftest import a_class, category, guru, picture, review

SECTIONS = {
    "what_you_learn": "<ul><li>The eight basic adavus, step by step</li><li>Araimandi and how to hold it</li>"
                      "<li>Counting in tisra and chatusra nadai</li></ul>",
    "requirements": "<p>Complete beginners. Wear clothes you can sit low in.</p>",
    "includes": "<ul><li>12 recorded lessons</li><li>A practice sheet for each lesson</li></ul>",
}
LESSONS = [("Namaskaram", 540, True), ("Tatta adavu", 1260, False), ("Natta adavu", 1500, False),
           ("Visharu adavu", 1380, False)]


def build(db: Session) -> dict[str, m.Item]:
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
        lesson = m.Item(kind="video", slug=f"adavus-{n + 1}", title=title, status="published", visibility="public",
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
    return {"adavus": adavus, "margam": margam, "tatkar": tatkar, "workshop": workshop}
