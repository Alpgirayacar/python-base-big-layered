"""The article editor: files are uploaded first, then the article JSON carries their ids."""

import io
import json
from typing import Any

import httpx
import respx
from flask.testing import FlaskClient

from tests.conftest import API, problem, signed_in_csrf

FILE_ID = "6f1c2c6e-3c55-4d4e-9a39-3b8f0b1a2c3d"
DOC_ID = "0b7a1d55-1111-4222-8333-944455556666"


def _choices(api: respx.MockRouter) -> None:
    api.get(f"{API}/categories").mock(
        return_value=httpx.Response(200, json=[{"id": 1, "name": "News", "slug": "news"}])
    )
    api.get(f"{API}/tags").mock(
        return_value=httpx.Response(200, json=[{"id": 1, "name": "A", "slug": "a"}])
    )
    api.get(f"{API}/authors").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "name": "Ann", "slug": "ann", "avatar": None},
                {"id": 2, "name": "Bob", "slug": "bob", "avatar": None},
            ],
        )
    )


def _file(file_id: str, kind: str) -> dict[str, Any]:
    return {"id": file_id, "kind": kind, "url": f"http://files.test/{file_id}"}


def _form(token: str, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "csrf_token": token,
        "title": "Hello",
        "slug": "",
        "summary": "",
        "status": "draft",
        "category": "news",
        "tags": ["a"],
        "authors": ["ann", "bob"],
        "author_position_ann": "2",
        "author_position_bob": "1",
        "body_html": "<p>Body</p>",
    }
    data.update(extra)
    return data


def test_create_uploads_cover_then_posts_article(
    signed_in: FlaskClient, api: respx.MockRouter
) -> None:
    upload = api.post(f"{API}/files").mock(
        side_effect=[
            httpx.Response(201, json=_file(FILE_ID, "image")),
            httpx.Response(201, json=_file(DOC_ID, "document")),
        ]
    )
    create = api.post(f"{API}/articles").mock(
        return_value=httpx.Response(201, json={"slug": "hello"})
    )
    token = signed_in_csrf(signed_in)
    data = _form(
        token,
        cover=(io.BytesIO(b"\x89PNG fake"), "cover.png", "image/png"),
        new_doc_title=["Handout"],
        new_doc_file=[(io.BytesIO(b"%PDF-1.4"), "handout.pdf", "application/pdf")],
    )
    response = signed_in.post("/articles/new", data=data, content_type="multipart/form-data")
    assert response.status_code == 302
    assert response.headers["Location"] == "/articles/hello/edit"
    assert upload.call_count == 2
    first = upload.calls[0].request
    assert b'name="kind"\r\n\r\nimage' in first.content
    assert b'filename="cover.png"' in first.content
    assert first.headers["Authorization"] == "Bearer access-1"
    assert create.called
    assert upload.calls[0].request is not create.calls.last.request
    body = json.loads(create.calls.last.request.content)
    assert body["cover_file_id"] == FILE_ID
    assert "audio_file_id" not in body
    assert body["documents"] == [{"file_id": DOC_ID, "title": "Handout"}]
    assert body["authors"] == ["bob", "ann"]  # ordered by the position inputs
    assert body["tags"] == ["a"]
    assert body["category"] == "news"
    assert body["slug"] is None
    assert body["title"] == "Hello"


def test_backend_error_code_shown_in_turkish(
    signed_in: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    _choices(api)
    api.post(f"{API}/articles").mock(
        return_value=httpx.Response(409, json=problem(409, "slug_taken"))
    )
    token = signed_in_csrf(signed_in)
    response = signed_in.post("/articles/new", data=_form(token, slug="taken"))
    assert response.status_code == 422
    html = response.get_data(as_text=True)
    assert ui_texts["slug_taken"] in html
    assert 'value="Hello"' in html  # the form keeps what was typed


def test_delete_published_article_explains_why(
    signed_in: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    api.delete(f"{API}/articles/live").mock(
        return_value=httpx.Response(422, json=problem(422, "article_published"))
    )
    token = signed_in_csrf(signed_in)
    response = signed_in.post("/articles/live/delete", data={"csrf_token": token})
    assert response.headers["Location"] == "/articles/live/edit"
    with signed_in.session_transaction() as session:
        assert ("error", "article_published") in session["_flashes"]
    assert ui_texts["article_published"]  # the text the layout renders for this code


def test_import_document_proxies_to_backend(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    route = api.post(f"{API}/articles/import-document").mock(
        return_value=httpx.Response(200, json={"title": "Doc", "html": "<p>x</p>"})
    )
    token = signed_in_csrf(signed_in)
    response = signed_in.post(
        "/articles/import-document",
        data={"file": (io.BytesIO(b"PK docx"), "a.docx")},
        headers={"X-CSRFToken": token},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json() == {"title": "Doc", "html": "<p>x</p>"}
    assert b'filename="a.docx"' in route.calls.last.request.content


def test_article_list_passes_filters(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    route = api.get(f"{API}/articles").mock(
        return_value=httpx.Response(200, json={"items": [], "total": 0, "limit": 20, "offset": 0})
    )
    assert signed_in.get("/articles?search=abc&status=draft&offset=20").status_code == 200
    params = route.calls.last.request.url.params
    assert params["search"] == "abc"
    assert params["status"] == "draft"
    assert params["offset"] == "20"
