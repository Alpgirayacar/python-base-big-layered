"""The public pages. Every path comes from app.paths; every visible text from the templates."""

import json
import logging
from dataclasses import dataclass
from typing import Annotated, Any, ClassVar

from fastapi import APIRouter, BackgroundTasks, Form, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app.api_client import (
    SEARCH_MAX_LENGTH,
    ApiClient,
    ApiUnavailableError,
    ContactRejectedError,
    NotFoundError,
)
from app.clicks import ClickFilter
from app.config import Settings
from app.csrf import CsrfTokens
from app.insights import InsightsBuffer
from app.models import ArticlePage
from app.paths import Paths
from app.seo import RobotsTxt, SitemapBuilder
from app.views import PageRenderer
from app.visitors import VisitorHasher

logger = logging.getLogger("site.pages")

PageNumber = Annotated[int, Query(ge=1, le=10_000)]
FormText = Annotated[str, Form(max_length=10_000)]


@dataclass(frozen=True, slots=True)
class Pager:
    page: int
    pages: int
    total: int

    @classmethod
    def of(cls, result: ArticlePage, page: int, size: int) -> Pager:
        pages = max(1, -(-result.total // size))
        return cls(page=page, pages=pages, total=result.total)

    @property
    def previous(self) -> int | None:
        return self.page - 1 if self.page > 1 else None

    @property
    def next(self) -> int | None:
        return self.page + 1 if self.page < self.pages else None


class ContactForm:
    """The contact form's fields, checked lightly here; the backend checks them fully."""

    LIMITS: ClassVar[dict[str, int]] = {"name": 200, "email": 254, "subject": 200, "body": 5000}

    def __init__(self, name: str, email: str, subject: str, body: str) -> None:
        self.name = name.strip()
        self.email = email.strip()
        self.subject = subject.strip()
        self.body = body.strip()

    def values(self) -> dict[str, str]:
        return {"name": self.name, "email": self.email, "subject": self.subject, "body": self.body}

    def is_valid(self) -> bool:
        values = self.values()
        if not (self.name and self.email and self.body) or "@" not in self.email:
            return False
        return all(len(values[field]) <= limit for field, limit in self.LIMITS.items())


class SitePages:
    HOME_SIZE = 10
    LIST_SIZE = 20
    BEACON_MAX_BYTES = 2048

    def __init__(
        self,
        *,
        settings: Settings,
        client: ApiClient,
        renderer: PageRenderer,
        insights: InsightsBuffer,
        hasher: VisitorHasher,
        csrf: CsrfTokens,
        clicks: ClickFilter | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._renderer = renderer
        self._insights = insights
        self._hasher = hasher
        self._csrf = csrf
        self._clicks = clicks or ClickFilter()
        self._robots = RobotsTxt(settings.public_base)
        self._sitemap = SitemapBuilder(client, settings.public_base)

    def router(self) -> APIRouter:
        router = APIRouter()
        router.add_api_route(Paths.HOME, self.home, methods=["GET"], response_class=HTMLResponse)
        router.add_api_route(
            Paths.ARTICLES, self.articles, methods=["GET"], response_class=HTMLResponse
        )
        router.add_api_route(
            Paths.ARTICLE, self.article, methods=["GET"], response_class=HTMLResponse
        )
        router.add_api_route(
            Paths.CATEGORY, self.category, methods=["GET"], response_class=HTMLResponse
        )
        router.add_api_route(Paths.TAG, self.tag, methods=["GET"], response_class=HTMLResponse)
        router.add_api_route(
            Paths.SEARCH, self.search, methods=["GET"], response_class=HTMLResponse
        )
        router.add_api_route(
            Paths.CONTACT, self.contact_form, methods=["GET"], response_class=HTMLResponse
        )
        router.add_api_route(
            Paths.CONTACT, self.contact_submit, methods=["POST"], response_class=HTMLResponse
        )
        router.add_api_route(Paths.BEACON, self.beacon, methods=["POST"])
        router.add_api_route(Paths.HEALTH, self.health, methods=["GET"])
        router.add_api_route(Paths.ROBOTS, self.robots, methods=["GET"])
        router.add_api_route(Paths.SITEMAP, self.sitemap, methods=["GET"])
        return router

    # --- content pages -------------------------------------------------------------------

    def home(self, request: Request) -> HTMLResponse:
        latest = self._client.articles(limit=self.HOME_SIZE)
        return self._renderer.page(request, "home.html", {"articles": latest.items})

    def articles(self, request: Request, page: PageNumber = 1) -> HTMLResponse:
        result = self._page_of(page)
        context = {"articles": result.items, "pager": Pager.of(result, page, self.LIST_SIZE)}
        return self._renderer.page(request, "articles.html", context)

    def article(self, request: Request, slug: str, background: BackgroundTasks) -> HTMLResponse:
        article = self._client.article(slug)  # an invalid slug raises NotFoundError, no call
        visitor = self._hasher.hash(self._ip(request), request.headers.get("user-agent", ""))
        background.add_task(self._count_view, article.slug, visitor)
        return self._renderer.page(request, "article.html", {"article": article})

    def category(self, request: Request, slug: str, page: PageNumber = 1) -> HTMLResponse:
        category = self._client.category(slug)
        result = self._page_of(page, category=category.slug)
        context = {
            "kind": "category",
            "term": category,
            "articles": result.items,
            "pager": Pager.of(result, page, self.LIST_SIZE),
        }
        return self._renderer.page(request, "taxonomy.html", context)

    def tag(self, request: Request, slug: str, page: PageNumber = 1) -> HTMLResponse:
        tag = self._client.tag(slug)
        result = self._page_of(page, tag=tag.slug)
        context = {
            "kind": "tag",
            "term": tag,
            "articles": result.items,
            "pager": Pager.of(result, page, self.LIST_SIZE),
        }
        return self._renderer.page(request, "taxonomy.html", context)

    def search(self, request: Request, q: Annotated[str, Query(max_length=1000)] = "") -> Response:
        query = " ".join(q.split())[:SEARCH_MAX_LENGTH]
        articles = self._client.articles(limit=self.LIST_SIZE, search=query).items if query else []
        context = {"query": query, "articles": articles}
        return self._renderer.page(request, "search.html", context)

    # --- contact -------------------------------------------------------------------------

    def contact_form(self, request: Request) -> HTMLResponse:
        return self._contact_page(request, state="form")

    def contact_submit(
        self,
        request: Request,
        name: FormText = "",
        email: FormText = "",
        subject: FormText = "",
        body: FormText = "",
        website: FormText = "",  # honeypot: hidden from people, filled in by bots
        csrf_token: FormText = "",
        captcha: Annotated[str, Form(alias="cf-turnstile-response", max_length=4096)] = "",
    ) -> HTMLResponse:
        if not self._csrf.verify(request.cookies.get(CsrfTokens.COOKIE_NAME), csrf_token):
            return self._renderer.error(request, 403)
        form = ContactForm(name, email, subject, body)
        if website.strip():
            logger.info("contact honeypot filled; message dropped")
            return self._contact_page(request, state="sent")
        if not form.is_valid():
            return self._contact_page(request, state="invalid", form=form, status=400)
        try:
            self._client.send_contact(
                **form.values(), captcha_token=captcha, remote_ip=self._ip(request) or None
            )
        except ContactRejectedError as exc:
            state = {"captcha_failed": "captcha"}.get(exc.code, "invalid")
            if exc.status == 429:
                state = "too_many"
            return self._contact_page(request, state=state, form=form, status=exc.status)
        except ApiUnavailableError:
            return self._contact_page(request, state="unavailable", form=form, status=503)
        self._record_click(request, "contact_sent")
        return self._contact_page(request, state="sent")

    def _contact_page(
        self,
        request: Request,
        *,
        state: str,
        form: ContactForm | None = None,
        status: int = 200,
    ) -> HTMLResponse:
        token = request.cookies.get(CsrfTokens.COOKIE_NAME)
        if not self._csrf.is_valid(token):
            token = self._csrf.issue()
        context = {
            "state": state,
            "form": form.values() if form else {},
            "csrf_field": CsrfTokens.FIELD_NAME,
            "csrf_token": token,
        }
        response = self._renderer.page(request, "contact.html", context, status=status)
        response.set_cookie(
            CsrfTokens.COOKIE_NAME,
            token or "",
            max_age=CsrfTokens.MAX_AGE_SECONDS,
            path=Paths.CONTACT,
            secure=self._settings.secure_cookies,
            httponly=True,
            samesite="strict",
        )
        response.headers["cache-control"] = "no-store"
        return response

    # --- beacon, health, SEO -------------------------------------------------------------

    async def beacon(self, request: Request) -> Response:
        """Clicks from site.js (navigator.sendBeacon), counted only when they pass the click
        filter (spec 0002 CB-6). Always 204: nothing to tell the sender."""
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > self.BEACON_MAX_BYTES:
                return Response(status_code=204)
        name = self._click_name(bytes(raw))
        if name:
            self._record_click(request, name)
        return Response(status_code=204)

    def health(self) -> PlainTextResponse:
        return PlainTextResponse("ok")

    def robots(self) -> PlainTextResponse:
        return PlainTextResponse(self._robots.render())

    def sitemap(self) -> Response:
        return Response(self._sitemap.render(), media_type="application/xml")

    # --- helpers -------------------------------------------------------------------------

    def _page_of(
        self, page: int, *, category: str | None = None, tag: str | None = None
    ) -> ArticlePage:
        offset = (page - 1) * self.LIST_SIZE
        result = self._client.articles(
            limit=self.LIST_SIZE, offset=offset, category=category, tag=tag
        )
        if page > 1 and not result.items:
            raise NotFoundError("page out of range")
        return result

    def _record_click(self, request: Request, name: str) -> None:
        """Only a click that passes every filter (app.clicks) reaches the counts."""
        if self._clicks.counts(request, name):
            self._insights.record_click(
                name, request.headers.get("user-agent", ""), self._ip(request)
            )

    def _count_view(self, slug: str, visitor_hash: str) -> None:
        try:
            self._client.count_view(slug, visitor_hash)
        except (ApiUnavailableError, NotFoundError) as exc:
            logger.warning("view not counted: %s", type(exc).__name__)

    @staticmethod
    def _click_name(raw: bytes) -> str | None:
        try:
            data: Any = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(data, dict) or data.get("kind") != "click":
            return None
        name = data.get("name")
        return name if isinstance(name, str) else None

    @staticmethod
    def _ip(request: Request) -> str:
        return request.client.host if request.client else ""
