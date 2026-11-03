import json
import re

import httpx
import respx
from fastapi.testclient import TestClient

from tests.conftest import (
    ARTICLES_URL,
    PUBLIC_URL,
    REDIRECT_URL,
    article_detail,
    article_item,
    page,
)


def test_home_lists_articles_from_api(client: TestClient, api: respx.MockRouter) -> None:
    route = api.get(ARTICLES_URL).mock(
        return_value=httpx.Response(200, json=page([article_item("first-article")]))
    )
    response = client.get("/")
    assert response.status_code == 200
    assert "Title of first-article" in response.text
    assert 'href="/articles/first-article"' in response.text
    request = route.calls.last.request
    assert request.headers["x-api-key"] == "site-test-key"
    assert request.url.params["limit"] == "10"


def test_bad_slug_is_404_without_article_call(client: TestClient, api: respx.MockRouter) -> None:
    articles = api.get(url__startswith=ARTICLES_URL).mock(return_value=httpx.Response(200))
    api.get(url__startswith=REDIRECT_URL).mock(return_value=httpx.Response(404, json={}))
    for bad in ("Bad_Slug", "a--b", "-x", "x%2e%2e"):
        response = client.get(f"/articles/{bad}")
        assert response.status_code == 404, bad
        assert "Sayfa bulunamad" in response.text
    assert not articles.called


def test_article_detail_renders_and_counts_view(client: TestClient, api: respx.MockRouter) -> None:
    api.get(f"{ARTICLES_URL}/first-article").mock(
        return_value=httpx.Response(200, json=article_detail())
    )
    views = api.post(f"{ARTICLES_URL}/first-article/views").mock(
        return_value=httpx.Response(200, json={"counted": True, "view_count": 4})
    )
    response = client.get("/articles/first-article")
    assert response.status_code == 200
    body = response.text
    assert "<p>Body <strong>text</strong></p>" in body  # body_html rendered unescaped
    assert "<audio" in body and "audio/file" in body
    assert 'download data-click="document_download"' in body
    assert (
        "Jane Doe" in body and 'href="/tags/python"' in body and 'href="/categories/news"' in body
    )
    assert views.called
    sent = json.loads(views.calls.last.request.content)
    assert re.fullmatch(r"[0-9a-f]{64}", sent["visitor_hash"])


def test_article_title_is_escaped(client: TestClient, api: respx.MockRouter) -> None:
    api.get(f"{ARTICLES_URL}/first-article").mock(
        return_value=httpx.Response(200, json=article_detail(title="<script>x</script>"))
    )
    api.post(f"{ARTICLES_URL}/first-article/views").mock(return_value=httpx.Response(200, json={}))
    body = client.get("/articles/first-article").text
    assert "<script>x</script>" not in body
    assert "&lt;script&gt;" in body


def test_unknown_path_follows_backend_redirect(client: TestClient, api: respx.MockRouter) -> None:
    resolve = api.get(url__startswith=REDIRECT_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "id": 1,
                "source_path": "/old-page",
                "target_path": "/articles/first-article",
                "status_code": 301,
                "hit_count": 0,
                "last_hit_at": None,
            },
        )
    )
    response = client.get("/old-page")
    assert response.status_code == 301
    assert response.headers["location"] == "/articles/first-article"
    assert resolve.calls.last.request.url.params["path"] == "/old-page"


def test_redirect_to_other_host_is_refused(client: TestClient, api: respx.MockRouter) -> None:
    api.get(url__startswith=REDIRECT_URL).mock(
        return_value=httpx.Response(200, json={"target_path": "//evil.test/x", "status_code": 302})
    )
    assert client.get("/old-page").status_code == 404


def test_api_down_shows_friendly_503(client: TestClient, api: respx.MockRouter) -> None:
    api.get(ARTICLES_URL).mock(side_effect=httpx.ConnectError("down"))
    response = client.get("/")
    assert response.status_code == 503
    assert "hizmet d" in response.text
    assert "Traceback" not in response.text


def test_search_passes_query_capped(client: TestClient, api: respx.MockRouter) -> None:
    route = api.get(ARTICLES_URL).mock(return_value=httpx.Response(200, json=page([])))
    response = client.get("/search", params={"q": "x" * 150})
    assert response.status_code == 200
    assert route.calls.last.request.url.params["search"] == "x" * 100


def test_sitemap_lists_public_urls(client: TestClient, api: respx.MockRouter) -> None:
    api.get(ARTICLES_URL).mock(
        return_value=httpx.Response(
            200, json=page([article_item("first-article"), article_item("second")], limit=100)
        )
    )
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert f"<loc>{PUBLIC_URL}/articles/first-article</loc>" in response.text
    assert f"<loc>{PUBLIC_URL}/articles/second</loc>" in response.text
    assert "<lastmod>2026-10-02</lastmod>" in response.text


def test_robots_points_to_sitemap(client: TestClient) -> None:
    response = client.get("/robots.txt")
    assert f"Sitemap: {PUBLIC_URL}/sitemap.xml" in response.text


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").text == "ok"
