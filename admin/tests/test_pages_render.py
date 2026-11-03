"""Every page renders against a mocked backend (catches template mistakes)."""

import json

import httpx
import pytest
import respx
from flask.testing import FlaskClient

from tests.conftest import API, signed_in_csrf

FILE = {"id": "6f1c2c6e-3c55-4d4e-9a39-3b8f0b1a2c3d", "url": "http://files.test/f", "kind": "x"}
CATEGORY = {"id": 1, "name": "News", "slug": "news", "description": "", "parent_id": None}
AUTHOR = {"id": 1, "name": "Ann", "slug": "ann", "title": "", "bio": "", "avatar": FILE}
ARTICLE = {
    "id": 1,
    "title": "Hello",
    "slug": "hello",
    "summary": "",
    "status": "published",
    "published_at": None,
    "view_count": 3,
    "category": CATEGORY,
    "tags": [{"id": 1, "name": "A", "slug": "a"}],
    "authors": [AUTHOR],
    "cover": FILE,
    "audio": FILE,
    "documents": [{"title": "Doc", "position": 0, "file": FILE | {"original_name": "d.pdf"}}],
    "body_html": "<p>Body</p>",
    "seo_title": "",
    "seo_description": "",
}
PAGE = {"limit": 20, "offset": 0}
MESSAGE = {
    "id": 5,
    "name": "N",
    "email": "n@example.com",
    "subject": "S",
    "body": "B",
    "status": "new",
    "created_at": "2026-01-01T00:00:00Z",
}
USER = {
    "id": 2,
    "email": "u@example.com",
    "name": "U",
    "role": "editor",
    "is_active": True,
    "last_login_at": None,
}


@pytest.fixture
def backend(api: respx.MockRouter) -> respx.MockRouter:
    def ok(data: object) -> httpx.Response:
        return httpx.Response(200, json=data)

    api.get(f"{API}/categories").mock(return_value=ok([CATEGORY]))
    api.get(f"{API}/categories/news").mock(return_value=ok(CATEGORY))
    api.get(f"{API}/tags").mock(return_value=ok([{"id": 1, "name": "A", "slug": "a"}]))
    api.get(f"{API}/tags/a").mock(return_value=ok({"id": 1, "name": "A", "slug": "a"}))
    api.get(f"{API}/authors").mock(return_value=ok([AUTHOR]))
    api.get(f"{API}/authors/ann").mock(return_value=ok(AUTHOR))
    api.get(f"{API}/articles").mock(return_value=ok(PAGE | {"items": [ARTICLE], "total": 45}))
    api.get(f"{API}/articles/hello").mock(return_value=ok(ARTICLE))
    api.get(f"{API}/contact-messages").mock(
        return_value=ok(PAGE | {"items": [MESSAGE], "total": 1})
    )
    api.get(f"{API}/contact-messages/5").mock(return_value=ok(MESSAGE))
    api.get(f"{API}/site-settings").mock(return_value=ok({"site_name": "X", "n": {"a": 1}}))
    api.get(f"{API}/redirects").mock(
        return_value=ok(
            PAGE
            | {
                "items": [
                    {
                        "id": 1,
                        "source_path": "/a",
                        "target_path": "/b",
                        "status_code": 301,
                        "hit_count": 0,
                        "last_hit_at": None,
                    }
                ],
                "total": 1,
            }
        )
    )
    api.get(f"{API}/users").mock(return_value=ok([USER]))
    api.get(f"{API}/audit-log").mock(
        return_value=ok(
            [
                {
                    "at": "2026-01-01",
                    "email": "e",
                    "role": "admin",
                    "method": "POST",
                    "path": "/x",
                    "status": 201,
                }
            ]
        )
    )
    return api


@pytest.mark.parametrize(
    "path",
    [
        "/articles",
        "/articles/new",
        "/articles/hello/edit",
        "/categories",
        "/categories/new",
        "/categories/news/edit",
        "/tags",
        "/tags/new",
        "/tags/a/edit",
        "/authors",
        "/authors/new",
        "/authors/ann/edit",
        "/messages",
        "/messages/5",
        "/settings",
        "/redirects",
        "/users",
        "/users/2/edit",
        "/users/audit-log",
    ],
)
def test_page_renders(signed_in: FlaskClient, backend: respx.MockRouter, path: str) -> None:
    response = signed_in.get(path)
    assert response.status_code == 200, path
    assert 'name="csrf-token"' in response.get_data(as_text=True)


def test_article_edit_shows_media_and_pager(
    signed_in: FlaskClient, backend: respx.MockRouter
) -> None:
    html = signed_in.get("/articles/hello/edit").get_data(as_text=True)
    assert '<img src="http://files.test/f"' in html
    assert '<audio controls preload="none" src="http://files.test/f"' in html
    assert "offset=20" in signed_in.get("/articles").get_data(as_text=True)


def test_setting_saved_as_json(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    put = api.put(f"{API}/site-settings/site_name").mock(
        return_value=httpx.Response(200, json={"key": "site_name", "value": {"a": [1]}})
    )
    token = signed_in_csrf(signed_in)
    response = signed_in.post(
        "/settings/save", data={"csrf_token": token, "key": "site_name", "value": '{"a": [1]}'}
    )
    assert response.status_code == 302
    assert json.loads(put.calls.last.request.content) == {"value": {"a": [1]}}


def test_article_update_clears_cover_and_keeps_documents(
    signed_in: FlaskClient, api: respx.MockRouter
) -> None:
    patch = api.patch(f"{API}/articles/hello").mock(
        return_value=httpx.Response(200, json={"slug": "hello"})
    )
    token = signed_in_csrf(signed_in)
    data = {
        "csrf_token": token,
        "title": "Hello",
        "status": "draft",
        "remove_cover": "1",
        "doc_file_id": ["d1", "d2", "d3"],
        "doc_title": ["One", "Two", "Three"],
        "doc_position": ["2", "0", "1"],
        "doc_remove": ["d3"],
    }
    response = signed_in.post("/articles/hello/edit", data=data)
    assert response.status_code == 302
    body = json.loads(patch.calls.last.request.content)
    assert body["cover_file_id"] is None
    assert "audio_file_id" not in body
    assert "slug" not in body
    assert body["documents"] == [
        {"file_id": "d2", "title": "Two"},
        {"file_id": "d1", "title": "One"},
    ]
