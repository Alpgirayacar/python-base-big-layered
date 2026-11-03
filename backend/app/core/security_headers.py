"""Baseline security headers on every API response (docs/security.md, Input & output).

The API answers JSON only, so its CSP forbids everything. HSTS is set by the TLS-terminating
reverse proxy, not here: this app also serves plain HTTP locally. Responses are never cached:
they may carry drafts or personal data, and tokens.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"

BASE_HEADERS: tuple[tuple[str, str], ...] = (
    ("x-content-type-options", "nosniff"),
    ("referrer-policy", "no-referrer"),
    ("x-frame-options", "DENY"),
    ("cache-control", "no-store"),
    ("cross-origin-resource-policy", "same-origin"),
    ("permissions-policy", "camera=(), microphone=(), geolocation=()"),
)


def headers_for(path: str, csp_exempt_paths: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    """The security headers a response for `path` must carry."""
    headers = list(BASE_HEADERS)
    if path not in csp_exempt_paths:
        headers.append(("content-security-policy", CONTENT_SECURITY_POLICY))
    return headers


class SecurityHeadersMiddleware:
    """Adds the headers unless the response already set them.

    Exactly the paths in `csp_exempt_paths` (the Swagger UI, which loads its assets from a CDN)
    get every header except the CSP. Responses built outside this middleware (unhandled errors)
    use `headers_for` directly.
    """

    def __init__(self, app: ASGIApp, csp_exempt_paths: frozenset[str] = frozenset()) -> None:
        self.app = app
        self.csp_exempt_paths = csp_exempt_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        wanted = headers_for(scope["path"], self.csp_exempt_paths)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                for name, value in wanted:
                    if name.encode() not in present:
                        headers.append((name.encode(), value.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
