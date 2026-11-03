"""Shared fixtures. Turkish UI strings are read from tests/data (no Turkish in .py files)."""

import base64
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import respx
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Settings

DATA_DIR = Path(__file__).parent / "data"
BACKEND_URL = "http://backend.test"
API = BACKEND_URL + "/api/v1"
PUBLIC_URL = "http://panel.test"
GOOGLE_CLIENT_ID = "client-123.apps.googleusercontent.com"
SECRET = "test-secret-key-that-is-long-enough-0123456789"

_CSRF_META = re.compile(r'name="csrf-token" content="([^"]+)"')


@pytest.fixture(scope="session")
def ui_texts() -> dict[str, str]:
    texts: dict[str, str] = json.loads((DATA_DIR / "ui_texts.json").read_text(encoding="utf-8"))
    return texts


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "secret_key": SECRET,
        "backend_api_url": BACKEND_URL,
        "public_url": PUBLIC_URL,
        "google_client_id": GOOGLE_CLIENT_ID,
        "google_client_secret": "google-secret",
        "dev_login": True,
        "secure_cookies": False,
        "media_origin": "http://files.test",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def make_app() -> Callable[..., Flask]:
    def factory(**overrides: Any) -> Flask:
        app = create_app(make_settings(**overrides))
        app.config.update(TESTING=True)
        return app

    return factory


@pytest.fixture
def app(make_app: Callable[..., Flask]) -> Flask:
    return make_app()


@pytest.fixture
def client(app: Flask) -> Iterator[FlaskClient]:
    with app.test_client() as test_client:
        yield test_client


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    """The backend (and Google), mocked. Unmatched requests fail the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


def sign_in_session(
    client: FlaskClient, role: str = "superadmin", access: str = "access-1"
) -> None:
    with client.session_transaction() as session:
        session["access_token"] = access
        session["refresh_token"] = "refresh-1"
        session["email"] = "editor@example.com"
        session["role"] = role


@pytest.fixture
def signed_in(client: FlaskClient) -> FlaskClient:
    sign_in_session(client)
    return client


def csrf_token(client: FlaskClient, path: str = "/login") -> str:
    """The CSRF token from a rendered page (every page carries it in a meta tag)."""
    html = client.get(path).get_data(as_text=True)
    match = _CSRF_META.search(html)
    assert match, "no CSRF token on " + path
    return match.group(1)


def signed_in_csrf(client: FlaskClient) -> str:
    """A page any signed-in user can render without a backend call: the 404 page."""
    return csrf_token(client, "/no-such-page")


def fake_id_token(claims: dict[str, Any]) -> str:
    def part(data: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256', 'typ': 'JWT'})}.{part(claims)}.c2lnbmF0dXJl"


def token_pair(n: int = 1) -> dict[str, Any]:
    return {
        "access_token": f"access-{n}",
        "refresh_token": f"refresh-{n}-abcdefghijklmnopqrstuvwxyz",
        "expires_in": 900,
        "token_type": "Bearer",
    }


def problem(status: int, code: str) -> dict[str, Any]:
    return {"type": "about:blank", "title": "x", "status": status, "code": code}
