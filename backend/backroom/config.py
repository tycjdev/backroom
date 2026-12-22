from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables prefixed BACKROOM_."""

    model_config = SettingsConfigDict(env_prefix="BACKROOM_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres@localhost:5432/backroom"
    base_url: str = "http://localhost:8080"
    # Cookies are marked Secure when the base URL is https.
    session_days: int = 14
    demo_mode: bool = False
    log_level: str = "INFO"
    log_json: bool = True
    sentry_dsn: str | None = None
    static_dir: str | None = None
    agent_dir: str | None = None  # where the built agent binaries live, served at /api/v1/agent/downloads
    timezone: str = "Asia/Manila"

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "backroom@localhost"
    smtp_starttls: bool = True

    imap_host: str | None = None
    imap_port: int = 993
    imap_user: str | None = None
    imap_password: str | None = None
    imap_folder: str = "INBOX"
    imap_authserv_id: str | None = None  # whose Authentication-Results header to believe; "*" takes the top one

    @property
    def cookie_secure(self) -> bool:
        return self.base_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
