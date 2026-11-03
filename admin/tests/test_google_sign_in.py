"""Google sign-in: authorization-code flow with PKCE, state and nonce, handed to the backend."""

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import respx
from flask.testing import FlaskClient

from app.google_oauth import AUTH_URL, TOKEN_URL
from tests.conftest import API, GOOGLE_CLIENT_ID, csrf_token, fake_id_token, problem, token_pair


def _start(client: FlaskClient, next_path: str = "/articles") -> dict[str, str]:
    response = client.post(
        "/login/google", data={"csrf_token": csrf_token(client), "next": next_path}
    )
    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith(AUTH_URL + "?")
    return {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}


def test_start_sends_pkce_state_and_nonce(client: FlaskClient) -> None:
    query = _start(client)
    assert query["client_id"] == GOOGLE_CLIENT_ID
    assert query["redirect_uri"] == "http://panel.test/login/google/callback"
    assert query["scope"] == "openid email profile"
    assert query["response_type"] == "code"
    assert query["code_challenge_method"] == "S256"
    assert query["state"] and query["nonce"] and query["code_challenge"]
    with client.session_transaction() as session:
        verifier = session["google_flow"]["verifier"]
    digest = hashlib.sha256(verifier.encode()).digest()
    assert query["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def test_callback_state_mismatch_rejected(
    client: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    _start(client)
    google = api.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={}))
    response = client.get("/login/google/callback?state=forged&code=abc")
    assert response.status_code == 400
    assert ui_texts["google_state_mismatch"] in response.get_data(as_text=True)
    assert not google.called
    with client.session_transaction() as session:
        assert "access_token" not in session
        assert "google_flow" not in session  # the flow is single use


def test_callback_success_stores_tokens(client: FlaskClient, api: respx.MockRouter) -> None:
    query = _start(client, "/articles?status=draft")
    id_token = fake_id_token(
        {"aud": GOOGLE_CLIENT_ID, "nonce": query["nonce"], "email": "editor@example.com"}
    )
    google = api.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"id_token": id_token, "access_token": "g"})
    )
    backend = api.post(f"{API}/auth/google").mock(
        return_value=httpx.Response(200, json=token_pair(7))
    )
    me = api.get(f"{API}/auth/me").mock(
        return_value=httpx.Response(
            200, json={"id": 3, "email": "editor@example.com", "role": "editor"}
        )
    )
    response = client.get(f"/login/google/callback?state={query['state']}&code=auth-code")
    assert response.status_code == 302
    assert response.headers["Location"] == "/articles?status=draft"
    sent = parse_qs(google.calls.last.request.content.decode())
    assert sent["code"] == ["auth-code"]
    assert sent["grant_type"] == ["authorization_code"]
    assert sent["code_verifier"][0]
    assert json.loads(backend.calls.last.request.content) == {
        "id_token": id_token,
        "client": "panel",
    }
    assert me.calls.last.request.headers["Authorization"] == "Bearer access-7"
    with client.session_transaction() as session:
        assert session["access_token"] == "access-7"
        assert session["refresh_token"] == token_pair(7)["refresh_token"]
        assert session["role"] == "editor"
        assert session.permanent


def test_callback_nonce_mismatch_rejected(client: FlaskClient, api: respx.MockRouter) -> None:
    query = _start(client)
    id_token = fake_id_token({"aud": GOOGLE_CLIENT_ID, "nonce": "other"})
    api.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": id_token}))
    backend = api.post(f"{API}/auth/google").mock(return_value=httpx.Response(200))
    response = client.get(f"/login/google/callback?state={query['state']}&code=c")
    assert response.status_code == 400
    assert not backend.called


def test_address_not_in_user_list_shows_turkish_message(
    client: FlaskClient, api: respx.MockRouter, ui_texts: dict[str, str]
) -> None:
    query = _start(client)
    id_token = fake_id_token({"aud": GOOGLE_CLIENT_ID, "nonce": query["nonce"]})
    api.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": id_token}))
    api.post(f"{API}/auth/google").mock(
        return_value=httpx.Response(403, json=problem(403, "user_not_allowed"))
    )
    response = client.get(f"/login/google/callback?state={query['state']}&code=c")
    assert response.status_code == 403
    assert ui_texts["user_not_allowed"] in response.get_data(as_text=True)
    with client.session_transaction() as session:
        assert "access_token" not in session
