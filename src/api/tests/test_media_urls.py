"""A stored picture key becomes a CDN address; keys with spaces or accents are encoded, paths are refused."""
from datetime import datetime

from site_api.content import Ctx


def ctx() -> Ctx:
    return Ctx(db=None, now=datetime(2026, 12, 19), media_base_url="https://media.example.com", routes={})


def test_a_key_with_a_space_is_encoded_in_the_url():
    out = ctx().picture("legacy/gallery/my photo.jpg")
    assert out is not None
    assert out.url == "https://media.example.com/legacy/gallery/my%20photo.jpg"
    assert out.key == "legacy/gallery/my photo.jpg"


def test_a_key_with_an_accent_is_encoded_in_the_url():
    out = ctx().picture("legacy/gallery/café.jpg")
    assert out.url == "https://media.example.com/legacy/gallery/caf%C3%A9.jpg"


def test_paths_and_url_breaking_characters_are_refused():
    for bad in ["/legacy/a.jpg", "legacy/../a.jpg", "legacy/a?b.jpg", "legacy/a#b.jpg", "legacy/a\\b.jpg",
                "legacy//a.jpg", "legacy/a.jpg "]:
        assert ctx().picture(bad) is None, bad
