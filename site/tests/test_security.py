from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.csrf import CsrfTokens
from app.visitors import VisitorHasher
from tests.conftest import ARTICLES_URL, MEDIA_ORIGIN, REDIRECT_URL, page

APP_DIR = Path(__file__).parent.parent / "app"
# Written as code points so this file itself stays free of them.
TURKISH = {
    chr(c) for c in (0xE7, 0x11F, 0x131, 0x130, 0xF6, 0x15F, 0xFC, 0xC7, 0x11E, 0xD6, 0x15E, 0xDC)
}


def test_security_headers_and_csp(client: TestClient, api: respx.MockRouter) -> None:
    api.get(ARTICLES_URL).mock(return_value=httpx.Response(200, json=page([])))
    headers = client.get("/").headers
    csp = headers["content-security-policy"]
    for directive in (
        "default-src 'self'",
        f"img-src 'self' {MEDIA_ORIGIN} data:",
        f"media-src 'self' {MEDIA_ORIGIN}",
        "script-src 'self'",
        "style-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ):
        assert directive in csp
    assert "unsafe-inline" not in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in headers["permissions-policy"]


def test_headers_on_error_pages(client: TestClient, api: respx.MockRouter) -> None:
    api.get(url__startswith=REDIRECT_URL).mock(return_value=httpx.Response(404, json={}))
    response = client.get("/nothing-here")
    assert response.status_code == 404
    assert "content-security-policy" in response.headers


def test_templates_have_no_inline_script_style_or_handlers() -> None:
    for template in (APP_DIR / "templates").rglob("*.html"):
        text = template.read_text(encoding="utf-8")
        assert "<style" not in text, template
        assert " style=" not in text, template
        assert " onclick=" not in text and " onload=" not in text, template
        for chunk in text.split("<script")[1:]:
            assert chunk.lstrip().startswith("src="), template


def test_python_files_have_no_turkish_characters() -> None:
    root = APP_DIR.parent
    for source in list((root / "app").rglob("*.py")) + list((root / "tests").rglob("*.py")):
        assert not TURKISH & set(source.read_text(encoding="utf-8")), source


def test_csrf_tokens() -> None:
    tokens = CsrfTokens(b"secret-secret-secret")
    token = tokens.issue()
    assert tokens.verify(token, token)
    assert not tokens.verify(token, tokens.issue())
    assert not tokens.verify(None, token)
    assert not CsrfTokens(b"other-secret-value").verify(token, token)


def test_visitor_hash_is_hmac_hex() -> None:
    hasher = VisitorHasher(b"salt")
    first = hasher.hash("1.2.3.4", "ua")
    assert len(first) == 64 and first == hasher.hash("1.2.3.4", "ua")
    assert first != hasher.hash("1.2.3.5", "ua")


def test_empty_env_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    # `${TURNSTILE_SITE_KEY:-}` in compose must not count as a key, nor an empty URL as a URL.
    monkeypatch.setenv("SITE_API_KEY", "site-test-key")
    monkeypatch.setenv("SITE_VIEW_SALT", "test-salt-0123456789abcdef")
    monkeypatch.setenv("SITE_TURNSTILE_SITE_KEY", "")
    monkeypatch.setenv("SITE_API_BASE_URL", "")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.turnstile_site_key == ""
    assert str(settings.api_base_url) == "http://localhost:8000/"


def test_cloudflare_beacon_is_blocked_unless_turned_on(
    make_app: Callable[..., FastAPI], api: respx.MockRouter
) -> None:
    """Spec 0002: Cloudflare Web Analytics counts only when its beacon may run and report."""
    api.get(ARTICLES_URL).mock(return_value=httpx.Response(200, json=page([])))
    off = TestClient(make_app()).get("/").headers["content-security-policy"]
    assert "cloudflareinsights" not in off and "connect-src" not in off
    app = make_app(cloudflare_web_analytics_beacon=True)
    on = TestClient(app).get("/").headers["content-security-policy"]
    assert "script-src 'self' https://static.cloudflareinsights.com" in on
    assert "connect-src 'self' https://cloudflareinsights.com" in on
    assert "unsafe-inline" not in on
