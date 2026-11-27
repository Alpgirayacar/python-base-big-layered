"""Baseline security headers on every response, including error pages.

HSTS is set by the TLS-terminating reverse proxy, not here: the site also serves plain HTTP
locally. No inline script, style or event attribute is allowed by the CSP, so templates must not
use any.

Cloudflare Web Analytics' beacon (its script origin in script-src, its report origin in
connect-src) is let through only when SITE_CLOUDFLARE_WEB_ANALYTICS_BEACON is on (spec 0002).
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"
# Cloudflare Web Analytics' beacon script, and where it reports page loads.
BEACON_SCRIPT_ORIGIN = "https://static.cloudflareinsights.com"
BEACON_REPORT_ORIGIN = "https://cloudflareinsights.com"


class SecurityHeaders:
    """Builds the header list once from the settings."""

    PERMISSIONS_POLICY = (
        "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), "
        "microphone=(), payment=(), usb=(), interest-cohort=()"
    )

    def __init__(
        self, media_origin: str = "", turnstile: bool = False, web_analytics: bool = False
    ) -> None:
        self.media_origin = media_origin
        self.turnstile = turnstile
        self.web_analytics = web_analytics
        self.headers: tuple[tuple[str, str], ...] = (
            ("content-security-policy", self.content_security_policy()),
            ("x-content-type-options", "nosniff"),
            ("x-frame-options", "DENY"),
            ("referrer-policy", "strict-origin-when-cross-origin"),
            ("permissions-policy", self.PERMISSIONS_POLICY),
        )

    def content_security_policy(self) -> str:
        media = f" {self.media_origin}" if self.media_origin else ""
        extra = f" {TURNSTILE_ORIGIN}" if self.turnstile else ""
        if self.web_analytics:
            extra += f" {BEACON_SCRIPT_ORIGIN}"
        directives = [
            "default-src 'self'",
            f"img-src 'self'{media} data:",
            f"media-src 'self'{media}",
            f"script-src 'self'{extra}",
            "style-src 'self'",
            f"frame-src {TURNSTILE_ORIGIN}" if self.turnstile else "frame-src 'none'",
            "object-src 'none'",
            "frame-ancestors 'none'",
            "base-uri 'self'",
            "form-action 'self'",
        ]
        if self.web_analytics:
            directives.append(f"connect-src 'self' {BEACON_REPORT_ORIGIN}")
        return "; ".join(directives)

    def apply(self, headers: MutableHeaders) -> None:
        for name, value in self.headers:
            headers.setdefault(name, value)


class SecurityHeadersMiddleware:
    """Adds the headers unless the response already set them (pure ASGI)."""

    def __init__(self, app: ASGIApp, policy: SecurityHeaders) -> None:
        self.app = app
        self.policy = policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                self.policy.apply(MutableHeaders(scope=message))
            await send(message)

        await self.app(scope, receive, wrapped)
