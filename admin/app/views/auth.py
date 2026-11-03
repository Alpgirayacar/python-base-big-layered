"""Signing in (Google only, plus the local developer sign-in) and out."""

from flask import Blueprint, current_app, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError
from app.config import Settings
from app.google_oauth import GoogleOAuthClient, GoogleSignInError
from app.security import safe_next_path
from app.session_store import TokenPair
from app.views.common import backend, tokens

blueprint = Blueprint("auth", __name__)


def _settings() -> Settings:
    settings: Settings = current_app.extensions["settings"]
    return settings


def _google() -> GoogleOAuthClient | None:
    client: GoogleOAuthClient | None = current_app.extensions["google_oauth"]
    return client


def _login_page(error: str | None = None, status: int = 200) -> tuple[str, int]:
    settings = _settings()
    page = render_template(
        "login.html",
        error=error,
        next_path=safe_next_path(request.values.get("next")),
        google_enabled=settings.google_enabled,
        dev_login=settings.dev_login,
    )
    return page, status


def _complete(pair: TokenPair, next_path: str) -> Response:
    """Store the pair, learn who signed in (role for the menu) and go on."""
    store = tokens()
    store.clear()  # a fresh session: nothing from before the sign-in survives
    store.save(pair)
    me = backend().auth.me()
    store.remember_user(me.email, me.role)
    return redirect(safe_next_path(next_path))


@blueprint.get("/login")
def login() -> tuple[str, int] | Response:
    if tokens().is_signed_in:
        return redirect(safe_next_path(request.args.get("next")))
    return _login_page()


@blueprint.post("/login/google")
def google_start() -> tuple[str, int] | Response:
    google = _google()
    if google is None:
        return _login_page("google_not_configured", 503)
    url, flow = google.start()
    tokens().start_flow(flow, safe_next_path(request.form.get("next")))
    return redirect(url)


@blueprint.get("/login/google/callback")
def google_callback() -> tuple[str, int] | Response:
    google = _google()
    store = tokens()
    flow = store.take_flow()
    next_path = store.take_next()
    if google is None:
        return _login_page("google_not_configured", 503)
    if request.args.get("error"):
        return _login_page("google_cancelled", 400)
    try:
        id_token = google.finish(
            flow, state=request.args.get("state"), code=request.args.get("code")
        )
        pair = backend().auth.google(id_token)
    except GoogleSignInError as exc:
        return _login_page(exc.code, 400)
    except ApiError as exc:
        return _login_page(exc.code, 403 if exc.status == 403 else 400)
    return _complete(pair, next_path)


@blueprint.post("/login/dev")
def dev_login() -> tuple[str, int] | Response:
    if not _settings().dev_login:
        return _login_page("dev_login_off", 403)
    try:
        pair = backend().auth.dev_login()
    except ApiError as exc:
        return _login_page(exc.code, 400)
    return _complete(pair, request.form.get("next", ""))


@blueprint.post("/logout")
def logout() -> Response:
    store = tokens()
    refresh = store.refresh_token
    if refresh:
        try:
            backend().auth.logout(refresh)
        except ApiError:
            current_app.logger.warning("backend sign-out failed; local session cleared anyway")
    store.clear()
    return redirect(url_for("auth.login"))
