"""Small helpers every blueprint uses: the backend client, form reading, roles, messages."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import abort, current_app, flash, request
from werkzeug.datastructures import FileStorage

from app.backend import BackendClient, Upload
from app.session_store import TokenStore

PAGE_SIZE = 20
# Flash categories: the layout turns the code into a Turkish text (templates/_messages.html).
ERROR = "error"
NOTICE = "notice"


def backend() -> BackendClient:
    client: BackendClient = current_app.extensions["backend_client"]
    return client


def tokens() -> TokenStore:
    store: TokenStore = current_app.extensions["token_store"]
    return store


def flash_error(code: str) -> None:
    flash(code, ERROR)


def flash_notice(code: str) -> None:
    flash(code, NOTICE)


def require_role[**P, R](role: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Hide a page from lower roles. Only a convenience: the backend enforces every call."""

    def decorator(view: Callable[P, R]) -> Callable[P, R]:
        @wraps(view)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = tokens().user
            if user is None or not user.at_least(role):
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorator


class FormReader:
    """Typed access to the submitted form (always stripped strings)."""

    def __init__(self) -> None:
        self._form = request.form
        self._files = request.files

    def text(self, name: str) -> str:
        return (self._form.get(name) or "").strip()

    def optional(self, name: str) -> str | None:
        return self.text(name) or None

    def number(self, name: str, default: int = 0) -> int:
        try:
            return int(self.text(name))
        except ValueError:
            return default

    def flag(self, name: str) -> bool:
        return name in self._form

    def values(self, name: str) -> list[str]:
        return [v.strip() for v in self._form.getlist(name)]

    def upload(self, name: str) -> Upload | None:
        return as_upload(self._files.get(name))

    def uploads(self, name: str) -> list[Upload | None]:
        return [as_upload(f) for f in self._files.getlist(name)]

    def as_dict(self) -> dict[str, Any]:
        """The submitted values, to fill a form again after an error."""
        return {key: self._form.get(key, "") for key in self._form}


def as_upload(storage: FileStorage | None) -> Upload | None:
    if storage is None or not storage.filename:
        return None
    return Upload(
        filename=storage.filename,
        stream=storage.stream,
        content_type=storage.mimetype or "application/octet-stream",
    )


def page_offset() -> int:
    try:
        return max(0, int(request.args.get("offset", "0")))
    except ValueError:
        return 0
