"""Who is calling, and the sign-in lifecycle (docs/security.md, AuthN / AuthZ).

Callers:
  person     Authorization: Bearer <access token>. Our own HS256 JWT, 15 minutes, naming the user
             (`sub`) and the sign-in session (`sid`). The role is never read from the token: the
             user and the session are loaded on every request, so a deactivated user or a revoked
             session is out at once.
  site       X-Api-Key: <SITE_API_KEY>, compared in constant time. Reads published content only.
  anonymous  nothing (only the health check accepts it).

Sign-in is Google only: the client sends a Google ID token, we verify it (app.integrations) and
look the address up in admin_users. Refresh tokens are opaque, stored as sha256, single use:
each refresh returns a new pair; presenting a used one revokes the whole session (token theft).
"""

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

import jwt

from app.core.clock import Clock
from app.core.config import Settings
from app.core.errors import AuthenticationError, PermissionDeniedError, ServiceUnavailableError
from app.integrations.identity import IdentityError, IdentityVerifier
from app.models.users import (
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_SUPERADMIN,
    AdminUser,
    AuthSession,
    RefreshToken,
)
from app.repositories.unit_of_work import UnitOfWork

logger = logging.getLogger("app.auth")

ANONYMOUS = "anonymous"
SITE = "site"
# The roles under names the API layer may import (it may not import app.models: FD-2).
EDITOR = ROLE_EDITOR
ADMIN = ROLE_ADMIN
SUPERADMIN = ROLE_SUPERADMIN
ALGORITHM = "HS256"
LEEWAY_SECONDS = 10
DEV_EMAIL = "dev@localhost"
CLIENTS = frozenset({"panel", "mobile"})
# Higher number = more rights; every role may do what the roles below it may.
RANK = {ANONYMOUS: 0, SITE: 1, ROLE_EDITOR: 2, ROLE_ADMIN: 3, ROLE_SUPERADMIN: 4}


@dataclass(frozen=True)
class Caller:
    kind: str
    user_id: int | None = None
    email: str | None = None
    session_id: int | None = None

    @property
    def is_person(self) -> bool:
        return self.kind in (ROLE_EDITOR, ROLE_ADMIN, ROLE_SUPERADMIN)

    def at_least(self, kind: str) -> bool:
        return RANK[self.kind] >= RANK[kind]


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "Bearer"  # noqa: S105 (the scheme name, not a secret)


class AccessTokenService:
    """Signs and checks our access tokens. Only HS256 is accepted (never `none`)."""

    def __init__(self, settings: Settings, clock: Clock) -> None:
        self._secret = settings.jwt_secret.get_secret_value()
        self._issuer = f"{settings.app_name}-api"
        self._audience = f"{settings.app_name}-clients"
        self.lifetime = timedelta(minutes=settings.access_token_minutes)
        self._clock = clock

    def issue(self, user: AdminUser, session: AuthSession) -> str:
        now = self._clock.now()
        claims = {
            "iss": self._issuer,
            "aud": self._audience,
            "typ": "access",
            "sub": str(user.id),
            "sid": str(session.id),
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int((now + self.lifetime).timestamp()),
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def read(self, token: str) -> tuple[int, int]:
        """(user id, session id) of a valid token; AuthenticationError otherwise."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                audience=self._audience,
                issuer=self._issuer,
                options={
                    "require": ["exp", "iat", "nbf", "sub", "sid", "aud", "iss", "typ", "jti"],
                    # Time is checked below against our Clock (testable, one source of "now").
                    "verify_exp": False,
                    "verify_nbf": False,
                    "verify_iat": False,
                },
            )
        except jwt.PyJWTError:
            raise AuthenticationError("token_invalid") from None
        if claims.get("typ") != "access":
            raise AuthenticationError("token_invalid")
        now = self._clock.now().timestamp()
        try:
            expires, not_before = float(claims["exp"]), float(claims["nbf"])
        except TypeError, ValueError:
            raise AuthenticationError("token_invalid") from None
        if now > expires + LEEWAY_SECONDS:
            raise AuthenticationError("token_expired")
        if now < not_before - LEEWAY_SECONDS:
            raise AuthenticationError("token_invalid")
        try:
            return int(claims["sub"]), int(claims["sid"])
        except TypeError, ValueError:
            raise AuthenticationError("token_invalid") from None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(
        self,
        uow: UnitOfWork,
        tokens: AccessTokenService,
        identity: IdentityVerifier,
        settings: Settings,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._tokens = tokens
        self._identity = identity
        self._site_key = settings.site_api_key.get_secret_value()
        self._dev_login = settings.auth_dev_login
        self._refresh_lifetime = timedelta(days=settings.refresh_token_days)
        self._clock = clock

    # --- identifying a request -------------------------------------------------

    def identify(self, authorization: str | None, api_key: str | None) -> Caller:
        if authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                raise AuthenticationError("token_invalid")
            return self._person(token.strip())
        if api_key:
            if not hmac.compare_digest(api_key.encode(), self._site_key.encode()):
                raise AuthenticationError("key_invalid")
            return Caller(SITE)
        return Caller(ANONYMOUS)

    def _person(self, token: str) -> Caller:
        user_id, session_id = self._tokens.read(token)
        session = self._uow.auth_sessions.get(session_id)
        if (
            session is None
            or session.user_id != user_id
            or not session.is_active_at(self._clock.now())
        ):
            raise AuthenticationError("session_ended")
        user = session.user
        if not user.is_active:
            raise AuthenticationError("user_not_allowed")
        return Caller(user.role, user.id, user.email, session.id)

    # --- signing in and out ----------------------------------------------------

    def sign_in_with_google(self, id_token: str, client: str) -> TokenPair:
        try:
            identity = self._identity.verify(id_token)
        except IdentityError as exc:
            if exc.code in ("google_not_configured", "google_unreachable"):
                raise ServiceUnavailableError(exc.code) from None
            raise AuthenticationError(exc.code) from None
        user = self._uow.users.by_email(identity.email)
        if user is None or not user.is_active:
            # Same answer for "unknown" and "deactivated": the address list is not probed.
            raise PermissionDeniedError("user_not_allowed")
        if not user.name and identity.name:
            user.name = identity.name[:200]
        return self._open_session(user, client)

    def sign_in_as_developer(self, client: str) -> TokenPair:
        """Local only (AUTH_DEV_LOGIN, refused in production by Settings)."""
        if not self._dev_login:
            raise PermissionDeniedError("dev_login_off")
        user = self._uow.users.by_email(DEV_EMAIL)
        if user is None:
            user = self._uow.users.add(
                AdminUser(email=DEV_EMAIL, name="Developer", role=ROLE_SUPERADMIN)
            )
        return self._open_session(user, client)

    def refresh(self, refresh_token: str) -> TokenPair:
        now = self._clock.now()
        found = self._uow.refresh_tokens.by_hash(hash_token(refresh_token))
        if found is None:
            raise AuthenticationError("refresh_invalid")
        session = found.session
        if found.used_at is not None:
            # A token is used twice: one of the two holders is not the user. End the session.
            logger.warning("refresh token reused; session revoked", extra={"session": session.id})
            session.revoked_at = session.revoked_at or now
            self._uow.commit()
            raise AuthenticationError("refresh_reused")
        if not session.is_active_at(now) or not session.user.is_active:
            raise AuthenticationError("session_ended")
        found.used_at = now
        pair = self._pair(session.user, session)
        self._uow.commit()
        return pair

    def sign_out(self, refresh_token: str) -> None:
        found = self._uow.refresh_tokens.by_hash(hash_token(refresh_token))
        if found is not None and found.session.revoked_at is None:
            found.session.revoked_at = self._clock.now()
            self._uow.commit()

    def _open_session(self, user: AdminUser, client: str) -> TokenPair:
        now = self._clock.now()
        user.last_login_at = now
        session = self._uow.auth_sessions.add(
            AuthSession(
                user_id=user.id,
                client=client if client in CLIENTS else "panel",
                expires_at=now + self._refresh_lifetime,
            )
        )
        pair = self._pair(user, session)
        self._uow.commit()
        return pair

    def _pair(self, user: AdminUser, session: AuthSession) -> TokenPair:
        refresh = secrets.token_urlsafe(32)
        self._uow.refresh_tokens.add(
            RefreshToken(session_id=session.id, token_hash=hash_token(refresh))
        )
        return TokenPair(
            access_token=self._tokens.issue(user, session),
            refresh_token=refresh,
            expires_in=int(self._tokens.lifetime.total_seconds()),
        )

    # --- start-up ------------------------------------------------------------------

    def bootstrap_superadmins(self, emails: list[str]) -> list[str]:
        """The first super admins, only while there is no user at all."""
        if not emails or self._uow.users.count_all() > 0:
            return []
        for email in emails:
            self._uow.users.add(AdminUser(email=email, role=ROLE_SUPERADMIN))
        self._uow.commit()
        return emails
