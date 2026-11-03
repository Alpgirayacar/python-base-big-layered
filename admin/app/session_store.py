"""What the panel keeps in the signed session cookie: the backend tokens, who is signed in, and
the half-finished Google sign-in. Nothing else reads or writes `flask.session` directly."""

from dataclasses import dataclass
from typing import Any

from flask import session

ROLE_EDITOR = "editor"
ROLE_ADMIN = "admin"
ROLE_SUPERADMIN = "superadmin"
RANK = {ROLE_EDITOR: 1, ROLE_ADMIN: 2, ROLE_SUPERADMIN: 3}

_ACCESS = "access_token"
_REFRESH = "refresh_token"
_EMAIL = "email"
_ROLE = "role"
_FLOW = "google_flow"
_NEXT = "next_path"


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int


@dataclass(frozen=True)
class SignedInUser:
    email: str
    role: str

    def at_least(self, role: str) -> bool:
        return RANK.get(self.role, 0) >= RANK.get(role, 99)


@dataclass(frozen=True)
class LoginFlow:
    """One Google sign-in in progress: what the callback must check."""

    state: str
    nonce: str
    verifier: str
    started: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "nonce": self.nonce,
            "verifier": self.verifier,
            "started": self.started,
        }

    @classmethod
    def from_dict(cls, data: object) -> LoginFlow | None:
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                state=str(data["state"]),
                nonce=str(data["nonce"]),
                verifier=str(data["verifier"]),
                started=float(data["started"]),
            )
        except KeyError, TypeError, ValueError:
            return None


class TokenStore:
    """The session cookie seen as a token store. Only valid inside a request."""

    @property
    def access_token(self) -> str | None:
        value = session.get(_ACCESS)
        return value if isinstance(value, str) and value else None

    @property
    def refresh_token(self) -> str | None:
        value = session.get(_REFRESH)
        return value if isinstance(value, str) and value else None

    @property
    def is_signed_in(self) -> bool:
        return self.access_token is not None and self.refresh_token is not None

    def save(self, pair: TokenPair) -> None:
        """Store a new pair. Refresh tokens are single use: the old one is gone for good."""
        session.permanent = True
        session[_ACCESS] = pair.access_token
        session[_REFRESH] = pair.refresh_token

    def remember_user(self, email: str, role: str) -> None:
        session[_EMAIL] = email
        session[_ROLE] = role

    @property
    def user(self) -> SignedInUser | None:
        if not self.is_signed_in:
            return None
        return SignedInUser(email=str(session.get(_EMAIL, "")), role=str(session.get(_ROLE, "")))

    def clear(self) -> None:
        session.clear()

    # --- the Google sign-in in progress -------------------------------------------------

    def start_flow(self, flow: LoginFlow, next_path: str) -> None:
        session[_FLOW] = flow.to_dict()
        session[_NEXT] = next_path

    def take_flow(self) -> LoginFlow | None:
        """The flow, removed from the session: a callback can be used once only."""
        return LoginFlow.from_dict(session.pop(_FLOW, None))

    def remember_next(self, next_path: str) -> None:
        session[_NEXT] = next_path

    def take_next(self) -> str:
        value = session.pop(_NEXT, "")
        return value if isinstance(value, str) else ""
