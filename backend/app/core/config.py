"""Application settings, read only from environment variables (docs/security.md, Secrets)."""

from typing import Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "production"]
MIN_SECRET_LENGTH = 32


class ConfigurationError(RuntimeError):
    """Raised at startup when required settings are missing or invalid.

    The message names the settings, never their values.
    """


class Settings(BaseSettings):
    # env_ignore_empty: an empty value (`X=` in .env, `${X:-}` in compose) counts as not set.
    model_config = SettingsConfigDict(extra="ignore", frozen=True, env_ignore_empty=True)

    app_name: str = "pybase"
    environment: Environment = "local"
    database_url: str
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- tokens (docs/security.md, AuthN) ---
    # Signs our own access tokens (HS256). At least 32 random bytes: scripts/set_env.py --security.
    jwt_secret: SecretStr
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=90)
    # Callers that are not people: the public site sends this key in X-Api-Key.
    site_api_key: SecretStr
    # Google sign-in: the OAuth client ids whose ID tokens we accept (comma-separated: the panel's
    # web client now, mobile clients later). Empty: Google sign-in is refused.
    google_client_ids: str = ""
    # Local only: POST /auth/dev-login signs in as a super admin without Google.
    auth_dev_login: bool = False
    # The first super admins (comma-separated), added at start-up only while there is no user.
    initial_superadmins: str = ""

    # --- file store ---
    storage_backend: Literal["s3", "local"] = "s3"
    storage_endpoint_url: str | None = None
    storage_access_key: SecretStr | None = None
    storage_secret_key: SecretStr | None = None
    storage_bucket: str = "pybase"
    storage_region: str = "auto"
    storage_local_dir: str = "/data/files"
    # Where browsers read stored files; file url = this + "/" + key.
    storage_public_base_url: str = "http://127.0.0.1:8333/pybase"
    image_max_mb: int = Field(default=5, ge=1, le=50)
    audio_max_mb: int = Field(default=100, ge=1, le=2000)
    document_max_mb: int = Field(default=20, ge=1, le=200)

    # --- content ---
    # The public site's path prefix of an article, for the redirect written when a slug changes.
    article_path_prefix: str = "/articles"

    # --- contact form captcha (Cloudflare Turnstile). Unset: not checked (a warning is logged).
    turnstile_secret_key: SecretStr | None = None

    # --- visitor numbers (docs/decisions/0002): Cloudflare Web Analytics over its GraphQL API.
    # The token needs "Account > Account Analytics > Read". Without all three the panel says how
    # to turn it on and the daily history task does not start.
    cloudflare_api_token: SecretStr | None = None
    cloudflare_account_id: str = ""
    cloudflare_web_analytics_site_tag: str = ""

    # --- API ---
    api_docs_enabled: bool = False
    # Requests per minute per client address on the sign-in endpoints.
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)

    @model_validator(mode="after")
    def _check_secrets(self) -> Settings:
        for name in ("jwt_secret", "site_api_key"):
            value: SecretStr = getattr(self, name)
            if len(value.get_secret_value()) < MIN_SECRET_LENGTH:
                raise ValueError(f"{name} is too short")
        if self.environment == "production" and (self.auth_dev_login or self.api_docs_enabled):
            raise ValueError("auth_dev_login and api_docs_enabled must be off in production")
        return self

    @property
    def google_client_id_list(self) -> list[str]:
        return [part.strip() for part in self.google_client_ids.split(",") if part.strip()]

    @property
    def cloudflare_configured(self) -> bool:
        """An empty CLOUDFLARE_API_TOKEN= line is no token: the panel then says how to turn it on
        instead of showing Cloudflare refusing an empty key."""
        token = self.cloudflare_api_token
        return bool(
            token is not None
            and token.get_secret_value().strip()
            and self.cloudflare_account_id.strip()
            and self.cloudflare_web_analytics_site_tag.strip()
        )

    @property
    def initial_superadmin_list(self) -> list[str]:
        return [
            part.strip().lower() for part in self.initial_superadmins.split(",") if part.strip()
        ]


def load_settings() -> Settings:
    """Build settings from the environment or fail with the names of the bad settings."""
    try:
        return Settings()
    except ValidationError as exc:
        names = sorted(
            {str(error["loc"][0]).upper() if error["loc"] else "SETTINGS" for error in exc.errors()}
        )
        # `from None` drops the original exception, whose text may contain the values.
        raise ConfigurationError("Missing or invalid settings: " + ", ".join(names)) from None
