"""Spec 0002: visits and page views on the start page and the visit history come from Cloudflare
Web Analytics (through the backend), with a clear notice when it is off or fails."""

from typing import Any

import httpx
import pytest
import respx
from flask.testing import FlaskClient

from tests.conftest import API, sign_in_session

CLICKS = {
    "days": 30,
    "pages_per_day": [],
    "top_pages": [],
    "top_clicks": [{"name": "share", "count": 17}],
    "devices": [],
    "sources": [],
}


def cloudflare(state: str = "ok", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "state": state,
        "error": "",
        "days": 30,
        "page_views": None,
        "visits": None,
        "fetched_at": None,
        "lists": {},
        "kept": [{"day": "2026-11-26", "page_views": 88, "visits": 77}],
    }
    if state == "ok":
        data |= {
            "page_views": 4321,
            "visits": 1234,
            "fetched_at": "2026-11-27T06:00:00Z",
            "lists": {
                "pages": [{"name": "/live-page", "count": 7, "visits": 3}],
                "countries": [{"name": "Turkey", "count": 7, "visits": 3}],
                "sources": [{"name": "", "count": 5, "visits": 2}],
                "devices": [{"name": "mobile", "count": 7, "visits": 3}],
            },
        }
    data.update(overrides)
    return data


def history(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "configured": True,
        "range": {"first": "2026-10-01", "last": "2026-11-30", "notice": "", "days": 61},
        "page_views": 21,
        "visits": 6,
        "per_day": [
            {"day": "2026-10-30", "page_views": 5, "visits": 2},
            {"day": "2026-11-03", "page_views": 16, "visits": 4},
        ],
        "per_month": [
            {"month": "2026-10-01", "page_views": 5, "visits": 2},
            {"month": "2026-11-01", "page_views": 16, "visits": 4},
        ],
        "lists": {
            "pages": [{"name": "/<script>alert(1)</script>", "count": 21, "visits": 6}],
            "countries": [],
            "sources": [],
            "devices": [],
        },
        "first_kept": "2026-10-30",
        "last_kept": "2026-11-03",
        "fetched_at": "2026-11-27T06:00:00Z",
        "missing_days": 59,
        "shows_days": True,
    }
    data.update(overrides)
    return data


@pytest.fixture
def clicks(api: respx.MockRouter) -> respx.Route:
    return api.get(f"{API}/analytics/summary").mock(return_value=httpx.Response(200, json=CLICKS))


def _dashboard(
    client: FlaskClient, api: respx.MockRouter, data: dict[str, Any], path: str = "/"
) -> tuple[str, respx.Route]:
    route = api.get(f"{API}/analytics/cloudflare").mock(return_value=httpx.Response(200, json=data))
    response = client.get(path)
    assert response.status_code == 200
    return response.get_data(as_text=True), route


# --- start page (CB-4) ---------------------------------------------------------------------------


def test_with_cloudflare_the_start_page_shows_its_numbers_lists_and_kept_days(
    signed_in: FlaskClient,
    api: respx.MockRouter,
    clicks: respx.Route,
    ui_texts: dict[str, str],
) -> None:
    html, route = _dashboard(signed_in, api, cloudflare(days=7), "/?days=7")
    assert ui_texts["cloudflare_source_note"] in html
    assert ">1234<" in html and ">4321<" in html and "/live-page" in html
    assert "27.11.2026 09:00" in html  # fetched at 06:00 UTC, shown in local time
    assert "26.11.2026" in html and ">77<" in html  # the kept day
    assert 'href="/visits"' in html
    assert route.calls.last.request.url.params["days"] == "7"
    assert clicks.calls.last.request.url.params["days"] == "7"


def test_an_unknown_period_falls_back_to_thirty_days(
    signed_in: FlaskClient, api: respx.MockRouter, clicks: respx.Route
) -> None:
    _, route = _dashboard(signed_in, api, cloudflare(), "/?days=365")
    assert route.calls.last.request.url.params["days"] == "30"


def test_without_the_token_the_start_page_says_so_and_shows_no_visit_numbers(
    signed_in: FlaskClient,
    api: respx.MockRouter,
    clicks: respx.Route,
    ui_texts: dict[str, str],
) -> None:
    html, _ = _dashboard(signed_in, api, cloudflare("off", kept=[]))
    assert ui_texts["cloudflare_source_note"] in html
    assert 'data-code="cloudflare_off"' in html and "set_env.py --cloudflare" in html
    assert 'class="stat-value"' not in html
    assert "<td>17</td>" in html  # the site's own clicks still show


def test_when_cloudflare_fails_the_start_page_says_why_and_shows_no_numbers(
    signed_in: FlaskClient,
    api: respx.MockRouter,
    clicks: respx.Route,
    ui_texts: dict[str, str],
) -> None:
    html, _ = _dashboard(signed_in, api, cloudflare("failed", error="auth"))
    assert 'data-code="cloudflare_failed"' in html
    assert ui_texts["cloudflare_error_auth"] in html
    assert 'class="stat-value"' not in html and "/live-page" not in html


# --- history page (CB-5) -------------------------------------------------------------------------


def test_the_history_page_shows_months_days_and_escapes_cloudflares_names(
    api: respx.MockRouter, client: FlaskClient, ui_texts: dict[str, str]
) -> None:
    sign_in_session(client, role="editor")
    route = api.get(f"{API}/analytics/cloudflare/history").mock(
        return_value=httpx.Response(200, json=history())
    )
    html = client.get("/visits?first=2026-10-01&last=2026-11-30").get_data(as_text=True)
    params = route.calls.last.request.url.params
    assert (params["first"], params["last"]) == ("2026-10-01", "2026-11-30")
    assert ui_texts["cloudflare_source_note"] in html
    assert ">21<" in html and ">6<" in html
    assert ui_texts["month_november"] + " 2026" in html and "03.11.2026" in html
    assert "<script>alert(1)" not in html and "&lt;script&gt;alert(1)" in html
    assert 'value="2026-10-01"' in html and 'value="2026-11-30"' in html


def test_a_long_range_hides_the_daily_table_and_a_bad_one_shows_a_notice(
    signed_in: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    fallback = {"first": "2025-12-01", "last": "2026-11-26", "notice": "invalid", "days": 361}
    api.get(f"{API}/analytics/cloudflare/history").mock(
        return_value=httpx.Response(
            200, json=history(range=fallback, shows_days=False, configured=False)
        )
    )
    html = signed_in.get("/visits?first=2026-05-01&last=2026-04-01").get_data(as_text=True)
    assert 'data-code="range_invalid"' in html and 'data-code="cloudflare_off"' in html
    assert ui_texts["daily_table_limit"] in html
    assert 'id="days-title"' not in html  # no daily table
