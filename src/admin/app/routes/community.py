"""Community pages: reviews, feedback and certificates."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import community as svc
from app import items
from app.db import get_db
from app.models import Account, Feedback
from app.web import FormData, int_or_none, not_found, page, paginate, posted, require, run

router = APIRouter()

# no Hide any more (review, 2026-12-13): Reject takes a shown review off the site
REVIEW_ACTIONS = {"approve": "feedback.respond", "reject": "feedback.hide"}


@router.get("/reviews", response_class=HTMLResponse)
def reviews_list(request: Request, state: str = "pending", q: str = "", rating: str = "", p: str = "1",
                 me: Account = Depends(require("feedback.view")), db: Session = Depends(get_db)):
    paged = paginate(db, svc.reviews_query(state, q, int_or_none(rating)), p, scalars=False)
    return page(request, "reviews.html", me=me, paged=paged, state=state, q=q, rating=rating,
                counts=svc.review_counts(db), urls=items.item_urls(db, [i for _, i, _ in paged.rows]),
                repeats=svc.repeats(db, [r for r, _, _ in paged.rows]))


@router.post("/reviews/{review_id}/{action}")
def review_moderate(request: Request, review_id: int, action: str, form: FormData = Depends(posted),
                    me: Account = Depends(require("feedback.view")), db: Session = Depends(get_db)):
    from fastapi import HTTPException
    needed = REVIEW_ACTIONS.get(action)
    if needed is None:
        raise not_found("page")
    if needed not in request.state.perms:
        raise HTTPException(status_code=403, detail="You don't have permission to do that to reviews.")
    back = form.get("back") if (form.get("back") or "").startswith("/") else "/reviews"
    return run(request, db, back, lambda: svc.moderate(db, me, review_id, action),
               lambda review: svc.moderated_message(db, review, action))


@router.get("/feedback", response_class=HTMLResponse)
def feedback_list(request: Request, status: str = "new", q: str = "", p: str = "1",
                  me: Account = Depends(require("feedback.view")), db: Session = Depends(get_db)):
    paged = paginate(db, svc.feedback_query(status, q), p)
    return page(request, "feedback_list.html", me=me, paged=paged, status=status, q=q)


def _feedback(db, feedback_id) -> Feedback:
    feedback = db.get(Feedback, feedback_id)
    if feedback is None:
        raise not_found("message")
    return feedback


@router.get("/feedback/{feedback_id}", response_class=HTMLResponse)
def feedback_detail(request: Request, feedback_id: int, me: Account = Depends(require("feedback.view")),
                    db: Session = Depends(get_db)):
    feedback = _feedback(db, feedback_id)
    about = svc.feedback_items(db, feedback.id)
    return page(request, "feedback_detail.html", me=me, feedback=feedback, about=about,
                urls=items.item_urls(db, about),
                sender=db.get(Account, feedback.account_id) if feedback.account_id else None,
                replied_by=db.get(Account, feedback.replied_by) if feedback.replied_by else None)


@router.post("/feedback/{feedback_id}/reply")
def feedback_reply(request: Request, feedback_id: int, form: FormData = Depends(posted),
                   me: Account = Depends(require("feedback.respond")), db: Session = Depends(get_db)):
    feedback = _feedback(db, feedback_id)
    return run(request, db, f"/feedback/{feedback_id}",
               lambda: svc.reply(db, me, feedback, form.get("reply") or "", form.get("send_email") == "1"),
               lambda sent: "Reply sent by email and saved." if sent else "Reply saved.")


@router.post("/feedback/{feedback_id}/status")
def feedback_status(request: Request, feedback_id: int, form: FormData = Depends(posted),
                    me: Account = Depends(require("feedback.hide")), db: Session = Depends(get_db)):
    feedback = _feedback(db, feedback_id)
    return run(request, db, f"/feedback/{feedback_id}",
               lambda: svc.set_feedback_status(db, me, feedback, form.get("status") or ""), "Saved.")


@router.get("/certificates", response_class=HTMLResponse)
def certificates(request: Request, q: str = "", p: str = "1", me: Account = Depends(require("customer.view")),
                 db: Session = Depends(get_db)):
    paged = paginate(db, svc.certificates_query(q), p, scalars=False)
    return page(request, "certificates.html", me=me, paged=paged, q=q,
                urls=items.item_urls(db, [it for _, it, *_ in paged.rows if it is not None]))
