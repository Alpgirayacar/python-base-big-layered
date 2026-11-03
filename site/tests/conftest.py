"""Shared fixtures. The API is always faked with respx: no test reaches a real network."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import create_app
from app.config import Settings

API_URL = "http://api.test"
PUBLIC_URL = "https://www.example.test"
MEDIA_ORIGIN = "https://files.example.test"
ARTICLES_URL = f"{API_URL}/api/v1/articles"
REDIRECT_URL = f"{API_URL}/api/v1/redirects/resolve"
CONTACT_URL = f"{API_URL}/api/v1/contact-messages"
EVENTS_URL = f"{API_URL}/api/v1/analytics/events"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"
BOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "api_base_url": API_URL,
        "api_key": "site-test-key",
        "public_base_url": PUBLIC_URL,
        "view_salt": "test-salt-0123456789abcdef",
        "media_origin": MEDIA_ORIGIN,
        "turnstile_site_key": "",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def make_app() -> Callable[..., FastAPI]:
    def factory(**overrides: Any) -> FastAPI:
        return create_app(make_settings(**overrides))

    return factory


@pytest.fixture
def app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    # No `with`: the lifespan (the minute flush loop) does not run in page tests.
    return TestClient(
        app,
        base_url="https://testserver",
        headers={"user-agent": BROWSER_UA},
        follow_redirects=False,
    )


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    """Every API call must be mocked; an unexpected call fails the test."""
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        yield router


def file_out(kind: str = "image", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "00000000-0000-0000-0000-000000000001",
        "kind": kind,
        "content_type": {"image": "image/jpeg", "audio": "audio/mpeg"}.get(kind, "application/pdf"),
        "size_bytes": 2048,
        "original_name": f"file.{kind}",
        "width": 800 if kind == "image" else None,
        "height": 600 if kind == "image" else None,
        "duration_seconds": 60 if kind == "audio" else None,
        "url": f"{MEDIA_ORIGIN}/{kind}/file",
        "created_at": "2026-01-01T10:00:00Z",
    }
    data.update(overrides)
    return data


def article_item(slug: str = "first-article", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": 1,
        "title": f"Title of {slug}",
        "slug": slug,
        "summary": "A short summary",
        "status": "published",
        "published_at": "2026-10-01T09:00:00Z",
        "view_count": 3,
        "category": {
            "id": 1,
            "name": "News",
            "slug": "news",
            "description": "",
            "parent_id": None,
            "position": 0,
        },
        "tags": [{"id": 1, "name": "Python", "slug": "python"}],
        "authors": [
            {
                "id": 1,
                "name": "Jane Doe",
                "slug": "jane-doe",
                "title": "",
                "bio": "",
                "avatar": None,
            }
        ],
        "cover": None,
        "created_at": "2026-09-30T09:00:00Z",
        "updated_at": "2026-10-02T09:00:00Z",
    }
    data.update(overrides)
    return data


def article_detail(slug: str = "first-article", **overrides: Any) -> dict[str, Any]:
    data = article_item(slug)
    data.update(
        {
            "body_html": "<p>Body <strong>text</strong></p>",
            "seo_title": "",
            "seo_description": "",
            "cover": file_out("image"),
            "audio": file_out("audio"),
            "documents": [{"title": "Handout", "position": 0, "file": file_out("document")}],
        }
    )
    data.update(overrides)
    return data


def page(items: list[dict[str, Any]], total: int | None = None, limit: int = 20) -> dict[str, Any]:
    return {
        "items": items,
        "total": len(items) if total is None else total,
        "limit": limit,
        "offset": 0,
    }
