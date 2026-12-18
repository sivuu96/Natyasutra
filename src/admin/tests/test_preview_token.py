"""The signed preview token shared by the admin and the site API (app/preview_token.py)."""

from datetime import datetime

import pytest

from app import preview_token as pt

SECRET = "k" * 32


def test_a_token_carries_who_until_when_and_the_moment():
    tok = pt.make(SECRET, 12, seconds=600, at=datetime(2027, 1, 1, 9, 30, 45), now=1000)
    grant = pt.read(SECRET, tok, now=1500)
    assert grant == pt.Grant(12, 1600, datetime(2027, 1, 1, 9, 30))
    assert pt.read(SECRET, pt.make(SECRET, 3, now=0), now=1).at is None


@pytest.mark.parametrize("change", [
    lambda t: t[:-2] + ("AA" if not t.endswith("AA") else "BB"),       # signature changed
    lambda t: t.replace("v1.", "v2.", 1),                                # unknown version
    lambda t: t + ".x",                                                  # extra part
    lambda t: "",
    lambda t: "x" * 2000,
])
def test_a_changed_token_is_refused(change):
    with pytest.raises(pt.BadToken):
        pt.read(SECRET, change(pt.make(SECRET, 1)))


def test_a_token_with_a_changed_payload_is_refused():
    head, _, sig = pt.make(SECRET, 1).split(".")
    payload = pt._b64(b'{"by":1,"exp":99999999999}')
    forged = f"{head}.{payload}.{sig}"
    with pytest.raises(pt.BadToken, match="not valid"):
        pt.read(SECRET, forged)


def test_an_expired_token_or_another_secret_is_refused():
    tok = pt.make(SECRET, 1, seconds=60, now=0)
    with pytest.raises(pt.BadToken, match="expired"):
        pt.read(SECRET, tok, now=61)
    with pytest.raises(pt.BadToken, match="not valid"):
        pt.read("z" * 32, tok, now=1)


def test_a_short_or_missing_secret_makes_and_reads_nothing():
    with pytest.raises(ValueError):
        pt.make("short", 1)
    with pytest.raises(pt.BadToken, match="not set up"):
        pt.read("", "v1.a.b")
    with pytest.raises(ValueError):
        pt.make(SECRET, 1, seconds=pt.MAX_SECONDS + 1)
