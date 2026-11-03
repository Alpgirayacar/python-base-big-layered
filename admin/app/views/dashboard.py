"""The start page: the site's visitor statistics of the last 30 days."""

from flask import Blueprint, render_template

from app.views.common import backend

blueprint = Blueprint("dashboard", __name__)

SUMMARY_DAYS = 30


@blueprint.get("/")
def index() -> str:
    summary = backend().analytics.summary(SUMMARY_DAYS)
    return render_template("dashboard.html", summary=summary)
