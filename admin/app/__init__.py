"""Admin panel (Flask 3). It never touches the database and never imports backend code: every
read and write goes through the backend's HTTP API (/api/v1).

Run with:  gunicorn "app:create_app()"
"""

from datetime import timedelta
from typing import Any

from flask import Flask, Response, current_app, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException, InternalServerError, RequestEntityTooLarge
from werkzeug.wrappers import Response as WerkzeugResponse

from app.backend import ApiError, BackendClient, SessionExpiredError
from app.config import MIB, Settings, check_safe, load_settings
from app.google_oauth import GoogleOAuthClient
from app.security import LoginGuard, SecurityHeaders, safe_next_path
from app.session_store import TokenStore
from app.views import (
    articles,
    auth,
    dashboard,
    health,
    messages,
    redirects,
    site_settings,
    taxonomy,
    users,
)

SESSION_LIFETIME = timedelta(hours=12)


class PanelApp:
    """Builds the Flask application from Settings: extensions, guards, blueprints, handlers."""

    def __init__(self, settings: Settings) -> None:
        check_safe(settings)  # also for settings passed in directly (tests)
        self.settings = settings
        self.tokens = TokenStore()
        self.headers = SecurityHeaders(settings.media_origin)
        self.csrf = CSRFProtect()

    def build(self) -> Flask:
        settings = self.settings
        app = Flask(__name__)
        app.config.update(
            SECRET_KEY=settings.secret_key.get_secret_value(),
            SESSION_COOKIE_NAME="admin_session",
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SECURE=settings.secure_cookies,
            SESSION_COOKIE_SAMESITE="Lax",
            PERMANENT_SESSION_LIFETIME=SESSION_LIFETIME,
            WTF_CSRF_TIME_LIMIT=int(SESSION_LIFETIME.total_seconds()),
            MAX_CONTENT_LENGTH=settings.max_content_length,
            # Article bodies may be up to 500 000 characters (several bytes each in UTF-8).
            MAX_FORM_MEMORY_SIZE=4 * MIB,
        )
        app.jinja_env.autoescape = True
        app.extensions["settings"] = settings
        app.extensions["token_store"] = self.tokens
        app.extensions["backend_client"] = BackendClient(settings.api_base, self.tokens)
        app.extensions["google_oauth"] = self._google()
        # The sign-in guard runs before CSRF: a visitor without a session is sent to the
        # sign-in page instead of getting a CSRF error for a form they never loaded.
        app.before_request(LoginGuard(self.tokens))
        self.csrf.init_app(app)
        for blueprint in (
            health.blueprint,
            auth.blueprint,
            dashboard.blueprint,
            articles.blueprint,
            *(area.blueprint for area in taxonomy.AREAS),
            messages.blueprint,
            site_settings.blueprint,
            redirects.blueprint,
            users.blueprint,
        ):
            app.register_blueprint(blueprint)
        app.context_processor(self._template_context)
        app.after_request(self.headers.apply)
        app.register_error_handler(SessionExpiredError, _session_expired)
        app.register_error_handler(ApiError, _api_error)
        app.register_error_handler(CSRFError, _csrf_failed)
        app.register_error_handler(RequestEntityTooLarge, _too_large)
        app.register_error_handler(HTTPException, _http_error)
        app.register_error_handler(Exception, _unexpected_error)
        return app

    def _google(self) -> GoogleOAuthClient | None:
        s = self.settings
        if not s.google_client_id or s.google_client_secret is None:
            return None
        return GoogleOAuthClient(
            s.google_client_id, s.google_client_secret.get_secret_value(), str(s.public_url)
        )

    def _template_context(self) -> dict[str, Any]:
        user = self.tokens.user
        return {
            "current_user": user,
            "upload_max_mb": self.settings.upload_max_mb,
            "app_name": self.settings.app_name,
        }


def create_app(settings: Settings | None = None) -> Flask:
    return PanelApp(settings or load_settings()).build()


def _wants_json() -> bool:
    return request.path.endswith("/import-document")


def _session_expired(error: SessionExpiredError) -> WerkzeugResponse | tuple[dict[str, str], int]:
    """The backend no longer accepts this sign-in: clear everything, sign in again."""
    tokens: TokenStore = current_app.extensions["token_store"]
    tokens.clear()
    if _wants_json():
        return {"code": "session_ended"}, 401
    next_path = request.full_path.rstrip("?") if request.method == "GET" else ""
    return redirect(url_for("auth.login", next=safe_next_path(next_path)))


def _api_error(error: ApiError) -> tuple[str, int]:
    if error.status == 403:
        return render_template("errors/403.html", code=error.code), 403
    if error.status == 404:
        return render_template("errors/404.html"), 404
    status = error.status if error.status >= 400 else 502
    return render_template("errors/error.html", code=error.code, status=status), status


def _csrf_failed(error: CSRFError) -> tuple[str, int]:
    return render_template("errors/error.html", code="csrf_failed", status=400), 400


def _too_large(error: RequestEntityTooLarge) -> tuple[str, int]:
    return render_template("errors/error.html", code="file_too_large", status=413), 413


def _http_error(error: HTTPException) -> tuple[str, int] | Response:
    status = error.code or 500
    if status == 403:
        return render_template("errors/403.html", code="forbidden_role"), 403
    if status == 404:
        return render_template("errors/404.html"), 404
    return render_template("errors/error.html", code="http_error", status=status), status


def _unexpected_error(error: Exception) -> tuple[str, int] | Response:
    """No stack trace or detail reaches the browser; the trace goes to the log."""
    if isinstance(error, HTTPException):
        return _http_error(error)
    current_app.logger.exception("unhandled error")
    return _http_error(InternalServerError())
