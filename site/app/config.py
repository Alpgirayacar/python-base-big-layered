"""Site settings from the environment (prefix SITE_). Secrets are SecretStr: never logged."""

from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: an empty value (`X=` in .env, `${X:-}` in compose) counts as not set.
    model_config = SettingsConfigDict(env_prefix="SITE_", extra="ignore", env_ignore_empty=True)

    # The backend's base URL (without /api/v1), e.g. http://backend:8000.
    api_base_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8000")
    # Sent as X-Api-Key; the backend answers this key with published content only.
    api_key: SecretStr
    # The site's public address: canonical links, sitemap, robots.txt.
    public_base_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8080")
    # HMAC salt for visitor hashes (view counting) and, domain-separated, the CSRF tokens.
    view_salt: SecretStr
    # Origin of the file store (images, audio, documents); opened in the CSP img-src/media-src.
    media_origin: str = ""
    # Cloudflare Turnstile site key for the contact form; unset means no captcha widget.
    turnstile_site_key: str = ""
    # Visits and page views are counted by Cloudflare Web Analytics (docs/decisions/0002). Its
    # "automatic setup" puts Cloudflare's beacon script into every page; on: the CSP lets that
    # script and its reports through. Off: the CSP blocks it and Cloudflare counts nothing.
    cloudflare_web_analytics_beacon: bool = False

    @field_validator("media_origin")
    @classmethod
    def _origin_only(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value:
            return ""
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.path:
            raise ValueError("media_origin must be an origin such as https://files.example.com")
        return value

    @field_validator("view_salt")
    @classmethod
    def _long_salt(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 16:
            raise ValueError("view_salt must be at least 16 characters")
        return value

    @property
    def api_base(self) -> str:
        return str(self.api_base_url).rstrip("/")

    @property
    def public_base(self) -> str:
        """The public base URL without a trailing slash."""
        return str(self.public_base_url).rstrip("/")

    @property
    def public_host(self) -> str:
        return (urlsplit(self.public_base).hostname or "").lower()

    @property
    def secure_cookies(self) -> bool:
        return self.public_base.startswith("https://")
