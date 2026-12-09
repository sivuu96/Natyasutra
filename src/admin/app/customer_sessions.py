"""Where a customer is signed in on the site: one machine at a time (030, review of 2026-12-09).

The site signs customers in; the admin sees and ends their sessions. Both use this module, so the
rule lives in one place and in the shared database:

- start() is called by the site when a customer signs in. It makes a random token for the site's
  cookie and keeps only its SHA-256. With the rule on (cfg_setting one_device_sign_in, on unless
  switched off in Settings > Lists), the customer's other sessions end: the newest sign-in wins, so
  a lost or old machine never locks anyone out.
- find() is called by the site on each request: the session for a cookie's token, or None when it was
  ended (signed out, signed in elsewhere, or signed out by staff).
- end_by_staff() is the admin's "Sign out" on Customers > Sign-ins.

Admin staff are not limited by this rule: they sign in to the admin separately.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.content import ValidationError
from app.models import Account, CustomerSession, Setting
from app.web import audit

SETTING = "one_device_sign_in"
END_REASONS = {"signed_out": "Signed out", "newer_sign_in": "Signed in on another machine",
               "staff": "Signed out by staff", "expired": "Timed out"}


def _now() -> datetime:
    return datetime.utcnow()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def one_device(db: Session) -> bool:
    """Whether a customer may be signed in on only one machine. On unless switched off."""
    setting = db.get(Setting, SETTING)
    return setting is None or setting.int_value is None or bool(setting.int_value)


def set_one_device(db: Session, actor: Account, on: bool) -> None:
    setting = db.get(Setting, SETTING) or Setting(code=SETTING)
    before = one_device(db)
    setting.int_value, setting.updated_by, setting.updated_at = int(on), actor.id, _now()
    db.add(setting)
    audit(db, actor, "setting.update", "setting", None, before={SETTING: before}, after={SETTING: on})
    db.commit()


def active_query(account_id: int):
    return (select(CustomerSession).where(CustomerSession.account_id == account_id,
                                          CustomerSession.ended_at.is_(None))
            .order_by(CustomerSession.last_seen_at.desc(), CustomerSession.id.desc()))


def _end(session: CustomerSession, reason: str, by: int | None = None) -> None:
    session.ended_at, session.end_reason, session.ended_by = _now(), reason, by


def start(db: Session, account_id: int, user_agent: str | None = None, ip: str | None = None) -> str:
    """Sign a customer in. Returns the token for the site's cookie (only its hash is stored)."""
    if one_device(db):
        for other in db.execute(active_query(account_id)).scalars():
            _end(other, "newer_sign_in")
    token = secrets.token_urlsafe(32)
    db.add(CustomerSession(account_id=account_id, token_hash=hash_token(token),
                           user_agent=(user_agent or "")[:255] or None, ip=(ip or "")[:45] or None,
                           started_at=_now(), last_seen_at=_now()))
    db.commit()
    return token


def find(db: Session, token: str | None) -> CustomerSession | None:
    """The signed-in session for a cookie's token, or None if it was ended. Notes when it was last used."""
    if not token:
        return None
    session = db.execute(select(CustomerSession).where(CustomerSession.token_hash == hash_token(token))).scalar_one_or_none()
    if session is None or session.ended_at is not None:
        return None
    session.last_seen_at = _now()
    db.commit()
    return session


def sign_out(db: Session, token: str | None) -> None:
    """The customer signs out on this machine."""
    session = find(db, token)
    if session is not None:
        _end(session, "signed_out")
        db.commit()


def end_by_staff(db: Session, actor: Account, account_id: int, session_id: int) -> None:
    session = db.get(CustomerSession, session_id)
    if session is None or session.account_id != account_id:
        raise ValidationError("That sign-in is not this customer's.")
    if session.ended_at is not None:
        raise ValidationError("That machine is already signed out.")
    _end(session, "staff", actor.id)
    audit(db, actor, "customer.sign_out", "account", account_id,
          after={"session": session.id, "browser": session.user_agent})
    db.commit()


def sessions_for(db: Session, account_id: int, limit: int = 20) -> tuple[list[CustomerSession], list[CustomerSession]]:
    """(signed in now, recently ended) for a customer."""
    current = list(db.execute(active_query(account_id)).scalars())
    ended = list(db.execute(select(CustomerSession).where(CustomerSession.account_id == account_id,
                                                          CustomerSession.ended_at.is_not(None))
                            .order_by(CustomerSession.ended_at.desc(), CustomerSession.id.desc())
                            .limit(limit)).scalars())
    return current, ended
