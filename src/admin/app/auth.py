"""Sign-in by email address and a 6-digit PIN.

Rules:
- Only accounts with an active admin or superadmin role can sign in.
- The response to a PIN request never says whether the address exists, so the form
  can't be used to find out who has an account.
- A PIN expires after PIN_TTL_MINUTES, and only one unused PIN is valid at a time.
- After PIN_MAX_ATTEMPTS wrong entries the PIN is locked. A new one is needed.
- Every step is written to log_login_attempts, with a hashed IP.
"""

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import mailer
from app.config import get_settings
from app.models import Account, AccountRole, LoginAttempt, LoginPin
from app.security import generate_pin, hash_pin, ip_hash, pin_matches

ADMIN_ROLES = ("admin", "superadmin")


def _now() -> datetime:
    return datetime.utcnow()


def normalise_email(email: str) -> str:
    return (email or "").strip().lower()


def is_admin(db: Session, account: Account) -> bool:
    return db.execute(
        select(AccountRole.role).where(
            AccountRole.account_id == account.id,
            AccountRole.revoked_at.is_(None),
            AccountRole.role.in_(ADMIN_ROLES),
        )
    ).first() is not None


def _log(db: Session, outcome: str, email: str, account_id: int | None,
         ip: str | None, user_agent: str | None) -> None:
    db.add(LoginAttempt(
        account_id=account_id,
        identifier_tried=email[:255] if email else None,
        outcome=outcome,
        ip_hash=ip_hash(ip),
        user_agent=(user_agent or "")[:255] or None,
        created_at=_now(),
    ))


def request_pin(db: Session, email: str, ip: str | None, user_agent: str | None) -> None:
    """Create and email a PIN if the address belongs to an active admin. Says nothing either way."""
    email = normalise_email(email)
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None:
        _log(db, "unknown_account", email, None, ip, user_agent)
        db.commit()
        return
    if account.status != "active":
        _log(db, "suspended", email, account.id, ip, user_agent)
        db.commit()
        return
    if not is_admin(db, account):
        _log(db, "not_admin", email, account.id, ip, user_agent)
        db.commit()
        return

    now = _now()
    # Any earlier unused PIN is void once a new one is sent.
    db.execute(update(LoginPin).where(LoginPin.account_id == account.id, LoginPin.used_at.is_(None))
               .values(used_at=now))
    pin = generate_pin()
    db.add(LoginPin(
        account_id=account.id,
        pin_hash=hash_pin(account.id, pin),
        attempts=0,
        created_at=now,
        expires_at=now + timedelta(minutes=get_settings().pin_ttl_minutes),
    ))
    _log(db, "pin_sent", email, account.id, ip, user_agent)
    db.commit()
    try:
        mailer.send_pin(account.email, pin)
    except Exception:
        # The PIN row is already stored, but the email never went out. Void it, then let the
        # error page show, so nobody is left with a code they never received.
        db.execute(update(LoginPin).where(LoginPin.account_id == account.id,
                                          LoginPin.used_at.is_(None)).values(used_at=_now()))
        db.commit()
        raise


def verify_pin(db: Session, email: str, pin: str, ip: str | None,
               user_agent: str | None) -> Account | None:
    """Return the signed-in account when the PIN is right, otherwise None."""
    email = normalise_email(email)
    pin = (pin or "").strip()
    account = db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
    if account is None or account.status != "active" or not is_admin(db, account):
        _log(db, "unknown_account", email, account.id if account else None, ip, user_agent)
        db.commit()
        return None

    now = _now()
    record = db.execute(
        select(LoginPin).where(LoginPin.account_id == account.id, LoginPin.used_at.is_(None))
        .order_by(LoginPin.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    if record is None or record.expires_at < now:
        if record is not None:
            record.used_at = now
        _log(db, "pin_expired", email, account.id, ip, user_agent)
        db.commit()
        return None
    if record.attempts >= get_settings().pin_max_attempts:
        _log(db, "pin_locked", email, account.id, ip, user_agent)
        db.commit()
        return None

    if not (len(pin) == 6 and pin.isdigit() and pin_matches(account.id, pin, record.pin_hash)):
        record.attempts += 1
        outcome = "pin_locked" if record.attempts >= get_settings().pin_max_attempts else "pin_wrong"
        _log(db, outcome, email, account.id, ip, user_agent)
        db.commit()
        return None

    record.used_at = now
    account.last_login_at = now
    _log(db, "pin_ok", email, account.id, ip, user_agent)
    db.commit()
    return account
