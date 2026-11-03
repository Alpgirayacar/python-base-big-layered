"""FastAPI dependencies shared by every router.

`Services`: the request's ServiceRegistry (one unit of work per request, closed afterwards).
`CurrentCaller`: who is calling, already checked against the permission table by the guard.
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, Request

from app.api.permissions import RATE_LIMITED, minimum_kind, relative
from app.core.errors import AuthenticationError, PermissionDeniedError, TooManyRequestsError
from app.core.rate_limit import RateLimiter
from app.service.auth import ANONYMOUS, Caller
from app.service.registry import ServiceContainer, ServiceRegistry


def get_services(request: Request) -> Iterator[ServiceRegistry]:
    container: ServiceContainer = request.app.state.container
    with container.scope() as services:
        yield services


Services = Annotated[ServiceRegistry, Depends(get_services)]


def authorize(
    request: Request,
    services: Services,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
    x_api_key: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Caller:
    """The guard in front of every /api/v1 endpoint: identify the caller, check the table."""
    route = request.scope.get("route")
    path = str(getattr(route, "path", request.url.path))
    if relative(path) in RATE_LIMITED:
        limiter: RateLimiter = request.app.state.auth_rate_limiter
        if not limiter.hit(client_address(request)):
            raise TooManyRequestsError("too_many_requests")
    method = "GET" if request.method == "HEAD" else request.method
    needed = minimum_kind(method, path)
    try:
        caller = services.auth.identify(authorization, x_api_key)
    except AuthenticationError:
        # A public endpoint (sign-in, refresh) must work even when an expired token is still sent.
        if needed != ANONYMOUS:
            raise
        caller = Caller(ANONYMOUS)
    request.state.caller = caller
    if not caller.at_least(needed):
        if caller.kind == ANONYMOUS:
            raise AuthenticationError("auth_required")
        raise PermissionDeniedError("forbidden_role")
    return caller


CurrentCaller = Annotated[Caller, Depends(authorize)]


def client_address(request: Request) -> str:
    """The client's address as uvicorn saw it (behind the proxy: from X-Forwarded-For)."""
    return request.client.host if request.client else "unknown"
