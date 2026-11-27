"""Spec 0002 CB-6: which clicks count (bizesor's ClickFilter tests, plus the beacon end to end)."""

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import SiteApplication
from app.clicks import CLICK_REPEAT_SECONDS, ClickFilter, ClientAddress
from tests.conftest import BROWSER_UA

PUBLIC_IP = "81.214.10.20"


def _request(headers: dict[str, str], ip: str = PUBLIC_IP) -> Request:
    scope: dict[str, Any] = {
        "type": "http",
        "method": "POST",
        "path": "/e",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (ip, 1234),
    }
    return Request(scope)


@pytest.mark.parametrize(
    ("headers", "same"),
    [
        ({"sec-fetch-site": "same-origin"}, True),
        ({"sec-fetch-site": "cross-site", "origin": "https://www.example.test"}, False),
        ({"sec-fetch-site": "none"}, False),
        ({"origin": "https://www.example.test", "host": "www.example.test"}, True),
        ({"origin": "https://other-site.test", "host": "www.example.test"}, False),
        ({"host": "www.example.test"}, False),
    ],
)
def test_only_requests_from_this_sites_pages_count(headers: dict[str, str], same: bool) -> None:
    assert ClickFilter.same_origin(_request(headers)) is same


@pytest.mark.parametrize(
    ("ip", "private"),
    [
        ("127.0.0.1", True),
        ("172.18.0.5", True),
        ("10.1.2.3", True),
        ("192.168.1.9", True),
        ("::1", True),
        ("fd00::1", True),
        (PUBLIC_IP, False),
        ("2a02:4780::1", False),
        ("testclient", False),
    ],
)
def test_private_addresses_never_count(ip: str, private: bool) -> None:
    assert ClickFilter.private(ip) is private


def test_an_ipv6_client_is_grouped_by_its_64_network() -> None:
    assert ClientAddress("2a02:4780:1:2:aaaa::1").group == "2a02:4780:1:2::/64"
    assert ClientAddress("::ffff:1.2.3.4").group == "1.2.3.4"
    assert ClientAddress(PUBLIC_IP).group == PUBLIC_IP


def test_the_same_click_within_two_seconds_counts_once() -> None:
    moment = [100.0]
    clicks = ClickFilter(now=lambda: moment[0])
    assert clicks.repeat("a", "share") is False
    moment[0] += CLICK_REPEAT_SECONDS / 2
    assert clicks.repeat("a", "share") is True
    assert clicks.repeat("a", "nav") is False and clicks.repeat("b", "share") is False
    moment[0] += CLICK_REPEAT_SECONDS
    assert clicks.repeat("a", "share") is False


# --- the beacon end to end -------------------------------------------------------------------


@pytest.fixture
def send(app: FastAPI) -> Callable[..., None]:
    def _send(name: str, ip: str = PUBLIC_IP, **headers: str) -> None:
        client = TestClient(app, client=(ip, 5000), headers={"user-agent": BROWSER_UA})
        body = json.dumps({"kind": "click", "name": name})
        sent = {key.replace("_", "-"): value for key, value in headers.items()}
        assert client.post("/e", content=body, headers=sent).status_code == 204

    return _send


def _counted(app: FastAPI) -> dict[str, int]:
    site: SiteApplication = app.state.site
    return {e.name: e.count for e in site.insights.take()}


def test_a_click_from_this_site_counts_once_within_two_seconds(
    app: FastAPI, send: Callable[..., None]
) -> None:
    send("share", sec_fetch_site="same-origin")
    send("share", sec_fetch_site="same-origin")
    assert _counted(app) == {"share": 1}


def test_clicks_from_elsewhere_or_from_a_private_address_never_count(
    app: FastAPI, send: Callable[..., None]
) -> None:
    send("share", sec_fetch_site="cross-site")
    send("share")  # neither Sec-Fetch-Site nor Origin
    send("share", origin="https://other-site.test")
    send("share", ip="172.18.0.5", sec_fetch_site="same-origin")
    assert _counted(app) == {}
