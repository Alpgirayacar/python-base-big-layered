"""Public website (FastAPI + Jinja2). Reads published content from the backend API over HTTP
only; it never touches the database nor imports the backend.

Run with:  uvicorn app:create_app --factory --proxy-headers
"""

import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api_client import ApiClient, ApiUnavailableError, NotFoundError
from app.clicks import ClickFilter
from app.config import Settings
from app.csrf import CsrfTokens
from app.insights import InsightsBuffer, InsightsFlusher
from app.paths import Paths
from app.routes import SitePages
from app.security_headers import SecurityHeaders, SecurityHeadersMiddleware
from app.views import STATIC_DIR, PageRenderer
from app.visitors import VisitorHasher

logger = logging.getLogger("site.errors")


class SiteApplication:
    """Wires the parts together and owns the error handling."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        salt = settings.view_salt.get_secret_value().encode()
        self.client = ApiClient(settings.api_base, settings.api_key.get_secret_value())
        self.renderer = PageRenderer(settings)
        self.insights = InsightsBuffer(settings.public_host)
        self.flusher = InsightsFlusher(self.insights, self.client)
        self.security = SecurityHeaders(
            settings.media_origin,
            turnstile=bool(settings.turnstile_site_key),
            web_analytics=settings.cloudflare_web_analytics_beacon,
        )
        self.clicks = ClickFilter()
        self.pages = SitePages(
            settings=settings,
            client=self.client,
            renderer=self.renderer,
            insights=self.insights,
            hasher=VisitorHasher(salt),
            csrf=CsrfTokens(salt),
            clicks=self.clicks,
        )

    def build(self) -> FastAPI:
        app = FastAPI(
            title="pybase-site",
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
            lifespan=self._lifespan,
        )
        app.state.site = self
        # Spec 0002 CB-1: the site no longer counts page views and visits itself; they come from
        # Cloudflare Web Analytics (the backend keeps its daily numbers, the panel shows them).
        # Server-side counting cannot tell a person from a bot that hides its name. The
        # middleware and its tests stay in app.insights; to count again, add it back here:
        #   app.add_middleware(PageViewMiddleware, buffer=self.insights)
        app.add_middleware(SecurityHeadersMiddleware, policy=self.security)
        app.add_exception_handler(StarletteHTTPException, self._http_error)
        app.add_exception_handler(RequestValidationError, self._validation_error)
        app.add_exception_handler(NotFoundError, self._not_found)
        app.add_exception_handler(ApiUnavailableError, self._api_unavailable)
        app.add_exception_handler(Exception, self._unhandled)
        app.include_router(self.pages.router())
        app.mount(Paths.STATIC, StaticFiles(directory=STATIC_DIR), name="static")
        return app

    @contextlib.asynccontextmanager
    async def _lifespan(self, _: FastAPI) -> AsyncIterator[None]:
        self.flusher.start()
        try:
            yield
        finally:
            await self.flusher.stop()
            self.client.close()

    # --- error pages ---------------------------------------------------------------------

    async def _http_error(self, request: Request, exc: Exception) -> Response:
        if not isinstance(exc, StarletteHTTPException):  # registered only for this type
            raise exc
        if exc.status_code == 404:
            return await self._not_found(request, exc)
        return self.renderer.error(request, exc.status_code, headers=exc.headers)

    async def _validation_error(self, request: Request, _: Exception) -> Response:
        return self.renderer.error(request, 400)

    async def _not_found(self, request: Request, _: Exception) -> Response:
        """An unknown address may be an old one: ask the backend for a stored redirect."""
        if request.method in {"GET", "HEAD"}:
            try:
                found = await run_in_threadpool(self.client.resolve_redirect, request.url.path)
            except ApiUnavailableError:
                found = None
            if found is not None and self._is_site_path(found.target_path):
                status = found.status_code if found.status_code in {301, 302} else 301
                return RedirectResponse(found.target_path, status_code=status)
        return self.renderer.error(request, 404)

    async def _api_unavailable(self, request: Request, _: Exception) -> Response:
        return self.renderer.error(request, 503, headers={"retry-after": "60"})

    async def _unhandled(self, request: Request, exc: Exception) -> Response:
        logger.error("unhandled error", exc_info=exc)  # the trace goes to the log, never the page
        response = self.renderer.error(request, 500)
        # Built outside every middleware (ServerErrorMiddleware is outermost): set headers here.
        self.security.apply(response.headers)
        return response

    @staticmethod
    def _is_site_path(target: str) -> bool:
        """A path on this site: one leading slash, never "//host" or a backslash trick."""
        return target.startswith("/") and not target.startswith("//") and "\\" not in target


def create_app(settings: Settings | None = None) -> FastAPI:
    return SiteApplication(settings or Settings()).build()
