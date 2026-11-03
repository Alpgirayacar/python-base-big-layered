"""Google sign-in: verifying a Google ID token (OpenID Connect) sent by a client.

The panel (and later a mobile app) runs Google's sign-in itself and sends us the ID token it got.
We check the signature against Google's published keys, the issuer, the audience (one of OUR
client ids), the expiry and that Google verified the address. Only then is the address trusted.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

import jwt
from jwt import PyJWKClient

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
LEEWAY_SECONDS = 30
KEY_CACHE_SECONDS = 3600


class IdentityError(Exception):
    """The token is not a valid sign-in; `code` says why (never the token)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class VerifiedIdentity:
    subject: str
    email: str
    name: str


class IdentityVerifier(ABC):
    @abstractmethod
    def verify(self, id_token: str) -> VerifiedIdentity:
        """The identity in the token, or IdentityError."""


class GoogleIdTokenVerifier(IdentityVerifier):
    def __init__(self, client_ids: list[str], jwks_client: PyJWKClient | None = None) -> None:
        self._client_ids = client_ids
        self._jwks = jwks_client or PyJWKClient(
            GOOGLE_CERTS_URL, cache_keys=True, lifespan=KEY_CACHE_SECONDS, timeout=5
        )

    def verify(self, id_token: str) -> VerifiedIdentity:
        if not self._client_ids:
            raise IdentityError("google_not_configured")
        try:
            key = self._jwks.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256"],
                audience=self._client_ids,
                leeway=LEEWAY_SECONDS,
                options={"require": ["iss", "aud", "exp", "iat", "sub", "email"]},
            )
        except jwt.ExpiredSignatureError:
            raise IdentityError("id_token_expired") from None
        except jwt.PyJWKClientConnectionError:
            raise IdentityError("google_unreachable") from None
        except jwt.PyJWTError:
            raise IdentityError("id_token_invalid") from None
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise IdentityError("id_token_invalid")
        if claims.get("email_verified") is not True:
            raise IdentityError("email_not_verified")
        return VerifiedIdentity(
            subject=str(claims["sub"]),
            email=str(claims["email"]).strip().lower(),
            name=str(claims.get("name", "")),
        )
