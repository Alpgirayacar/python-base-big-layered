"""Contact messages (admins and up): list with status filter, read, change status, delete."""

from flask import Blueprint, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError
from app.session_store import ROLE_ADMIN
from app.views.common import (
    PAGE_SIZE,
    FormReader,
    backend,
    flash_error,
    flash_notice,
    page_offset,
    require_role,
)

blueprint = Blueprint("messages", __name__, url_prefix="/messages")

STATUSES = ("new", "read", "archived")


@blueprint.get("")
@require_role(ROLE_ADMIN)
def index() -> str:
    status = request.args.get("status", "")
    status = status if status in STATUSES else ""
    page = backend().messages.list(status=status, limit=PAGE_SIZE, offset=page_offset())
    return render_template("messages/list.html", page=page, status=status, statuses=STATUSES)


@blueprint.get("/<int:message_id>")
@require_role(ROLE_ADMIN)
def detail(message_id: int) -> str:
    message = backend().messages.get(message_id)
    return render_template("messages/detail.html", message=message, statuses=STATUSES)


@blueprint.post("/<int:message_id>/status")
@require_role(ROLE_ADMIN)
def set_status(message_id: int) -> Response:
    status = FormReader().text("status")
    try:
        backend().messages.set_status(message_id, status)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
    else:
        flash_notice("saved")
    return redirect(url_for("messages.detail", message_id=message_id))


@blueprint.post("/<int:message_id>/delete")
@require_role(ROLE_ADMIN)
def delete(message_id: int) -> Response:
    backend().messages.delete(message_id)
    flash_notice("deleted")
    return redirect(url_for("messages.index"))
