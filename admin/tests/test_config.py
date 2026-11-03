"""Start-up settings and source rules."""

import re
from pathlib import Path

import pytest

from app import create_app
from app.config import ConfigurationError, load_settings
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parent.parent
TURKISH = re.compile("[\u00e7\u011f\u0131\u0130\u00f6\u015f\u00fc\u00c7\u011e\u00d6\u015e\u00dc]")


def test_dev_login_refused_on_https() -> None:
    with pytest.raises(ConfigurationError):
        create_app(make_settings(dev_login=True, public_url="https://panel.example.com"))


def test_https_without_dev_login_is_fine() -> None:
    assert create_app(make_settings(dev_login=False, public_url="https://panel.example.com"))


def test_env_dev_login_refused_on_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("ADMIN_BACKEND_API_URL", "http://backend:8000")
    monkeypatch.setenv("ADMIN_PUBLIC_URL", "https://panel.example.com")
    monkeypatch.setenv("ADMIN_DEV_LOGIN", "true")
    with pytest.raises(ConfigurationError, match="ADMIN_DEV_LOGIN"):
        load_settings()


def test_short_secret_key_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_SECRET_KEY", "short")
    monkeypatch.setenv("ADMIN_BACKEND_API_URL", "http://backend:8000")
    monkeypatch.setenv("ADMIN_PUBLIC_URL", "http://localhost:9090")
    with pytest.raises(ConfigurationError, match="ADMIN_SECRET_KEY"):
        load_settings()


def test_upload_limit_sets_max_content_length() -> None:
    app = create_app(make_settings(upload_max_mb=5))
    assert app.config["MAX_CONTENT_LENGTH"] == 6 * 1024 * 1024


def test_no_turkish_characters_in_python_files() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for folder in ("app", "tests")
        for path in (ROOT / folder).rglob("*.py")
        if TURKISH.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_no_inline_scripts_styles_or_handlers_in_templates() -> None:
    pattern = re.compile(r"<script(?![^>]*\bsrc=)|<style|\sstyle=|\son[a-z]+=", re.IGNORECASE)
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "app" / "templates").rglob("*.html")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_empty_env_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("ADMIN_BACKEND_API_URL", "http://backend:8000")
    monkeypatch.setenv("ADMIN_PUBLIC_URL", "http://localhost:9090")
    monkeypatch.setenv("ADMIN_GOOGLE_CLIENT_ID", "")
    monkeypatch.setenv("ADMIN_MEDIA_ORIGIN", "")
    monkeypatch.setenv("ADMIN_UPLOAD_MAX_MB", "")
    settings = load_settings()
    assert settings.google_client_id is None
    assert settings.media_origin is None
    assert settings.upload_max_mb == 100
