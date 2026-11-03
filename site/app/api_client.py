"""The site's only way to reach data: HTTP calls to the backend API (/api/v1) with X-Api-Key.

The backend returns published content only to the site's key. This client additionally refuses
to build any URL from a slug that is not in the backend's slug format, so a crafted address such
as "/articles/.." can never be turned into a request for another API path.
"""

import logging
import re
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.models import AnalyticsEvent, ArticleDetail, ArticlePage, Category, Redirect, Tag

logger = logging.getLogger("site.api")

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SLUG_MAX_LENGTH = 200
SEARCH_MAX_LENGTH = 100
REDIRECT_PATH_MAX_LENGTH = 500


class ApiUnavailableError(Exception):
    """The API could not be reached or answered something the site cannot use."""


class NotFoundError(Exception):
    """No published item with that key (unknown, not published, or an invalid slug)."""


class ContactRejectedError(Exception):
    """The API refused the contact message; `code` says why (captcha_failed, ...)."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


class ApiClient:
    """Typed access to the backend. One instance per application; safe to share across threads."""

    V1 = "/api/v1"
    ARTICLES = f"{V1}/articles"
    CATEGORIES = f"{V1}/categories"
    TAGS = f"{V1}/tags"
    REDIRECT_RESOLVE = f"{V1}/redirects/resolve"
    CONTACT_MESSAGES = f"{V1}/contact-messages"
    ANALYTICS_EVENTS = f"{V1}/analytics/events"
    MAX_LIMIT = 100

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"X-Api-Key": api_key, "Accept": "application/json"},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._http.close()

    # --- reads ---------------------------------------------------------------------------

    def articles(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        category: str | None = None,
        tag: str | None = None,
        search: str | None = None,
    ) -> ArticlePage:
        params: dict[str, str | int] = {
            "limit": max(1, min(limit, self.MAX_LIMIT)),
            "offset": max(0, offset),
            "sort": "published",
        }
        if category is not None:
            params["category"] = self.checked_slug(category)
        if tag is not None:
            params["tag"] = self.checked_slug(tag)
        if search:
            params["search"] = search[:SEARCH_MAX_LENGTH]
        return self._parse(ArticlePage, self._get(self.ARTICLES, params))

    def article(self, slug: str) -> ArticleDetail:
        return self._parse(ArticleDetail, self._get(f"{self.ARTICLES}/{self.checked_slug(slug)}"))

    def category(self, slug: str) -> Category:
        return self._parse(Category, self._get(f"{self.CATEGORIES}/{self.checked_slug(slug)}"))

    def tag(self, slug: str) -> Tag:
        return self._parse(Tag, self._get(f"{self.TAGS}/{self.checked_slug(slug)}"))

    def resolve_redirect(self, path: str) -> Redirect | None:
        """The redirect stored for an old site path, or None."""
        if not path.startswith("/") or len(path) > REDIRECT_PATH_MAX_LENGTH:
            return None
        try:
            return self._parse(Redirect, self._get(self.REDIRECT_RESOLVE, {"path": path}))
        except NotFoundError:
            return None

    # --- writes --------------------------------------------------------------------------

    def count_view(self, slug: str, visitor_hash: str) -> None:
        path = f"{self.ARTICLES}/{self.checked_slug(slug)}/views"
        self._post(path, {"visitor_hash": visitor_hash})

    def send_contact(
        self,
        *,
        name: str,
        email: str,
        subject: str,
        body: str,
        captcha_token: str,
        remote_ip: str | None,
    ) -> None:
        payload = {
            "name": name,
            "email": email,
            "subject": subject,
            "body": body,
            "captcha_token": captcha_token,
            "remote_ip": remote_ip,
        }
        response = self._send("POST", self.CONTACT_MESSAGES, json=payload)
        if 400 <= response.status_code < 500:
            raise ContactRejectedError(response.status_code, self._code(response))
        self._check(response)

    def send_events(self, events: list[AnalyticsEvent]) -> None:
        self._post(self.ANALYTICS_EVENTS, {"events": [e.model_dump(mode="json") for e in events]})

    # --- plumbing ------------------------------------------------------------------------

    @staticmethod
    def is_slug(value: str) -> bool:
        return len(value) <= SLUG_MAX_LENGTH and SLUG_PATTERN.fullmatch(value) is not None

    @classmethod
    def checked_slug(cls, value: str) -> str:
        if not cls.is_slug(value):
            raise NotFoundError("invalid slug")
        return value

    def _get(self, path: str, params: dict[str, str | int] | None = None) -> Any:
        response = self._send("GET", path, params=params)
        self._check(response)
        return self._json(response)

    def _post(self, path: str, payload: dict[str, Any]) -> None:
        self._check(self._send("POST", path, json=payload))

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            logger.warning("API %s %s failed: %s", method, path, type(exc).__name__)
            raise ApiUnavailableError(type(exc).__name__) from exc

    @staticmethod
    def _check(response: httpx.Response) -> None:
        if response.status_code == 404:
            raise NotFoundError(response.request.url.path)
        if not response.is_success:
            logger.warning(
                "API %s %s answered %s",
                response.request.method,
                response.request.url.path,
                response.status_code,
            )
            raise ApiUnavailableError(f"status {response.status_code}")

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise ApiUnavailableError("invalid JSON") from exc

    @staticmethod
    def _code(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return "rejected"
        code = body.get("code") if isinstance(body, dict) else None
        return code if isinstance(code, str) else "rejected"

    @staticmethod
    def _parse[M: BaseModel](model: type[M], data: Any) -> M:
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            raise ApiUnavailableError(f"unexpected {model.__name__}") from exc
