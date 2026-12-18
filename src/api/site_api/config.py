"""Settings, from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SITE_API_", extra="ignore")

    # A MySQL user that can only read is enough, and safer: the API never writes.
    # Example: mysql+pymysql://site_read:secret@db-host:3306/natyasutra
    database_url: str = "mysql+pymysql://natya:natya@localhost:3306/natyasutra"

    # Where the site's pictures are served from (the CDN in front of the uploads bucket). A stored picture's
    # key is added to it: {media_base_url}/{key}.
    media_base_url: str = "https://media.natyasutra.com"

    # The website's addresses that may call the API from a browser. Server-side rendering needs none.
    cors_origins: list[str] = []

    # Seconds a page without a visit may be cached by the CDN and browsers.
    cache_seconds: int = 60

    # Checks the admin's signed preview links (app/preview_token.py): the same value as the admin's PREVIEW_SECRET,
    # at least 32 characters. Empty: previews are off and a preview link is refused.
    preview_secret: str = ""

    # Who the visitor is (site_api/intent.py). "none": nobody is known, every visitor gets the baseline page.
    # "mock": six made-up visitor states, chosen by visit_id, to try personalisation on a test site or the demo.
    # Never "mock" on the live site: anyone could pick a state.
    intent: str = "none"


@lru_cache
def get_settings() -> Settings:
    return Settings()
