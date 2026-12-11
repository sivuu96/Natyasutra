"""Reviews, feedback and certificates.

- A review shows on the site only once approved. Rejecting keeps it, hidden. Hiding an approved
  review sets deleted_at, and can be undone.
- Feedback is answered by email when the sender left an address. The reply is stored with who sent
  it and when.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import mailer
from app.content import ValidationError
from app.models import Account, CertificateDownload, Feedback, FeedbackItem, Item, Order, RatingReview
from app.web import audit


def reviews_query(state: str = "pending", q: str = "", rating: int | None = None, item_id: int | None = None):
    stmt = (select(RatingReview, Item, Account).join(Item, Item.id == RatingReview.item_id)
            .join(Account, Account.id == RatingReview.account_id))
    if state == "hidden":
        stmt = stmt.where(RatingReview.deleted_at.is_not(None))
    else:
        stmt = stmt.where(RatingReview.deleted_at.is_(None))
        if state in ("pending", "approved", "rejected"):
            stmt = stmt.where(RatingReview.moderation_status == state)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Item.title.like(like), RatingReview.review_text.like(like), Account.email.like(like)))
    if rating:
        stmt = stmt.where(RatingReview.rating == rating)
    if item_id:
        stmt = stmt.where(RatingReview.item_id == item_id)
    return stmt.order_by(RatingReview.created_at.asc() if state == "pending" else RatingReview.created_at.desc())


def review_counts(db: Session) -> dict[str, int]:
    counts = dict(db.execute(select(RatingReview.moderation_status, func.count())
                             .where(RatingReview.deleted_at.is_(None)).group_by(RatingReview.moderation_status)).all())
    counts["hidden"] = db.execute(select(func.count()).select_from(RatingReview)
                                  .where(RatingReview.deleted_at.is_not(None))).scalar_one()
    return counts


def rating_summary(db: Session, item_id: int, status: str = "approved") -> tuple[int, float | None]:
    """(how many, their average rating) of the item's shown reviews in this state: 'approved' (what the
    site shows) or 'pending' (waiting for approval)."""
    count, average = db.execute(select(func.count(), func.avg(RatingReview.rating)).where(
        RatingReview.item_id == item_id, RatingReview.moderation_status == status,
        RatingReview.deleted_at.is_(None))).one()
    return count, (float(average) if average is not None else None)


def repeats(db: Session, reviews: list[RatingReview]) -> dict[int, tuple[int, int]]:
    """For a review that is one of several by the same person for the same thing: (which one it is,
    oldest first, and how many there are), counting the ones not hidden. The old site let people send
    the same review again and again (review, 2026-12-12)."""
    pairs = {(r.account_id, r.item_id) for r in reviews}
    if not pairs:
        return {}
    found: dict[tuple[int, int], list[int]] = {}
    for review_id, account_id, item_id in db.execute(
            select(RatingReview.id, RatingReview.account_id, RatingReview.item_id)
            .where(RatingReview.deleted_at.is_(None),
                   RatingReview.account_id.in_({a for a, _ in pairs}), RatingReview.item_id.in_({i for _, i in pairs}))
            .order_by(RatingReview.created_at, RatingReview.id)):
        if (account_id, item_id) in pairs:
            found.setdefault((account_id, item_id), []).append(review_id)
    marks = {}
    for ids in found.values():
        if len(ids) > 1:
            for n, review_id in enumerate(ids, 1):
                marks[review_id] = (n, len(ids))
    return marks


def save_review(db: Session, account: Account, item: Item, rating: int, text_value: str | None) -> RatingReview:
    """A customer's review of something. One per person per thing: if they have reviewed it before, their
    newest review is replaced and waits for approval again, so copies never pile up (review, 2026-12-12).
    The database refuses a second one too (049_one_review_per_person.sql)."""
    if not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValidationError("Choose from 1 to 5 stars.")
    text_value = (text_value or "").strip() or None
    review = db.execute(select(RatingReview).where(
        RatingReview.account_id == account.id, RatingReview.item_id == item.id, RatingReview.deleted_at.is_(None))
        .order_by(RatingReview.created_at.desc(), RatingReview.id.desc())).scalars().first()
    if review is None:
        review = RatingReview(account_id=account.id, item_id=item.id)
        db.add(review)
    review.rating, review.review_text, review.moderation_status = rating, text_value, "pending"
    review.moderated_by = review.moderated_at = None
    review.created_at = datetime.utcnow()
    db.commit()
    return review


MODERATED = {"approve": "Approved", "reject": "Rejected", "hide": "Hidden", "restore": "Brought back"}
SHOWS = {"approve": "It shows on the site.", "reject": "It won't show on the site.", "hide": "It no longer shows on the site.",
         "restore": ""}


def moderated_message(db: Session, review: RatingReview, action: str) -> str:
    """What a moderation did, naming the review, so each click shows a change even when the next review
    in the list looks the same."""
    author = db.get(Account, review.account_id)
    item = db.get(Item, review.item_id)
    waiting = db.execute(select(func.count()).select_from(RatingReview).where(
        RatingReview.moderation_status == "pending", RatingReview.deleted_at.is_(None))).scalar_one()
    who = author.email if author else "a customer"
    return " ".join(part for part in (
        f"{MODERATED[action]}: {who}'s review of {item.title if item else 'an item'}.", SHOWS[action],
        f"{waiting} still waiting." if waiting else "Nothing is waiting now.") if part)


def moderate(db: Session, actor: Account, review_id: int, action: str) -> RatingReview:
    review = db.get(RatingReview, review_id)
    if review is None:
        raise ValidationError("That review could not be found.")
    before = {"status": review.moderation_status, "hidden": review.deleted_at is not None}
    if action == "approve":
        review.moderation_status, review.deleted_at = "approved", None
    elif action == "reject":
        review.moderation_status = "rejected"
    elif action == "hide":
        review.deleted_at = datetime.utcnow()
    elif action == "restore":
        if review.legacy_id is None and db.execute(select(RatingReview.id).where(
                RatingReview.account_id == review.account_id, RatingReview.item_id == review.item_id,
                RatingReview.legacy_id.is_(None), RatingReview.deleted_at.is_(None),
                RatingReview.id != review.id)).first():
            raise ValidationError("This person has another review of this that is not hidden. "
                                  "Only one can be kept: hide that one first.")
        review.deleted_at = None
    else:
        raise ValidationError("Unknown action.")
    review.moderated_by, review.moderated_at = actor.id, datetime.utcnow()
    audit(db, actor, f"review.{action}", "review", review.id, before=before,
          after={"status": review.moderation_status, "hidden": review.deleted_at is not None})
    db.commit()
    return review


def feedback_query(status: str = "new", q: str = ""):
    stmt = select(Feedback)
    if status:
        stmt = stmt.where(Feedback.status == status)
    else:
        stmt = stmt.where(Feedback.status != "deleted")
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Feedback.name.like(like), Feedback.email.like(like), Feedback.comments.like(like),
                              Feedback.suggestion.like(like)))
    return stmt.order_by(Feedback.created_at.desc(), Feedback.id.desc())


def feedback_items(db: Session, feedback_id: int) -> list[Item]:
    return list(db.execute(select(Item).join(FeedbackItem, FeedbackItem.item_id == Item.id)
                           .where(FeedbackItem.feedback_id == feedback_id)).scalars())


def reply(db: Session, actor: Account, feedback: Feedback, text_value: str, send_email: bool) -> bool:
    text_value = (text_value or "").strip()
    if not text_value:
        raise ValidationError("Write the reply.")
    if len(text_value) > 5000:
        raise ValidationError("The reply is too long. Keep it under 5,000 characters.")
    feedback.reply_text, feedback.replied_by, feedback.replied_at = text_value, actor.id, datetime.utcnow()
    feedback.status = "replied"
    sent = False
    if send_email and feedback.email:
        mailer.send_text(feedback.email, "Reply to your feedback to NatyaSutra",
                         f"Dear {feedback.name or 'friend'},\n\n{text_value}\n\nWith regards,\nThe NatyaSutra team")
        sent = True
    audit(db, actor, "feedback.reply", "feedback", feedback.id, after={"emailed": sent})
    db.commit()
    return sent


def set_feedback_status(db: Session, actor: Account, feedback: Feedback, status: str) -> None:
    if status not in ("new", "closed", "deleted"):
        raise ValidationError("Unknown status.")
    before = feedback.status
    feedback.status = status
    audit(db, actor, f"feedback.{status}", "feedback", feedback.id, before={"status": before})
    db.commit()


def certificates_query(q: str = ""):
    stmt = (select(CertificateDownload, Account, Order).join(Account, Account.id == CertificateDownload.account_id)
            .outerjoin(Order, Order.id == CertificateDownload.order_id))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Account.email.like(like), CertificateDownload.name_on_certificate.like(like)))
    return stmt.order_by(CertificateDownload.downloaded_at.desc())
