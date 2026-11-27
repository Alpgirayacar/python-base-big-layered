"""Application factory.

Run with:  uvicorn app.main:create_app --factory
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.router import API_PREFIX
from app.api.router import router as api_router
from app.container import build_container
from app.core.config import Settings, load_settings
from app.core.errors import AppError, code_for_status, problem_response
from app.core.logging import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
    configure_logging,
    current_request_id,
)
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security_headers import SecurityHeadersMiddleware, headers_for
from app.integrations.storage import FileStorage
from app.service.registry import ServiceContainer

logger = logging.getLogger("app.errors")

DOCS_URL = f"{API_PREFIX}/docs"
OPENAPI_URL = f"{API_PREFIX}/openapi.json"
# The Swagger UI loads its assets from a CDN and so cannot run under the API's CSP.
CSP_EXEMPT_PATHS = frozenset({DOCS_URL, f"{DOCS_URL}/oauth2-redirect", OPENAPI_URL})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def _app_error_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, AppError):  # registered only for this type
        raise exc
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
    return problem_response(exc.status, exc.code, detail=exc.detail, headers=headers)


async def _http_exception_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    return problem_response(exc.status_code, code_for_status(exc.status_code), headers=exc.headers)


async def _validation_exception_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, RequestValidationError):
        raise exc
    # Only the location and type of each error: never echo the submitted values back.
    errors = [{"loc": list(error["loc"]), "type": error["type"]} for error in exc.errors()]
    return problem_response(422, "validation_error", extra={"errors": errors})


async def _unhandled_exception_handler(request: Request, exc: Exception) -> Response:
    request_id = current_request_id()
    logger.error("unhandled error", exc_info=exc, extra={"request_id": request_id})
    response: Response = problem_response(500, "internal_error", extra={"request_id": request_id})
    # Built outside every middleware (ServerErrorMiddleware is outermost): set the headers here.
    if request_id:
        response.headers[REQUEST_ID_HEADER] = request_id
    for name, value in headers_for(request.url.path, CSP_EXEMPT_PATHS):
        response.headers.setdefault(name, value)
    return response


class AuditMiddleware:
    """Every change a panel user makes is recorded with its outcome. Pure ASGI and innermost, so
    errors still reach the outer handlers with their request id."""

    def __init__(self, app: ASGIApp, container: ServiceContainer) -> None:
        self.app = app
        self.container = container

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        status: list[int] = []

        async def remember_status(message: Message) -> None:
            if message["type"] == "http.response.start":
                status.append(int(message["status"]))
            await send(message)

        try:
            await self.app(scope, receive, remember_status)
        finally:
            caller = scope.get("state", {}).get("caller")
            if caller is not None and caller.is_person:
                await run_in_threadpool(
                    self._record,
                    caller.email or "",
                    caller.kind,
                    str(scope["method"]),
                    str(scope["path"]),
                    status[0] if status else 500,
                )

    def _record(self, email: str, role: str, method: str, path: str, code: int) -> None:
        try:
            with self.container.scope() as services:
                services.audit.record(email, role, method, path, code)
        except SQLAlchemyError:
            logger.exception("audit log entry could not be written")


class CloudflareHistoryTask:
    """Cloudflare's daily numbers into the database (spec 0002 CB-3): FIRST_DELAY_SECONDS after
    start, then every EVERY_SECONDS. The first run fills the ~6 months Cloudflare still has.

    `stopping` is set at shutdown: a run waiting between two days ends at once. One failed run
    never stops the next ones, and the task never takes the API down. Every worker starts the
    task; a database lock lets only one of them run at a time."""

    FIRST_DELAY_SECONDS = 120
    EVERY_SECONDS = 6 * 60 * 60
    LOCK_NAME = "cloudflare-history"

    def __init__(self, container: ServiceContainer) -> None:
        self._container = container
        self.stopping = threading.Event()
        self._task: asyncio.Task[None] | None = None

    @staticmethod
    def wanted(container: ServiceContainer) -> bool:
        """Only with the three Cloudflare settings, and never in the test environment."""
        return container.deps.cloudflare is not None and container.settings.environment != "test"

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self.stopping.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def run_once(self) -> None:
        # Production runs several workers, each with this task: one run at a time does the work.
        with self._container.deps.database.exclusive(self.LOCK_NAME) as mine:
            if not mine:
                return
            with self._container.scope() as services:
                run = services.cloudflare_history.run_once(self.stopping.wait)
        if run.skipped:
            return
        logger.info(
            "cloudflare history: %d planned, %d saved, %d failed%s",
            run.planned,
            run.saved,
            run.failed,
            f", stopped: {run.stopped}" if run.stopped else "",
        )

    async def _loop(self) -> None:
        await asyncio.sleep(self.FIRST_DELAY_SECONDS)
        while not self.stopping.is_set():
            try:
                await run_in_threadpool(self.run_once)
            except Exception:  # one bad run must not stop the next ones
                logger.exception("cloudflare history run failed")
            await asyncio.sleep(self.EVERY_SECONDS)


def _lifespan(container: ServiceContainer):  # type: ignore[no-untyped-def]
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        emails = container.settings.initial_superadmin_list
        if emails:
            try:
                with container.scope() as services:
                    added = await run_in_threadpool(services.auth.bootstrap_superadmins, emails)
                if added:
                    logger.info("initial super admins added", extra={"count": len(added)})
            except SQLAlchemyError:
                logger.exception("could not add the initial super admins")
        history = CloudflareHistoryTask(container)
        if CloudflareHistoryTask.wanted(container):
            history.start()
        app.state.cloudflare_history = history
        try:
            yield
        finally:
            await history.stop()
            container.close()

    return lifespan


def create_app(settings: Settings | None = None, *, storage: FileStorage | None = None) -> FastAPI:
    settings = settings or load_settings()
    configure_logging(settings.log_level)
    container = build_container(settings, storage=storage)

    app = FastAPI(
        title=f"{settings.app_name} API",
        docs_url=DOCS_URL if settings.api_docs_enabled else None,
        openapi_url=OPENAPI_URL if settings.api_docs_enabled else None,
        redoc_url=None,
        lifespan=_lifespan(container),
    )
    app.state.container = container
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(settings.auth_rate_limit_per_minute)

    app.add_middleware(AuditMiddleware, container=container)  # innermost
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, csp_exempt_paths=CSP_EXEMPT_PATHS)
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
    if settings.auth_dev_login:
        logger.warning("AUTH_DEV_LOGIN is on: anyone reaching the API can sign in (local only)")

    app.include_router(api_router)
    return app
