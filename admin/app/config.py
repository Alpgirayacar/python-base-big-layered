"""Panel settings, read only from ADMIN_* environment variables."""

from typing import Annotated

from pydantic import AnyHttpUrl, Field, SecretStr, StringConstraints, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

MIB = 1024 * 1024

# scheme://host[:port] and nothing else: it is written into the CSP, so no path, space or ";".
ORIGIN_PATTERN = r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?$"
Origin = Annotated[str, StringConstraints(pattern=ORIGIN_PATTERN)]


class ConfigurationError(RuntimeError):
    """Raised at start-up when settings are missing or invalid (names only, never values)."""


class Settings(BaseSettings):
    # env_ignore_empty: an empty value (`X=` in .env, `${X:-}` in compose) counts as not set.
    model_config = SettingsConfigDict(
        env_prefix="ADMIN_", extra="ignore", frozen=True, env_ignore_empty=True
    )

    # Shown in the panel's brand slot and page titles (no logo: the template stays site-free).
    app_name: str = Field(default="pybase", min_length=1, max_length=60)
    # Signs the session cookie (which holds the backend tokens): long and random.
    secret_key: SecretStr = Field(min_length=32)
    # The backend's base address without /api/v1, e.g. http://backend:8000.
    backend_api_url: AnyHttpUrl
    # The panel's own public address; Google returns to <public_url>/login/google/callback.
    public_url: AnyHttpUrl
    # An OAuth client of type "Web application" in Google Cloud. Unset: no Google sign-in.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Local only: sign in without Google (the backend must allow it too).
    dev_login: bool = False
    # Local development over plain http sets this to false.
    secure_cookies: bool = True
    # Where uploaded files are served from (file store or CDN); allowed in CSP img-src/media-src.
    media_origin: Origin | None = None
    # The largest upload the panel accepts (MiB); larger requests are refused before reading.
    upload_max_mb: int = Field(default=100, ge=1, le=2000)

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def api_base(self) -> str:
        return str(self.backend_api_url).rstrip("/") + "/api/v1"

    @property
    def max_content_length(self) -> int:
        # One MiB on top of the file for the other form fields.
        return self.upload_max_mb * MIB + MIB


def check_safe(settings: Settings) -> None:
    """The developer sign-in never runs on a panel served over https (production)."""
    if settings.dev_login and str(settings.public_url).startswith("https://"):
        raise ConfigurationError(
            "ADMIN_DEV_LOGIN must be false when ADMIN_PUBLIC_URL is https (production)"
        )


def load_settings() -> Settings:
    try:
        settings = Settings()
    except ValidationError as exc:
        names = sorted(
            {"ADMIN_" + str(error["loc"][0]).upper() for error in exc.errors(include_input=False)}
        )
        raise ConfigurationError("Missing or invalid settings: " + ", ".join(names)) from None
    check_safe(settings)
    return settings
