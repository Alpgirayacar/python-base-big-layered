"""Expired access tokens are refreshed once (single-use refresh tokens); failures sign out."""

import json

import httpx
import pytest
import respx
from flask.testing import FlaskClient

from tests.conftest import API, problem, token_pair

EMPTY_SUMMARY = {
    "days": 30,
    "pages_per_day": [],
    "top_pages": [],
    "top_clicks": [],
    "devices": [],
    "sources": [],
}
# The start page also asks for the Cloudflare numbers (spec 0002); here Cloudflare is off.
CLOUDFLARE_OFF = {
    "state": "off",
    "error": "",
    "days": 30,
    "page_views": None,
    "visits": None,
    "fetched_at": None,
    "lists": {},
    "kept": [],
}


@pytest.fixture(autouse=True)
def cloudflare(api: respx.MockRouter) -> respx.Route:
    return api.get(f"{API}/analytics/cloudflare").mock(
        return_value=httpx.Response(200, json=CLOUDFLARE_OFF)
    )


def test_refresh_on_token_expired_then_retry(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    summary = api.get(f"{API}/analytics/summary").mock(
        side_effect=[
            httpx.Response(401, json=problem(401, "token_expired")),
            httpx.Response(200, json=EMPTY_SUMMARY),
        ]
    )
    refresh = api.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(200, json=token_pair(2))
    )
    response = signed_in.get("/")
    assert response.status_code == 200
    assert refresh.call_count == 1
    assert json.loads(refresh.calls.last.request.content) == {"refresh_token": "refresh-1"}
    assert summary.calls[0].request.headers["Authorization"] == "Bearer access-1"
    assert summary.calls[1].request.headers["Authorization"] == "Bearer access-2"
    with signed_in.session_transaction() as session:
        # The NEW pair is kept: the old refresh token is spent.
        assert session["access_token"] == "access-2"
        assert session["refresh_token"] == token_pair(2)["refresh_token"]


def test_refresh_failure_signs_out(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    api.get(f"{API}/analytics/summary").mock(
        return_value=httpx.Response(401, json=problem(401, "token_expired"))
    )
    api.post(f"{API}/auth/refresh").mock(
        return_value=httpx.Response(401, json=problem(401, "refresh_reused"))
    )
    response = signed_in.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login")
    with signed_in.session_transaction() as session:
        assert "access_token" not in session
        assert "refresh_token" not in session


def test_other_401_signs_out_without_refresh(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    api.get(f"{API}/analytics/summary").mock(
        return_value=httpx.Response(401, json=problem(401, "session_ended"))
    )
    refresh = api.post(f"{API}/auth/refresh").mock(return_value=httpx.Response(200))
    response = signed_in.get("/")
    assert response.status_code == 302
    assert not refresh.called


def test_dashboard_shows_the_sites_own_clicks_but_not_its_own_page_views(
    signed_in: FlaskClient, api: respx.MockRouter
) -> None:
    """Spec 0002: page views come from Cloudflare only; clicks stay the site's own count."""
    data = EMPTY_SUMMARY | {
        "top_pages": [{"name": "/own-counted-page", "count": 42}],
        "top_clicks": [{"name": "share", "count": 17}],
    }
    route = api.get(f"{API}/analytics/summary").mock(return_value=httpx.Response(200, json=data))
    html = signed_in.get("/").get_data(as_text=True)
    assert "share" in html and "<td>17</td>" in html
    assert "/own-counted-page" not in html and "<td>42</td>" not in html
    assert route.calls.last.request.url.params["days"] == "30"
