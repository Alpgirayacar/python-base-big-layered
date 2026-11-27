"""Who may call which endpoint. One table, checked on every request (docs/security.md).

Each endpoint names the LOWEST caller kind allowed; every higher kind is allowed too:
  anonymous < site < editor < admin < superadmin
An endpoint missing from the table is SUPERADMIN only (closed by default), and a test fails until
it is added here.
"""

from app.service.auth import ADMIN, ANONYMOUS, EDITOR, SITE, SUPERADMIN

PUBLIC = ANONYMOUS
V1 = "/api/v1"

RULES: dict[tuple[str, str], str] = {
    ("GET", "/health"): PUBLIC,
    # Signing in: anyone may try (rate limited); the credential decides.
    ("POST", "/auth/google"): PUBLIC,
    ("POST", "/auth/dev-login"): PUBLIC,
    ("POST", "/auth/refresh"): PUBLIC,
    ("POST", "/auth/logout"): PUBLIC,
    ("GET", "/auth/me"): EDITOR,
    # What the public site reads (published content only, enforced by the service) and writes.
    ("GET", "/articles"): SITE,
    ("GET", "/articles/{slug}"): SITE,
    ("POST", "/articles/{slug}/views"): SITE,
    ("GET", "/categories"): SITE,
    ("GET", "/categories/{slug}"): SITE,
    ("GET", "/tags"): SITE,
    ("GET", "/tags/{slug}"): SITE,
    ("GET", "/authors"): SITE,
    ("GET", "/authors/{slug}"): SITE,
    ("GET", "/site-settings"): SITE,
    ("GET", "/redirects/resolve"): SITE,
    ("POST", "/contact-messages"): SITE,
    ("POST", "/analytics/events"): SITE,
    # Content (editors and up).
    ("POST", "/articles"): EDITOR,
    ("PATCH", "/articles/{slug}"): EDITOR,
    ("DELETE", "/articles/{slug}"): EDITOR,
    ("POST", "/articles/import-document"): EDITOR,
    ("POST", "/categories"): EDITOR,
    ("PATCH", "/categories/{slug}"): EDITOR,
    ("DELETE", "/categories/{slug}"): EDITOR,
    ("POST", "/tags"): EDITOR,
    ("PATCH", "/tags/{slug}"): EDITOR,
    ("DELETE", "/tags/{slug}"): EDITOR,
    ("POST", "/authors"): EDITOR,
    ("PATCH", "/authors/{slug}"): EDITOR,
    ("DELETE", "/authors/{slug}"): EDITOR,
    ("POST", "/files"): EDITOR,
    ("GET", "/files/{file_id}"): EDITOR,
    ("DELETE", "/files/{file_id}"): EDITOR,
    ("GET", "/analytics/summary"): EDITOR,
    # Visitor numbers from Cloudflare Web Analytics, read only (spec 0002).
    ("GET", "/analytics/cloudflare"): EDITOR,
    ("GET", "/analytics/cloudflare/history"): EDITOR,
    # Messages, settings, redirects (admins and up).
    ("GET", "/contact-messages"): ADMIN,
    ("GET", "/contact-messages/{message_id}"): ADMIN,
    ("PATCH", "/contact-messages/{message_id}"): ADMIN,
    ("DELETE", "/contact-messages/{message_id}"): ADMIN,
    ("PUT", "/site-settings/{key}"): ADMIN,
    ("DELETE", "/site-settings/{key}"): ADMIN,
    ("GET", "/redirects"): ADMIN,
    ("POST", "/redirects"): ADMIN,
    ("DELETE", "/redirects/{redirect_id}"): ADMIN,
    # Users and the audit log (super admins only).
    ("GET", "/users"): SUPERADMIN,
    ("POST", "/users"): SUPERADMIN,
    ("PATCH", "/users/{user_id}"): SUPERADMIN,
    ("DELETE", "/users/{user_id}"): SUPERADMIN,
    ("GET", "/audit-log"): SUPERADMIN,
}

RATE_LIMITED = frozenset({"/auth/google", "/auth/dev-login", "/auth/refresh"})


def relative(route_path: str) -> str:
    return route_path[len(V1) :] if route_path.startswith(V1) else route_path


def minimum_kind(method: str, route_path: str) -> str:
    """The lowest caller kind that may use this endpoint (route path as declared)."""
    return RULES.get((method.upper(), relative(route_path)), SUPERADMIN)
