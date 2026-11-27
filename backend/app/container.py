"""Composition root: the one place that picks concrete implementations from the settings."""

import logging

from app.core.clock import Clock
from app.core.config import Settings
from app.integrations.captcha import CaptchaVerifier, DisabledCaptcha, TurnstileVerifier
from app.integrations.cloudflare import CachedCloudflare, CloudflareAnalyticsClient
from app.integrations.identity import GoogleIdTokenVerifier
from app.integrations.storage import FileStorage
from app.integrations.storage.local import LocalFileStorage
from app.integrations.storage.s3 import S3FileStorage
from app.repositories.base import Database
from app.service.auth import AccessTokenService
from app.service.documents import DocumentImporter
from app.service.files.validators import (
    MB,
    AudioValidator,
    DocumentValidator,
    ImageValidator,
    ValidatorRegistry,
)
from app.service.registry import Dependencies, ServiceContainer
from app.service.text import HtmlSanitizer, SlugGenerator

logger = logging.getLogger("app.container")


def build_storage(settings: Settings) -> FileStorage | None:
    if settings.storage_backend == "local":
        return LocalFileStorage(settings.storage_local_dir)
    if not (
        settings.storage_endpoint_url
        and settings.storage_access_key
        and settings.storage_secret_key
    ):
        logger.warning("file store not configured: uploads answer 503")
        return None
    return S3FileStorage(
        endpoint_url=settings.storage_endpoint_url,
        access_key=settings.storage_access_key.get_secret_value(),
        secret_key=settings.storage_secret_key.get_secret_value(),
        bucket=settings.storage_bucket,
        region=settings.storage_region,
    )


def build_captcha(settings: Settings) -> CaptchaVerifier:
    if settings.turnstile_secret_key is None:
        logger.warning("TURNSTILE_SECRET_KEY is not set: the contact form is not captcha-checked")
        return DisabledCaptcha()
    return TurnstileVerifier(settings.turnstile_secret_key.get_secret_value())


def build_cloudflare(settings: Settings) -> CachedCloudflare | None:
    """Cloudflare Web Analytics, or None while any of its three settings is missing."""
    token = settings.cloudflare_api_token
    if token is None or not settings.cloudflare_configured:
        return None
    client = CloudflareAnalyticsClient(
        token.get_secret_value().strip(),
        settings.cloudflare_account_id,
        settings.cloudflare_web_analytics_site_tag,
    )
    return CachedCloudflare(client)


def build_container(settings: Settings, *, storage: FileStorage | None = None) -> ServiceContainer:
    clock = Clock()
    sanitizer = HtmlSanitizer(settings.storage_public_base_url)
    deps = Dependencies(
        settings=settings,
        database=Database(settings.database_url),
        clock=clock,
        storage=storage if storage is not None else build_storage(settings),
        validators=ValidatorRegistry(
            [
                ImageValidator(settings.image_max_mb * MB),
                AudioValidator(settings.audio_max_mb * MB),
                DocumentValidator(settings.document_max_mb * MB),
            ]
        ),
        identity=GoogleIdTokenVerifier(settings.google_client_id_list),
        captcha=build_captcha(settings),
        tokens=AccessTokenService(settings, clock),
        slugs=SlugGenerator(),
        sanitizer=sanitizer,
        importer=DocumentImporter(sanitizer),
        cloudflare=build_cloudflare(settings),
    )
    return ServiceContainer(deps)
