import json
import re

import httpx
import respx
from fastapi.testclient import TestClient

from tests.conftest import CONTACT_URL

FIELDS = {"name": "Ali", "email": "ali@example.test", "subject": "Hello", "body": "A message"}


def _token(client: TestClient) -> str:
    response = client.get("/contact")
    assert response.status_code == 200
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match
    return match.group(1)


def test_post_without_csrf_token_is_refused(client: TestClient, api: respx.MockRouter) -> None:
    route = api.post(CONTACT_URL).mock(return_value=httpx.Response(201, json={"id": 1}))
    response = client.post("/contact", data=FIELDS)
    assert response.status_code == 403
    assert not route.called


def test_post_with_forged_token_is_refused(client: TestClient, api: respx.MockRouter) -> None:
    route = api.post(CONTACT_URL).mock(return_value=httpx.Response(201, json={"id": 1}))
    _token(client)
    response = client.post("/contact", data={**FIELDS, "csrf_token": "abc.def"})
    assert response.status_code == 403
    assert not route.called


def test_post_with_token_reaches_backend(client: TestClient, api: respx.MockRouter) -> None:
    route = api.post(CONTACT_URL).mock(return_value=httpx.Response(201, json={"id": 1}))
    token = _token(client)
    response = client.post("/contact", data={**FIELDS, "csrf_token": token})
    assert response.status_code == 200
    assert 'data-contact="sent"' in response.text
    sent = json.loads(route.calls.last.request.content)
    assert sent["name"] == "Ali" and sent["email"] == "ali@example.test"
    assert sent["captcha_token"] == ""
    assert sent["remote_ip"] == "testclient"


def test_honeypot_drops_message(client: TestClient, api: respx.MockRouter) -> None:
    route = api.post(CONTACT_URL).mock(return_value=httpx.Response(201, json={"id": 1}))
    token = _token(client)
    data = {**FIELDS, "csrf_token": token, "website": "http://spam.test"}
    response = client.post("/contact", data=data)
    assert response.status_code == 200
    assert not route.called


def test_backend_rejection_shows_error(client: TestClient, api: respx.MockRouter) -> None:
    api.post(CONTACT_URL).mock(return_value=httpx.Response(422, json={"code": "captcha_failed"}))
    token = _token(client)
    response = client.post("/contact", data={**FIELDS, "csrf_token": token})
    assert response.status_code == 422
    assert 'role="alert"' in response.text
    assert 'value="Ali"' in response.text


def test_turnstile_widget_only_with_key(make_app) -> None:  # type: ignore[no-untyped-def]
    with_key = TestClient(make_app(turnstile_site_key="0x123"), base_url="https://testserver")
    response = with_key.get("/contact")
    assert 'data-sitekey="0x123"' in response.text
    assert "https://challenges.cloudflare.com" in response.headers["content-security-policy"]
    without = TestClient(make_app(), base_url="https://testserver")
    response = without.get("/contact")
    assert "cf-turnstile" not in response.text
    assert "challenges.cloudflare.com" not in response.headers["content-security-policy"]
