"""CSRF protection for the site's own forms: a signed double-submit token.

The token is "<nonce>.<signature>" where signature = HMAC-SHA256(secret, nonce). It goes to the
browser twice: in a cookie (HttpOnly, SameSite=Strict) and in a hidden form field. A POST is
accepted only when both copies are present, equal, and the signature verifies, so another site can
neither read the cookie nor forge a token that matches it.
"""

import hashlib
import hmac
import secrets


class CsrfTokens:
    COOKIE_NAME = "csrf_token"
    FIELD_NAME = "csrf_token"
    MAX_AGE_SECONDS = 2 * 60 * 60
    _DOMAIN = b"site-csrf-v1"

    def __init__(self, secret: bytes) -> None:
        if not secret:
            raise ValueError("secret must not be empty")
        # Domain separation: the same configured secret may serve other purposes.
        self._key = hmac.new(secret, self._DOMAIN, hashlib.sha256).digest()

    def issue(self) -> str:
        nonce = secrets.token_urlsafe(32)
        return f"{nonce}.{self._sign(nonce)}"

    def is_valid(self, token: str | None) -> bool:
        if not token or len(token) > 256 or token.count(".") != 1:
            return False
        nonce, signature = token.split(".")
        return bool(nonce) and hmac.compare_digest(signature, self._sign(nonce))

    def verify(self, cookie_token: str | None, form_token: str | None) -> bool:
        if not cookie_token or not form_token:
            return False
        if not hmac.compare_digest(cookie_token.encode(), form_token.encode()):
            return False
        return self.is_valid(cookie_token)

    def _sign(self, nonce: str) -> str:
        return hmac.new(self._key, nonce.encode(), hashlib.sha256).hexdigest()
