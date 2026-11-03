"""Redirects of old addresses on the public site (admins and up)."""

from flask import Blueprint, redirect, render_template, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError
from app.session_store import ROLE_ADMIN
from app.views.common import (
    FormReader,
    backend,
    flash_error,
    flash_notice,
    page_offset,
    require_role,
)

blueprint = Blueprint("redirects", __name__, url_prefix="/redirects")

PAGE_SIZE = 50


@blueprint.get("")
@require_role(ROLE_ADMIN)
def index() -> str:
    page = backend().redirects.list(limit=PAGE_SIZE, offset=page_offset())
    return render_template("redirects/list.html", page=page)


@blueprint.post("")
@require_role(ROLE_ADMIN)
def create() -> Response:
    form = FormReader()
    status_code = 302 if form.text("status_code") == "302" else 301
    try:
        backend().redirects.create(form.text("source_path"), form.text("target_path"), status_code)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
    else:
        flash_notice("saved")
    return redirect(url_for("redirects.index"))


@blueprint.post("/<int:redirect_id>/delete")
@require_role(ROLE_ADMIN)
def delete(redirect_id: int) -> Response:
    backend().redirects.delete(redirect_id)
    flash_notice("deleted")
    return redirect(url_for("redirects.index"))
