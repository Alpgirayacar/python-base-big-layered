"""The shared panel look (spec 0001): every page uses the layout, the shell shows only what the
role may see, and the brand slot carries the app name instead of any site's name or logo."""

import re
from pathlib import Path

import httpx
import respx
from flask.testing import FlaskClient

from tests.conftest import API, sign_in_session

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
# Partials (macros, includes) start with "_"; base.html is the skeleton itself.
SKELETON = "base.html"
EXTENDS = re.compile(r'^\{%\s*extends\s+"(layout|base)\.html"\s*%\}', re.MULTILINE)


def _pages() -> list[Path]:
    return [
        path
        for path in TEMPLATES.rglob("*.html")
        if not path.name.startswith("_") and path.name != SKELETON
    ]


def test_every_page_extends_the_shared_skeleton() -> None:
    pages = _pages()
    assert len(pages) >= 20
    offenders = [
        str(path.relative_to(TEMPLATES))
        for path in pages
        if not EXTENDS.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
    layout = (TEMPLATES / "layout.html").read_text(encoding="utf-8")
    assert layout.startswith('{% extends "base.html" %}')


def test_only_base_html_writes_the_document_head() -> None:
    offenders = [
        str(path.relative_to(TEMPLATES))
        for path in TEMPLATES.rglob("*.html")
        if path.name != SKELETON and re.search(r"<html|<head[\s>]|<body", path.read_text("utf-8"))
    ]
    assert offenders == []


def test_styles_stay_in_files_without_external_assets() -> None:
    css = (STATIC / "admin.css").read_text(encoding="utf-8")
    assert "@import" not in css
    assert "url(" not in css
    assert "--sidebar: #6b5b45" in css


def test_shell_shows_brand_user_and_role_menu(client: FlaskClient) -> None:
    sign_in_session(client, role="editor")
    html = client.get("/no-such-page").get_data(as_text=True)
    assert 'class="sidebar"' in html
    assert 'class="brand-name">pybase</span>' in html
    assert "editor@example.com" in html
    assert 'class="menu-toggle"' in html
    assert 'href="/articles"' in html
    assert 'href="/users"' not in html  # superadmin only
    assert 'href="/messages"' not in html  # admin and above


def test_current_section_is_marked(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    api.get(f"{API}/tags").mock(return_value=httpx.Response(200, json=[]))
    html = signed_in.get("/tags").get_data(as_text=True)
    assert 'href="/users"' in html  # superadmin sees everything
    assert re.findall(r'href="([^"]+)" aria-current="page"', html) == ["/tags"]


def test_sign_in_page_is_a_card_with_the_app_name(make_app) -> None:  # type: ignore[no-untyped-def]
    html = make_app(app_name="Demo").test_client().get("/login").get_data(as_text=True)
    assert 'class="card login-card"' in html
    assert 'class="brand-name">Demo</span>' in html
    assert 'class="sidebar"' not in html
    assert "Demo" in html.split("<title>")[1].split("</title>")[0]
