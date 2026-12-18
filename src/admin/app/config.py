from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables, or from a local .env file for development."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # MySQL 8, InnoDB, utf8mb4. Example: mysql+pymysql://admin:secret@db-host:3306/natyasutra
    database_url: str = "mysql+pymysql://natya:natya@localhost:3306/natyasutra"

    # Signs session cookies and keys the PIN hashes. Must be long and random in production.
    secret_key: str = "dev-only-change-me"

    app_env: str = "development"  # "production" turns on strict checks

    # PIN sign-in
    pin_ttl_minutes: int = 10
    pin_max_attempts: int = 5

    # Email. Leave smtp_host empty only in development: the PIN is then printed to the log.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "NatyaAI Team <natyaaiteam@gmail.com>"

    # Session cookie: secure in production (HTTPS only).
    session_hours: int = 8

    # Encrypts bank account numbers (usr_bank_accounts.account_number_enc). A Fernet key: generate one
    # with  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Keep it outside the database and its backups. Without it, in production, bank details can't be
    # added or shown. Losing it means the stored numbers can't be read again.
    bank_data_key: str = ""

    # Pictures uploaded from the admin (app/uploads.py). MEDIA_BUCKET: the S3 bucket's name; the
    # server's AWS role gives access, so no key is set here. Empty on a developer's machine: a folder
    # (MEDIA_DIR, default admin/.media) stands in. Empty in production: uploads are off.
    media_bucket: str = ""
    media_region: str = "ap-southeast-1"
    media_dir: str = ""

    # The public site API (src/api), read for the page layouts' preview, and the public website, for "Open on the
    # site" links. Empty SITE_API_URL: the preview is off (the layouts can still be edited).
    site_api_url: str = ""
    site_url: str = "https://www.natyasutra.com"
    # Signs preview links, so the team can see drafts on the website (app/preview_token.py). The site API must have
    # the same value as SITE_API_PREVIEW_SECRET. At least 32 random characters; empty: previews show live pages only.
    preview_secret: str = ""

    @property
    def cookie_secure(self) -> bool:
        return self.app_env == "production"

    def check(self) -> None:
        """Refuse to start in production with unsafe settings."""
        if self.app_env != "production":
            return
        problems = []
        if self.secret_key == "dev-only-change-me" or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be set to a random value of at least 32 characters")
        if not self.smtp_host:
            problems.append("SMTP_HOST must be set, or PINs cannot be emailed")
        if problems:
            raise RuntimeError("Unsafe production settings: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
