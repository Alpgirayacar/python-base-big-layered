"""Tokens, settings guards, the permission table, rate limiting, error and header shapes."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.permissions import RULES, relative
from app.core.clock import FixedClock
from app.core.config import ConfigurationError, load_settings
from app.core.errors import AuthenticationError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.main import create_app
from app.service.auth import AccessTokenService
from tests.conftest import UNREACHABLE_DATABASE_URL
from tests.support import SECRET, MemoryStorage

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> AccessTokenService:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    return AccessTokenService(load_settings(), FixedClock(NOW))


def _user_and_session() -> tuple[Any, Any]:
    return SimpleNamespace(id=7), SimpleNamespace(id=11)


def test_access_token_round_trip(tokens: AccessTokenService) -> None:
    token = tokens.issue(*_user_and_session())
    assert tokens.read(token) == (7, 11)


def test_expired_token_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    old = AccessTokenService(load_settings(), FixedClock(NOW - timedelta(hours=1)))
    token = old.issue(*_user_and_session())
    with pytest.raises(AuthenticationError) as error:
        AccessTokenService(load_settings(), FixedClock(NOW)).read(token)
    assert error.value.code == "token_expired"


@pytest.mark.parametrize(
    "change",
    [
        {"aud": "someone-else"},
        {"iss": "someone-else"},
        {"typ": "refresh"},
    ],
)
def test_foreign_tokens_are_refused(tokens: AccessTokenService, change: dict[str, str]) -> None:
    claims = jwt.decode(tokens.issue(*_user_and_session()), options={"verify_signature": False})
    claims.update(change)
    forged = jwt.encode(claims, SECRET, algorithm="HS256")
    with pytest.raises(AuthenticationError):
        tokens.read(forged)


def test_unsigned_and_wrongly_signed_tokens_are_refused(tokens: AccessTokenService) -> None:
    claims = jwt.decode(tokens.issue(*_user_and_session()), options={"verify_signature": False})
    for forged in (
        jwt.encode(claims, "another-secret-that-is-long-enough-123456", algorithm="HS256"),
        jwt.encode(claims, None, algorithm="none"),
    ):
        with pytest.raises(AuthenticationError):
            tokens.read(forged)


def test_settings_refuse_short_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ConfigurationError) as error:
        load_settings()
    assert "short" not in str(error.value)


def test_production_refuses_dev_login(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("AUTH_DEV_LOGIN", "true")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_every_endpoint_is_in_the_permission_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    schema = create_app(storage=MemoryStorage()).openapi()
    declared = {
        (method.upper(), relative(path))
        for path, operations in schema["paths"].items()
        for method in operations
    }
    assert declared - RULES.keys() == set(), "add these endpoints to app/api/permissions.py"
    assert RULES.keys() - declared == set(), "these rules name no endpoint"


def test_rate_limiter_counts_per_key_in_a_window() -> None:
    now = [0.0]
    limiter = SlidingWindowRateLimiter(2, 60, clock=lambda: now[0])
    assert limiter.hit("a") and limiter.hit("a")
    assert not limiter.hit("a")
    assert limiter.hit("b")
    now[0] = 61
    assert limiter.hit("a")


def test_anonymous_caller_gets_problem_json_with_security_headers(
    offline_client: TestClient,
) -> None:
    response = offline_client.get("/api/v1/articles")
    assert response.status_code in (401, 503, 500)
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "x-request-id" in response.headers


def test_unknown_path_is_problem_json(offline_client: TestClient) -> None:
    response = offline_client.get("/nope")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_docs_are_off_by_default(offline_client: TestClient) -> None:
    assert offline_client.get("/api/docs").status_code == 404


def test_empty_env_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    # `TURNSTILE_SECRET_KEY=` in .env (or `${X:-}` in compose) must not switch the captcha on.
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "")
    monkeypatch.setenv("STORAGE_ENDPOINT_URL", "")
    monkeypatch.setenv("APP_NAME", "")
    settings = load_settings()
    assert settings.turnstile_secret_key is None
    assert settings.storage_endpoint_url is None
    assert settings.app_name == "pybase"
