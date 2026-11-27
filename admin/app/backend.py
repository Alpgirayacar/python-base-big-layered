"""The only way the panel reaches data: the backend's JSON API (/api/v1) over HTTP.

Every call carries `Authorization: Bearer <access token>` from the TokenStore. When the backend
answers 401 with code `token_expired`, the client refreshes once (POST /auth/refresh), stores the
NEW pair (refresh tokens are single use; reusing one revokes the whole session) and retries. If the
refresh fails the session is cleared and SessionExpiredError is raised (the app sends the browser to
the sign-in page). Every other failure is an ApiError carrying the backend's problem+json `code`.
"""

import logging
from dataclasses import dataclass
from typing import IO, Any

import httpx

from app.session_store import TokenPair, TokenStore

logger = logging.getLogger("app.backend")

Json = dict[str, Any]
# Used inside classes that define a `list` method (the name would be shadowed there).
JsonList = list[Json]
TIMEOUT = httpx.Timeout(30.0, connect=5.0)
# Uploads of large audio files may take a while.
UPLOAD_TIMEOUT = httpx.Timeout(600.0, connect=5.0)
CLIENT_NAME = "panel"


class ApiError(Exception):
    """The backend refused a call (or could not be reached). `code` is the machine code the
    templates turn into a Turkish message."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code

    @property
    def shows_on_form(self) -> bool:
        """A problem the user can fix on the form (not "signed out", "forbidden" or "missing")."""
        return self.status not in (401, 403, 404)


class SessionExpiredError(Exception):
    """The sign-in is over (refresh failed or no tokens): sign in again."""


@dataclass(frozen=True)
class Upload:
    """A file to pass on to the backend. The stream is rewound before every send (retry)."""

    filename: str
    stream: IO[bytes]
    content_type: str

    def as_httpx(self) -> tuple[str, IO[bytes], str]:
        self.stream.seek(0)
        return (self.filename, self.stream, self.content_type)


@dataclass(frozen=True)
class Me:
    id: int
    email: str
    role: str


@dataclass(frozen=True)
class Page:
    items: list[Json]
    total: int
    limit: int
    offset: int

    @property
    def has_previous(self) -> bool:
        return self.offset > 0

    @property
    def has_next(self) -> bool:
        return self.offset + self.limit < self.total

    @classmethod
    def from_json(cls, data: Json) -> Page:
        return cls(
            items=list(data.get("items", [])),
            total=int(data.get("total", 0)),
            limit=int(data.get("limit", 0)),
            offset=int(data.get("offset", 0)),
        )


def _problem_code(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return "http_error"
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) and code else "http_error"


def _pair(data: Json) -> TokenPair:
    try:
        return TokenPair(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            expires_in=int(data["expires_in"]),
        )
    except KeyError, TypeError, ValueError:
        raise ApiError(502, "bad_backend_answer") from None


class BackendClient:
    """HTTP transport plus one small API object per resource (`client.articles.list(...)`)."""

    def __init__(self, base_url: str, tokens: TokenStore, http: httpx.Client | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._tokens = tokens
        self._http = http or httpx.Client(timeout=TIMEOUT)
        self.auth = AuthApi(self)
        self.articles = ArticlesApi(self)
        self.categories = TaxonomyApi(self, "categories")
        self.tags = TaxonomyApi(self, "tags")
        self.authors = TaxonomyApi(self, "authors")
        self.files = FilesApi(self)
        self.messages = MessagesApi(self)
        self.site_settings = SiteSettingsApi(self)
        self.redirects = RedirectsApi(self)
        self.users = UsersApi(self)
        self.analytics = AnalyticsApi(self)

    # --- transport -----------------------------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        files: dict[str, Upload] | None = None,
        signed: bool = True,
    ) -> httpx.Response:
        """One call; with `signed` the caller's access token is sent and refreshed once."""
        response = self._send(method, path, json, params, data, files, signed)
        if signed and response.status_code == 401 and _problem_code(response) == "token_expired":
            self._refresh()
            response = self._send(method, path, json, params, data, files, signed)
        if signed and response.status_code == 401:
            self._tokens.clear()
            raise SessionExpiredError(_problem_code(response))
        if response.is_error:
            raise ApiError(response.status_code, _problem_code(response))
        return response

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.request(method, path, **kwargs)
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            raise ApiError(502, "bad_backend_answer") from None

    def _send(
        self,
        method: str,
        path: str,
        json: Any,
        params: dict[str, Any] | None,
        data: dict[str, str] | None,
        files: dict[str, Upload] | None,
        signed: bool,
    ) -> httpx.Response:
        headers = {"Accept": "application/json"}
        if signed:
            token = self._tokens.access_token
            if token is None:
                raise SessionExpiredError("no_token")
            headers["Authorization"] = f"Bearer {token}"
        clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        try:
            return self._http.request(
                method,
                self._base + path,
                json=json,
                params=clean or None,
                data=data,
                files={k: f.as_httpx() for k, f in files.items()} if files else None,
                headers=headers,
                timeout=UPLOAD_TIMEOUT if files else TIMEOUT,
            )
        except httpx.HTTPError:
            logger.warning("backend unreachable: %s %s", method, path)
            raise ApiError(503, "backend_unreachable") from None

    def _refresh(self) -> None:
        refresh = self._tokens.refresh_token
        if refresh is None:
            self._tokens.clear()
            raise SessionExpiredError("no_refresh_token")
        try:
            data = self.json("POST", "/auth/refresh", json={"refresh_token": refresh}, signed=False)
        except ApiError as exc:
            self._tokens.clear()
            raise SessionExpiredError(exc.code) from None
        self._tokens.save(_pair(data))


class ResourceApi:
    def __init__(self, client: BackendClient) -> None:
        self._client = client


class AuthApi(ResourceApi):
    def google(self, id_token: str) -> TokenPair:
        data = self._client.json(
            "POST", "/auth/google", json={"id_token": id_token, "client": CLIENT_NAME}, signed=False
        )
        return _pair(data)

    def dev_login(self) -> TokenPair:
        data = self._client.json(
            "POST", "/auth/dev-login", json={"client": CLIENT_NAME}, signed=False
        )
        return _pair(data)

    def logout(self, refresh_token: str) -> None:
        self._client.json(
            "POST", "/auth/logout", json={"refresh_token": refresh_token}, signed=False
        )

    def me(self) -> Me:
        data = self._client.json("GET", "/auth/me")
        return Me(id=int(data["id"]), email=str(data["email"]), role=str(data["role"]))


class ArticlesApi(ResourceApi):
    def list(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        sort: str = "created",
        limit: int = 20,
        offset: int = 0,
    ) -> Page:
        params = {
            "search": search,
            "status": status,
            "sort": sort,
            "limit": limit,
            "offset": offset,
        }
        return Page.from_json(self._client.json("GET", "/articles", params=params))

    def get(self, slug: str) -> Json:
        result: Json = self._client.json("GET", f"/articles/{slug}")
        return result

    def create(self, body: Json) -> Json:
        result: Json = self._client.json("POST", "/articles", json=body)
        return result

    def update(self, slug: str, changes: Json) -> Json:
        result: Json = self._client.json("PATCH", f"/articles/{slug}", json=changes)
        return result

    def delete(self, slug: str) -> None:
        self._client.json("DELETE", f"/articles/{slug}")

    def import_document(self, upload: Upload) -> Json:
        result: Json = self._client.json(
            "POST", "/articles/import-document", files={"file": upload}
        )
        return result


class TaxonomyApi(ResourceApi):
    """Categories, tags and authors share one shape: list, get, create, update, delete by slug."""

    def __init__(self, client: BackendClient, collection: str) -> None:
        super().__init__(client)
        self._path = "/" + collection

    def list(self) -> JsonList:
        return list(self._client.json("GET", self._path))

    def get(self, slug: str) -> Json:
        result: Json = self._client.json("GET", f"{self._path}/{slug}")
        return result

    def create(self, body: Json) -> Json:
        result: Json = self._client.json("POST", self._path, json=body)
        return result

    def update(self, slug: str, changes: Json) -> Json:
        result: Json = self._client.json("PATCH", f"{self._path}/{slug}", json=changes)
        return result

    def delete(self, slug: str) -> None:
        self._client.json("DELETE", f"{self._path}/{slug}")


class FilesApi(ResourceApi):
    KINDS = frozenset({"image", "audio", "document"})

    def upload(self, kind: str, upload: Upload) -> Json:
        if kind not in self.KINDS:
            raise ValueError(kind)
        result: Json = self._client.json(
            "POST", "/files", data={"kind": kind}, files={"file": upload}
        )
        return result


class MessagesApi(ResourceApi):
    def list(self, *, status: str | None = None, limit: int = 20, offset: int = 0) -> Page:
        params = {"status": status, "limit": limit, "offset": offset}
        return Page.from_json(self._client.json("GET", "/contact-messages", params=params))

    def get(self, message_id: int) -> Json:
        result: Json = self._client.json("GET", f"/contact-messages/{message_id}")
        return result

    def set_status(self, message_id: int, status: str) -> Json:
        result: Json = self._client.json(
            "PATCH", f"/contact-messages/{message_id}", json={"status": status}
        )
        return result

    def delete(self, message_id: int) -> None:
        self._client.json("DELETE", f"/contact-messages/{message_id}")


class SiteSettingsApi(ResourceApi):
    def all(self) -> Json:
        result: Json = self._client.json("GET", "/site-settings")
        return result

    def put(self, key: str, value: Any) -> Json:
        result: Json = self._client.json("PUT", f"/site-settings/{key}", json={"value": value})
        return result

    def delete(self, key: str) -> None:
        self._client.json("DELETE", f"/site-settings/{key}")


class RedirectsApi(ResourceApi):
    def list(self, *, limit: int = 50, offset: int = 0) -> Page:
        params = {"limit": limit, "offset": offset}
        return Page.from_json(self._client.json("GET", "/redirects", params=params))

    def create(self, source_path: str, target_path: str, status_code: int) -> Json:
        body = {"source_path": source_path, "target_path": target_path, "status_code": status_code}
        result: Json = self._client.json("POST", "/redirects", json=body)
        return result

    def delete(self, redirect_id: int) -> None:
        self._client.json("DELETE", f"/redirects/{redirect_id}")


class UsersApi(ResourceApi):
    def list(self) -> JsonList:
        return list(self._client.json("GET", "/users"))

    def create(self, email: str, name: str, role: str) -> Json:
        body = {"email": email, "name": name, "role": role}
        result: Json = self._client.json("POST", "/users", json=body)
        return result

    def update(self, user_id: int, changes: Json) -> Json:
        result: Json = self._client.json("PATCH", f"/users/{user_id}", json=changes)
        return result

    def delete(self, user_id: int) -> None:
        self._client.json("DELETE", f"/users/{user_id}")

    def audit_log(self) -> JsonList:
        return list(self._client.json("GET", "/audit-log"))


class AnalyticsApi(ResourceApi):
    def summary(self, days: int = 30) -> Json:
        """The site's own counts (clicks; page views are no longer reported, spec 0002)."""
        result: Json = self._client.json("GET", "/analytics/summary", params={"days": days})
        return result

    def cloudflare(self, days: int = 30) -> Json:
        """Visits, page views and lists from Cloudflare Web Analytics (state off/ok/failed)."""
        result: Json = self._client.json("GET", "/analytics/cloudflare", params={"days": days})
        return result

    def cloudflare_history(self, first: str = "", last: str = "") -> Json:
        """Cloudflare's kept daily numbers of a date range (the backend checks the range)."""
        params = {"first": first, "last": last}
        result: Json = self._client.json("GET", "/analytics/cloudflare/history", params=params)
        return result
