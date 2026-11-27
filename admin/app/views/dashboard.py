"""The start page and the visit history (spec 0002).

Visits and page views come from Cloudflare Web Analytics, never from the site's own counter: the
start page shows the live numbers of the chosen period and the kept daily numbers; the history page
shows the kept numbers of any date range. Clicks stay the site's own (filtered) count.
"""

from datetime import UTC, date, datetime, timedelta, timezone

from flask import Blueprint, render_template, request

from app.views.common import backend

blueprint = Blueprint("dashboard", __name__)

PERIODS = (7, 30, 90)
SUMMARY_DAYS = 30
# Turkey keeps UTC+3 all year (no daylight saving since 2016); the backend counts days the same way.
LOCAL_ZONE = timezone(timedelta(hours=3))
# Longest text a date field can hold; the backend checks the range itself.
DATE_MAX_LENGTH = 20


@blueprint.app_template_filter("day")
def day_text(value: str | None) -> str:
    """An ISO date ("2026-11-26") as 26.11.2026; anything else as it came."""
    if not value:
        return ""
    try:
        return date.fromisoformat(value).strftime("%d.%m.%Y")
    except ValueError:
        return value


@blueprint.app_template_filter("moment")
def moment_text(value: str | None) -> str:
    """An ISO time from the backend as the local day and minute (26.11.2026 09:00)."""
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(LOCAL_ZONE).strftime("%d.%m.%Y %H:%M")


@blueprint.get("/")
def index() -> str:
    try:
        days = int(request.args.get("days", SUMMARY_DAYS))
    except ValueError:
        days = SUMMARY_DAYS
    days = days if days in PERIODS else SUMMARY_DAYS
    api = backend().analytics
    summary = api.summary(days)  # clicks: the site's own filtered count
    return render_template(
        "dashboard.html",
        days=days,
        periods=PERIODS,
        summary=summary,
        cloudflare=api.cloudflare(days),
    )


@blueprint.get("/visits")
def visits() -> str:
    first = request.args.get("first", "")[:DATE_MAX_LENGTH]
    last = request.args.get("last", "")[:DATE_MAX_LENGTH]
    history = backend().analytics.cloudflare_history(first, last)
    return render_template("visits.html", history=history)
