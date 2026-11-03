import json
from collections.abc import Callable
from pathlib import Path

import pytest

from app.core.clock import Clock
from tests.integration.conftest import Api
from tests.support import docx, jpeg

pytestmark = pytest.mark.integration

VISITOR = "a" * 64
# Turkish samples live in data files (docs/conventions.md, Language).
CASES = json.loads((Path(__file__).parents[1] / "data" / "content_cases.json").read_text("utf-8"))
ARTICLE = CASES["article"]


def _setup_taxonomy(api: Api, headers: dict[str, str]) -> None:
    for path, body in (
        ("/api/v1/categories", {"name": "Teaching"}),
        ("/api/v1/tags", {"name": "Faith"}),
        ("/api/v1/tags", {"name": "Hope"}),
        ("/api/v1/authors", {"name": ARTICLE["author"]}),
        ("/api/v1/authors", {"name": "Can Demir"}),
    ):
        assert api.client.post(path, json=body, headers=headers).status_code == 201


def test_article_with_files_taxonomy_and_publication(api: Api, upload: Callable[..., str]) -> None:
    editor = api.headers_for("editor")
    _setup_taxonomy(api, editor)
    cover = upload("image", jpeg(), "Kapak Foto.jpg", editor)
    document = upload("document", docx([(None, "Notes")]), "notlar.docx", editor)
    response = api.client.post(
        "/api/v1/articles",
        json={
            "title": ARTICLE["title"],
            "body_html": ARTICLE["body_in"],
            "category": "teaching",
            "tags": ["hope", "faith"],
            "authors": ["can-demir", ARTICLE["author_slug"]],
            "cover_file_id": cover,
            "documents": [{"file_id": document, "title": "Notes"}],
        },
        headers=editor,
    )
    assert response.status_code == 201, response.text
    article = response.json()
    assert article["slug"] == ARTICLE["slug"]
    assert article["body_html"] == ARTICLE["body_out"]
    assert article["summary"] == ARTICLE["summary"]
    assert [a["slug"] for a in article["authors"]] == ["can-demir", ARTICLE["author_slug"]]
    assert [t["slug"] for t in article["tags"]] == ["faith", "hope"]
    assert article["cover"]["url"].endswith(".jpg")
    assert article["documents"][0]["file"]["original_name"] == "notlar.docx"
    assert article["status"] == "draft" and article["published_at"] is None

    # The site does not see drafts, not even by slug.
    assert (
        api.client.get(f"/api/v1/articles/{ARTICLE['slug']}", headers=api.site).status_code == 404
    )
    published = api.client.patch(
        f"/api/v1/articles/{ARTICLE['slug']}", json={"status": "published"}, headers=editor
    ).json()
    assert published["published_at"] is not None
    listing = api.client.get("/api/v1/articles?tag=hope", headers=api.site).json()
    assert [a["slug"] for a in listing["items"]] == [ARTICLE["slug"]]


def test_replacing_a_cover_removes_the_old_file(api: Api, upload: Callable[..., str]) -> None:
    editor = api.headers_for("editor")
    first = upload("image", jpeg(), "a.jpg", editor)
    api.client.post("/api/v1/articles", json={"title": "A", "cover_file_id": first}, headers=editor)
    assert len(api.storage.objects) == 1
    second = upload("image", jpeg(width=900), "b.jpg", editor)
    api.client.patch("/api/v1/articles/a", json={"cover_file_id": second}, headers=editor)
    assert len(api.storage.objects) == 1
    assert api.client.get(f"/api/v1/files/{first}", headers=editor).status_code == 404

    api.client.delete("/api/v1/articles/a", headers=editor)
    assert api.storage.objects == {}


def test_a_linked_file_cannot_be_deleted_and_kinds_are_checked(
    api: Api, upload: Callable[..., str]
) -> None:
    editor = api.headers_for("editor")
    cover = upload("image", jpeg(), "a.jpg", editor)
    wrong = api.client.post(
        "/api/v1/articles", json={"title": "A", "audio_file_id": cover}, headers=editor
    )
    assert wrong.json()["code"] == "file_kind_mismatch"
    api.client.post("/api/v1/articles", json={"title": "A", "cover_file_id": cover}, headers=editor)
    assert (
        api.client.delete(f"/api/v1/files/{cover}", headers=editor).json()["code"] == "file_in_use"
    )


def test_upload_refuses_a_disguised_file(api: Api) -> None:
    editor = api.headers_for("editor")
    response = api.client.post(
        "/api/v1/files",
        data={"kind": "image"},
        files={"file": ("photo.jpg", b"<?php echo 1; ?>", "image/jpeg")},
        headers=editor,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "file_type_not_allowed"
    assert api.storage.objects == {}


def test_slug_change_of_a_published_article_leaves_a_redirect(api: Api) -> None:
    editor = api.headers_for("editor")
    api.client.post(
        "/api/v1/articles", json={"title": "Old", "status": "published"}, headers=editor
    )
    api.client.patch("/api/v1/articles/old", json={"slug": "middle"}, headers=editor)
    api.client.patch("/api/v1/articles/middle", json={"slug": "new"}, headers=editor)
    for old in ("old", "middle"):
        found = api.client.get(f"/api/v1/redirects/resolve?path=/articles/{old}", headers=api.site)
        assert found.json()["target_path"] == "/articles/new"
    deleted = api.client.delete("/api/v1/articles/new", headers=editor)
    assert deleted.json()["code"] == "article_published"


def test_views_count_once_per_visitor_per_day(api: Api) -> None:
    editor = api.headers_for("editor")
    api.client.post(
        "/api/v1/articles", json={"title": "Read", "status": "published"}, headers=editor
    )
    path = "/api/v1/articles/read/views"
    first = api.client.post(path, json={"visitor_hash": VISITOR}, headers=api.site).json()
    again = api.client.post(path, json={"visitor_hash": VISITOR}, headers=api.site).json()
    other = api.client.post(path, json={"visitor_hash": "b" * 64}, headers=api.site).json()
    assert (first["counted"], again["counted"], other["view_count"]) == (True, False, 2)


def test_document_import_returns_editable_html(api: Api) -> None:
    editor = api.headers_for("editor")
    case = CASES["import"]
    data = docx(
        [("Title", case["title"]), ("Heading1", case["heading"]), (None, case["paragraph"])]
    )
    response = api.client.post(
        "/api/v1/articles/import-document", files={"file": ("a.docx", data)}, headers=editor
    )
    assert response.json() == {"title": case["title"], "html": case["html"]}


def test_category_rules(api: Api) -> None:
    editor = api.headers_for("editor")
    api.client.post("/api/v1/categories", json={"name": "Parent"}, headers=editor)
    api.client.post(
        "/api/v1/categories", json={"name": "Child", "parent_slug": "parent"}, headers=editor
    )
    loop = api.client.patch(
        "/api/v1/categories/parent", json={"parent_slug": "child"}, headers=editor
    )
    assert loop.json()["code"] == "category_loop"
    assert api.client.delete("/api/v1/categories/parent", headers=editor).status_code == 409
    api.client.post("/api/v1/articles", json={"title": "A", "category": "child"}, headers=editor)
    assert (
        api.client.delete("/api/v1/categories/child", headers=editor).json()["code"]
        == "category_in_use"
    )


def test_contact_settings_and_statistics(api: Api) -> None:
    sent = api.client.post(
        "/api/v1/contact-messages",
        json={"name": "Ali", "email": "Ali@Example.com", "body": "Merhaba"},
        headers=api.site,
    )
    assert sent.status_code == 201
    admin = api.headers_for("admin")
    messages = api.client.get("/api/v1/contact-messages", headers=admin).json()
    assert messages["items"][0]["email"] == "ali@example.com"

    api.client.put(
        "/api/v1/site-settings/home.hero", json={"value": {"title": "Hi"}}, headers=admin
    )
    assert api.client.get("/api/v1/site-settings", headers=api.site).json() == {
        "home.hero": {"title": "Hi"}
    }

    today = Clock().today().isoformat()
    events = [
        {"day": today, "kind": "page", "name": "/", "count": 3, "visits": 2},
        {"day": today, "kind": "click", "name": "play", "count": 1},
        {"day": "2000-01-01", "kind": "page", "name": "/old", "count": 9},
    ]
    stored = api.client.post("/api/v1/analytics/events", json={"events": events}, headers=api.site)
    assert stored.json() == {"rows": 2}
    summary = api.client.get("/api/v1/analytics/summary?days=7", headers=admin).json()
    assert summary["top_pages"] == [{"name": "/", "count": 3}]
    assert summary["top_clicks"] == [{"name": "play", "count": 1}]
