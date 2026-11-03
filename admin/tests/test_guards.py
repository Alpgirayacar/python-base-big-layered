"""Login required, CSRF, open redirects, security headers, health check, role pages."""

import httpx
import pytest
import respx
from flask.testing import FlaskClient

from app.security import safe_next_path
from tests.conftest import API, csrf_token, sign_in_session, signed_in_csrf, token_pair


def test_pages_require_login(client: FlaskClient) -> None:
    response = client.get("/articles?status=draft")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login?next=")
    assert response.headers["Location"] == "/login?next=/articles?status%3Ddraft"


def test_post_without_session_goes_to_login_not_csrf_error(client: FlaskClient) -> None:
    response = client.post("/articles/new", data={"title": "x"})
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login")


def test_health_and_login_are_public(client: FlaskClient) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/login").status_code == 200


def test_csrf_rejects_form_without_token(signed_in: FlaskClient, api: respx.MockRouter) -> None:
    logout = api.post(f"{API}/auth/logout").mock(return_value=httpx.Response(204))
    response = signed_in.post("/logout", data={})
    assert response.status_code == 400
    assert not logout.called
    with signed_in.session_transaction() as session:
        assert session.get("access_token") == "access-1"  # still signed in


def test_csrf_rejects_login_form_without_token(client: FlaskClient, api: respx.MockRouter) -> None:
    dev = api.post(f"{API}/auth/dev-login").mock(return_value=httpx.Response(200))
    assert client.post("/login/dev", data={}).status_code == 400
    assert not dev.called


def test_logout_with_token_signs_out_at_backend(
    signed_in: FlaskClient, api: respx.MockRouter
) -> None:
    logout = api.post(f"{API}/auth/logout").mock(return_value=httpx.Response(204))
    token = signed_in_csrf(signed_in)
    response = signed_in.post("/logout", data={"csrf_token": token})
    assert response.status_code == 302
    assert logout.called
    with signed_in.session_transaction() as session:
        assert "access_token" not in session


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/",
        "//evil.example/x",
        "/\\evil.example",
        "javascript:alert(1)",
        "http:/evil.example",
        "",
    ],
)
def test_safe_next_path_refuses_other_sites(target: str) -> None:
    assert safe_next_path(target) == "/"


def test_safe_next_path_keeps_internal_paths() -> None:
    assert safe_next_path("/articles?status=draft") == "/articles?status=draft"


def test_dev_login_open_redirect_blocked(client: FlaskClient, api: respx.MockRouter) -> None:
    api.post(f"{API}/auth/dev-login").mock(return_value=httpx.Response(200, json=token_pair()))
    api.get(f"{API}/auth/me").mock(
        return_value=httpx.Response(200, json={"id": 1, "email": "dev@localhost", "role": "admin"})
    )
    token = csrf_token(client)
    response = client.post(
        "/login/dev", data={"csrf_token": token, "next": "https://evil.example/steal"}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_dev_login_returns_to_internal_path(client: FlaskClient, api: respx.MockRouter) -> None:
    dev = api.post(f"{API}/auth/dev-login").mock(
        return_value=httpx.Response(200, json=token_pair())
    )
    api.get(f"{API}/auth/me").mock(
        return_value=httpx.Response(200, json={"id": 1, "email": "dev@localhost", "role": "admin"})
    )
    token = csrf_token(client)
    response = client.post("/login/dev", data={"csrf_token": token, "next": "/tags"})
    assert response.headers["Location"] == "/tags"
    assert dev.calls.last.request.content == b'{"client":"panel"}'
    with client.session_transaction() as session:
        assert session["access_token"] == "access-1"
        assert session["role"] == "admin"


def test_dev_login_button_only_when_enabled(make_app, ui_texts: dict[str, str]) -> None:  # type: ignore[no-untyped-def]
    on = make_app(dev_login=True).test_client().get("/login").get_data(as_text=True)
    off = make_app(dev_login=False).test_client().get("/login").get_data(as_text=True)
    assert ui_texts["dev_login_button"] in on
    assert ui_texts["dev_login_button"] not in off


def test_security_headers_on_every_response(client: FlaskClient) -> None:
    for response in (client.get("/login"), client.get("/healthz"), client.get("/articles")):
        csp = response.headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert "img-src 'self' http://files.test" in csp
        assert "media-src 'self' http://files.test" in csp
        assert "frame-ancestors 'none'" in csp
        assert "form-action 'self'" in csp
        assert "unsafe-inline" not in csp
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "same-origin"
        assert response.headers["Cache-Control"] == "no-store"


def test_session_cookie_flags(make_app, api: respx.MockRouter) -> None:  # type: ignore[no-untyped-def]
    client = make_app(secure_cookies=True, dev_login=False).test_client()
    client.get("/login")
    response = client.post("/login/google", data={"csrf_token": csrf_token(client)})
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=Lax" in cookie


def test_role_pages_hidden_from_editors(
    client: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    sign_in_session(client, role="editor")
    users = api.get(f"{API}/users").mock(return_value=httpx.Response(200, json=[]))
    response = client.get("/users")
    assert response.status_code == 403
    assert ui_texts["forbidden"] in response.get_data(as_text=True)
    assert not users.called


def test_backend_403_shows_forbidden_page(
    signed_in: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    api.get(f"{API}/users").mock(
        return_value=httpx.Response(403, json={"status": 403, "code": "forbidden_role"})
    )
    response = signed_in.get("/users")
    assert response.status_code == 403
    assert ui_texts["forbidden"] in response.get_data(as_text=True)
