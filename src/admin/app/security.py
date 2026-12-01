"""PIN generation and checking, CSRF tokens and privacy-safe IP hashing."""

import hashlib
import hmac
import secrets

from app.config import get_settings


def generate_pin() -> str:
    """A 6-digit PIN with a uniform random value (no leading-zero bias)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_pin(account_id: int, pin: str) -> str:
    """Keyed hash of the PIN, bound to the account so one PIN can't unlock another account.

    The PIN itself is never stored. Only this digest is.
    """
    key = get_settings().secret_key.encode()
    message = f"pin:{account_id}:{pin}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def pin_matches(account_id: int, pin: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_pin(account_id, pin), stored_hash)


def ip_hash(ip: str | None) -> str | None:
    """A salted hash of the IP, so logs can show repeated attempts without storing the address."""
    if not ip:
        return None
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"ip:{ip}".encode(), hashlib.sha256).hexdigest()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_matches(expected: str | None, given: str | None) -> bool:
    if not expected or not given:
        return False
    return hmac.compare_digest(expected, given)
