"""Google sign-in: OpenID Connect authorization-code flow with PKCE (S256), state and nonce.

1. start(): random state, nonce and PKCE verifier (kept in the session by the caller); the
   browser is sent to Google's account chooser (scope "openid email profile").
2. finish(): the state must match; the code (with the verifier and the client secret) is
   exchanged at Google's token endpoint for an ID token, whose `nonce` claim must match too.
The ID token's SIGNATURE is not checked here: the backend verifies it when the panel hands it on
(POST /api/v1/auth/google) and alone decides who may enter.
"""

import base64
import binascii
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

import httpx

from app.session_store import LoginFlow

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (an address, not a secret)
SCOPES = "openid email profile"
CALLBACK_PATH = "/login/google/callback"
FLOW_SECONDS = 600  # a sign-in started more than ten minutes ago is not finished
TIMEOUT_SECONDS = 10.0


class GoogleSignInError(Exception):
    """The sign-in could not be completed; `code` says why (never carries a secret)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unverified_claims(id_token: str) -> dict[str, Any]:
    """The payload of a JWT, decoded WITHOUT checking its signature (the backend does that)."""
    parts = id_token.split(".")
    if len(parts) != 3:
        raise GoogleSignInError("google_token_invalid")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except binascii.Error, ValueError:
        raise GoogleSignInError("google_token_invalid") from None
    if not isinstance(claims, dict):
        raise GoogleSignInError("google_token_invalid")
    return claims


class GoogleOAuthClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        public_url: str,
        http: httpx.Client | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self.redirect_uri = public_url.rstrip("/") + CALLBACK_PATH
        self._http = http or httpx.Client(timeout=TIMEOUT_SECONDS)
        self._clock = clock

    def start(self) -> tuple[str, LoginFlow]:
        """The address to send the browser to, and what the session keeps until it returns."""
        flow = LoginFlow(
            state=secrets.token_urlsafe(24),
            nonce=secrets.token_urlsafe(24),
            verifier=secrets.token_urlsafe(48),
            started=self._clock(),
        )
        challenge = _b64url(hashlib.sha256(flow.verifier.encode()).digest())
        query = {
            "client_id": self._client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": flow.state,
            "nonce": flow.nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{AUTH_URL}?{urlencode(query)}", flow

    def finish(self, flow: LoginFlow | None, *, state: str | None, code: str | None) -> str:
        """The Google ID token for a valid callback; GoogleSignInError otherwise."""
        if flow is None:
            raise GoogleSignInError("google_no_flow")
        if not state or not secrets.compare_digest(flow.state, state):
            raise GoogleSignInError("google_state_mismatch")
        if not code:
            raise GoogleSignInError("google_cancelled")
        if self._clock() - flow.started > FLOW_SECONDS:
            raise GoogleSignInError("google_flow_expired")
        try:
            response = self._http.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": self.redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": flow.verifier,
                },
                headers={"Accept": "application/json"},
            )
            body = response.json() if response.is_success else None
        except httpx.HTTPError, ValueError:
            raise GoogleSignInError("google_unreachable") from None
        id_token = body.get("id_token") if isinstance(body, dict) else None
        if not isinstance(id_token, str) or not id_token:
            raise GoogleSignInError("google_token_failed")
        claims = unverified_claims(id_token)
        nonce = claims.get("nonce")
        if not isinstance(nonce, str) or not secrets.compare_digest(nonce, flow.nonce):
            raise GoogleSignInError("google_nonce_mismatch")
        if claims.get("aud") != self._client_id:
            raise GoogleSignInError("google_token_invalid")
        return id_token
