"""Panel users and the audit log (super admins only)."""

from flask import Blueprint, abort, redirect, render_template, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError, Json
from app.session_store import ROLE_SUPERADMIN
from app.views.common import FormReader, backend, flash_error, flash_notice, require_role

blueprint = Blueprint("users", __name__, url_prefix="/users")

ROLES = ("editor", "admin", "superadmin")


def _find(user_id: int) -> Json:
    for user in backend().users.list():
        if user["id"] == user_id:
            return user
    abort(404)


def _role(form: FormReader) -> str:
    role = form.text("role")
    return role if role in ROLES else "editor"


@blueprint.get("")
@require_role(ROLE_SUPERADMIN)
def index() -> str:
    return render_template("users/list.html", users=backend().users.list(), roles=ROLES)


@blueprint.post("")
@require_role(ROLE_SUPERADMIN)
def create() -> Response:
    form = FormReader()
    try:
        backend().users.create(form.text("email"), form.text("name"), _role(form))
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
    else:
        flash_notice("saved")
    return redirect(url_for("users.index"))


@blueprint.get("/<int:user_id>/edit")
@require_role(ROLE_SUPERADMIN)
def edit(user_id: int) -> str:
    return render_template("users/form.html", user=_find(user_id), roles=ROLES)


@blueprint.post("/<int:user_id>/edit")
@require_role(ROLE_SUPERADMIN)
def update(user_id: int) -> Response:
    form = FormReader()
    changes = {"name": form.text("name"), "role": _role(form), "is_active": form.flag("is_active")}
    try:
        backend().users.update(user_id, changes)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
        return redirect(url_for("users.edit", user_id=user_id))
    flash_notice("saved")
    return redirect(url_for("users.index"))


@blueprint.post("/<int:user_id>/delete")
@require_role(ROLE_SUPERADMIN)
def delete(user_id: int) -> Response:
    try:
        backend().users.delete(user_id)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
    else:
        flash_notice("deleted")
    return redirect(url_for("users.index"))


@blueprint.get("/audit-log")
@require_role(ROLE_SUPERADMIN)
def audit_log() -> str:
    return render_template("users/audit_log.html", entries=backend().users.audit_log())
