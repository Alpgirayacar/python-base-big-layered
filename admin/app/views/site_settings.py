"""Site settings (admins and up): one JSON value per key."""

import json

from flask import Blueprint, redirect, render_template, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError
from app.session_store import ROLE_ADMIN
from app.views.common import FormReader, backend, flash_error, flash_notice, require_role

blueprint = Blueprint("site_settings", __name__, url_prefix="/settings")


@blueprint.get("")
@require_role(ROLE_ADMIN)
def index() -> str:
    rows = [
        {"key": key, "json": json.dumps(value, ensure_ascii=False, indent=2)}
        for key, value in sorted(backend().site_settings.all().items())
    ]
    return render_template("settings/list.html", rows=rows)


@blueprint.post("/save")
@require_role(ROLE_ADMIN)
def save() -> Response:
    form = FormReader()
    key = form.text("key")
    try:
        value = json.loads(form.text("value") or "null")
    except ValueError:
        flash_error("json_invalid")
        return redirect(url_for("site_settings.index"))
    try:
        backend().site_settings.put(key, value)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
    else:
        flash_notice("saved")
    return redirect(url_for("site_settings.index"))


@blueprint.post("/delete")
@require_role(ROLE_ADMIN)
def delete() -> Response:
    try:
        backend().site_settings.delete(FormReader().text("key"))
    except ApiError as exc:
        if exc.status != 404:
            raise
        flash_error(exc.code)
    else:
        flash_notice("deleted")
    return redirect(url_for("site_settings.index"))
