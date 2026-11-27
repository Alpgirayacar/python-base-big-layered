"""The site's own click counts (and the page-view counter, which is kept but no longer added)."""

import json
from datetime import UTC, datetime

import httpx
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import SiteApplication
from app.api_client import ApiClient
from app.insights import InsightsBuffer, PageViewMiddleware
from tests.conftest import ARTICLES_URL, BOT_UA, BROWSER_UA, EVENTS_URL, page

MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1"
# What a browser sends with a beacon from one of the site's own pages (spec 0002 CB-6).
FROM_THIS_SITE = {"sec-fetch-site": "same-origin"}


def _buffer(app: FastAPI) -> InsightsBuffer:
    site: SiteApplication = app.state.site
    return site.insights


def test_beacon_counts_allowed_clicks_only(app: FastAPI, client: TestClient) -> None:
    for name in ("nav", "share", "unknown_thing", "audio_play"):
        response = client.post(
            "/e", content=json.dumps({"kind": "click", "name": name}), headers=FROM_THIS_SITE
        )
        assert response.status_code == 204
    client.post("/e", content=b"not json", headers=FROM_THIS_SITE)
    events = {(e.kind, e.name): e.count for e in _buffer(app).take()}
    assert events == {("click", "nav"): 1, ("click", "share"): 1, ("click", "audio_play"): 1}


def test_beacon_ignores_bots(app: FastAPI, client: TestClient) -> None:
    client.post(
        "/e",
        content=json.dumps({"kind": "click", "name": "nav"}),
        headers={"user-agent": BOT_UA, **FROM_THIS_SITE},
    )
    assert _buffer(app).take() == []


def test_the_site_no_longer_counts_page_views(
    app: FastAPI, client: TestClient, api: respx.MockRouter
) -> None:
    """Spec 0002 CB-1: visits and page views come from Cloudflare Web Analytics."""
    api.get(ARTICLES_URL).mock(return_value=httpx.Response(200, json=page([])))
    assert client.get("/", headers={"referer": "https://www.search.test/q"}).status_code == 200
    assert _buffer(app).take() == []


def test_the_kept_page_view_middleware_still_counts_html_gets_not_bots(
    app: FastAPI, api: respx.MockRouter
) -> None:
    """Turned back on (see app/__init__.py), the middleware counts as it did before spec 0002."""
    app.add_middleware(PageViewMiddleware, buffer=_buffer(app))
    client = TestClient(app, headers={"user-agent": BROWSER_UA})
    api.get(ARTICLES_URL).mock(return_value=httpx.Response(200, json=page([])))
    client.get("/", headers={"referer": "https://www.search.test/q"})
    client.get("/", headers={"user-agent": BOT_UA})
    client.get("/robots.txt")  # not HTML
    events = _buffer(app).take()
    assert len(events) == 1
    event = events[0]
    assert (event.kind, event.name, event.source, event.count, event.visits) == (
        "page",
        "/",
        "search.test",
        1,
        1,
    )


def test_flush_posts_aggregated_events_with_istanbul_day(api: respx.MockRouter) -> None:
    route = api.post(EVENTS_URL).mock(return_value=httpx.Response(200, json={"rows": 2}))
    # 22:30 UTC is already the next day in Istanbul (UTC+3).
    buffer = InsightsBuffer(
        "www.example.test", now=lambda: datetime(2026, 10, 30, 22, 30, tzinfo=UTC)
    )
    buffer.record_page("/", BROWSER_UA, "", "1.1.1.1")
    buffer.record_page("/", BROWSER_UA, "https://www.example.test/articles", "1.1.1.1")
    buffer.record_click("nav", MOBILE_UA, "2.2.2.2")
    client = ApiClient("http://api.test", "site-test-key")
    assert buffer.flush(client) == 2
    events = json.loads(route.calls.last.request.content)["events"]
    by_kind = {e["kind"]: e for e in events}
    assert by_kind["page"] == {
        "day": "2026-10-31",
        "kind": "page",
        "name": "/",
        "device": "desktop",
        "source": "",
        "count": 2,
        "visits": 1,
    }
    assert by_kind["click"]["device"] == "mobile"
    assert buffer.take() == []


def test_failed_flush_keeps_events(api: respx.MockRouter) -> None:
    api.post(EVENTS_URL).mock(return_value=httpx.Response(503))
    buffer = InsightsBuffer("www.example.test")
    buffer.record_click("share", BROWSER_UA, "1.1.1.1")
    assert buffer.flush(ApiClient("http://api.test", "k")) == 0
    assert [e.count for e in buffer.take()] == [1]


def test_rate_limit_per_address() -> None:
    buffer = InsightsBuffer("www.example.test")
    results = [buffer.record_click("nav", BROWSER_UA, "9.9.9.9") for _ in range(70)]
    assert results.count(True) == 60


def test_lifespan_flushes_on_shutdown(app: FastAPI, api: respx.MockRouter) -> None:
    route = api.post(EVENTS_URL).mock(return_value=httpx.Response(200, json={"rows": 1}))
    with TestClient(app, headers={"user-agent": BROWSER_UA}) as client:
        client.post(
            "/e", content=json.dumps({"kind": "click", "name": "share"}), headers=FROM_THIS_SITE
        )
        assert not route.called
    events = json.loads(route.calls.last.request.content)["events"]
    assert [(e["name"], e["count"]) for e in events] == [("share", 1)]
