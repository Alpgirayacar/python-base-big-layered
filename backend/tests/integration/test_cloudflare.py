"""Spec 0002 against a real PostgreSQL: Cloudflare's daily numbers kept for good, and the two
read-only endpoints the panel uses (live summary, history of a date range)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import Engine, text

from app.core.clock import Clock
from app.integrations.cloudflare import (
    CachedCloudflare,
    CloudflareSummary,
    CloudflareUnavailableError,
    CountedName,
)
from app.main import CloudflareHistoryTask
from app.repositories.site import CloudflareRow
from app.service.registry import ServiceContainer
from tests.integration.conftest import Api

pytestmark = pytest.mark.integration

FETCHED = datetime(2026, 11, 27, 6, 0, tzinfo=UTC)
SUMMARY = "/api/v1/analytics/cloudflare"
HISTORY = "/api/v1/analytics/cloudflare/history"


class _Cloudflare:
    def __init__(self, error: str = "") -> None:
        self.error = error

    def summary(self, start: datetime, end: datetime, top: int = 10) -> CloudflareSummary:
        if self.error:
            raise CloudflareUnavailableError(self.error)
        lists = {
            "pages": [CountedName("/live-page", 7, 3)],
            "devices": [CountedName("mobile", 7, 3)],
        }
        return CloudflareSummary(page_views=4321, visits=1234, lists=lists)


def _container(api: Api) -> ServiceContainer:
    app = api.client.app
    found: ServiceContainer = app.state.container  # type: ignore[attr-defined]
    return found


def _use(api: Api, cloudflare: _Cloudflare | None) -> None:
    container = _container(api)
    cached = CachedCloudflare(cloudflare) if cloudflare else None  # type: ignore[arg-type]
    container.deps = replace(container.deps, cloudflare=cached)


def _keep(api: Api, day: date, rows: list[CloudflareRow]) -> None:
    with _container(api).scope() as registry:
        registry.uow.cloudflare_stats.replace_day(day, rows, FETCHED)
        registry.uow.commit()


# --- the kept days (CB-2, CB-3) ------------------------------------------------------------------


def test_a_day_kept_again_replaces_the_rows_before_it(api: Api, engine: Engine) -> None:
    day = date(2026, 11, 20)
    _keep(api, day, [CloudflareRow("total", "*", 10, 4), CloudflareRow("pages", "/a", 10, 4)])
    _keep(api, day, [CloudflareRow("total", "*", 12, 5)])
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT kind, key, page_views, visits FROM cloudflare_daily_stats")
        ).all()
    assert [tuple(row) for row in rows] == [("total", "*", 12, 5)]


def test_a_run_keeps_the_days_cloudflare_gives(api: Api, engine: Engine) -> None:
    _use(api, _Cloudflare())
    pauses: list[float] = []

    def wait(seconds: float) -> bool:  # "stopping" after the third day
        pauses.append(seconds)
        return len(pauses) >= 3

    with _container(api).scope() as registry:
        run = registry.cloudflare_history.run_once(wait)
    assert run.saved == 3
    with engine.connect() as connection:
        totals = connection.execute(
            text("SELECT count(*) FROM cloudflare_daily_stats WHERE kind = 'total'")
        ).scalar()
    assert totals == 3


# --- live summary (CB-4) -------------------------------------------------------------------------


def test_without_the_settings_the_summary_says_off_and_has_no_numbers(api: Api) -> None:
    body = api.client.get(SUMMARY, headers=api.headers_for("editor")).json()
    assert (body["state"], body["page_views"], body["visits"], body["lists"]) == (
        "off",
        None,
        None,
        {},
    )


def test_with_cloudflare_the_summary_has_its_numbers_and_the_kept_days(api: Api) -> None:
    _use(api, _Cloudflare())
    yesterday = Clock().today() - timedelta(days=1)
    _keep(api, yesterday, [CloudflareRow("total", "*", 88, 77)])
    _keep(api, yesterday - timedelta(days=10), [CloudflareRow("total", "*", 5, 5)])
    body = api.client.get(f"{SUMMARY}?days=7", headers=api.headers_for("editor")).json()
    assert (body["state"], body["days"], body["page_views"], body["visits"]) == (
        "ok",
        7,
        4321,
        1234,
    )
    assert body["fetched_at"] is not None
    assert body["lists"]["pages"] == [{"name": "/live-page", "count": 7, "visits": 3}]
    assert body["kept"] == [{"day": yesterday.isoformat(), "page_views": 88, "visits": 77}]


def test_when_cloudflare_fails_the_summary_says_why_and_shows_no_numbers(api: Api) -> None:
    _use(api, _Cloudflare("auth"))
    body = api.client.get(SUMMARY, headers=api.headers_for("admin")).json()
    assert (body["state"], body["error"], body["visits"], body["lists"]) == (
        "failed",
        "auth",
        None,
        {},
    )


# --- history of a date range (CB-5) --------------------------------------------------------------


def test_the_history_sums_the_kept_days_by_month_and_day(api: Api) -> None:
    for day, views in ((date(2026, 10, 30), 5), (date(2026, 11, 2), 7), (date(2026, 11, 3), 9)):
        _keep(
            api,
            day,
            [
                CloudflareRow("total", "*", views, 2),
                CloudflareRow("pages", "/a", views, 2),
                CloudflareRow("countries", "TR", views, 2),
            ],
        )
    query = "?first=2026-10-01&last=2026-11-30"
    body = api.client.get(HISTORY + query, headers=api.headers_for("editor")).json()
    assert body["range"] == {"first": "2026-10-01", "last": "2026-11-30", "notice": "", "days": 61}
    assert (body["page_views"], body["visits"], body["missing_days"]) == (21, 6, 58)
    assert body["per_month"] == [
        {"month": "2026-10-01", "page_views": 5, "visits": 2},
        {"month": "2026-11-01", "page_views": 16, "visits": 4},
    ]
    assert body["shows_days"] is True and len(body["per_day"]) == 3
    assert body["lists"]["pages"] == [{"name": "/a", "count": 21, "visits": 6}]
    assert (body["first_kept"], body["last_kept"]) == ("2026-10-30", "2026-11-03")
    assert body["configured"] is False


def test_a_bad_range_falls_back_to_the_default_with_a_notice(api: Api) -> None:
    query = "?first=2026-05-01&last=2026-04-01"
    body = api.client.get(HISTORY + query, headers=api.headers_for("editor")).json()
    assert body["range"]["notice"] == "invalid"
    assert body["range"]["last"] == (Clock().today() - timedelta(days=1)).isoformat()


# --- permissions (PB-3) ---------------------------------------------------------------------------


def test_only_panel_users_read_the_visitor_numbers(api: Api) -> None:
    editor = api.headers_for("editor")
    for path in (SUMMARY, HISTORY):
        assert api.client.get(path).status_code == 401
        assert api.client.get(path, headers=api.site).status_code == 403
        assert api.client.get(path, headers=editor).status_code == 200


def test_only_one_worker_runs_the_history_at_a_time(api: Api, engine: Engine) -> None:
    """Production runs two workers, each with the task: the lock keeps it to one run."""
    _use(api, _Cloudflare())
    container = _container(api)
    task = CloudflareHistoryTask(container)
    task.stopping.set()  # a run that gets the lock keeps one day and stops
    with container.deps.database.exclusive(CloudflareHistoryTask.LOCK_NAME) as first:
        assert first is True
        with container.deps.database.exclusive(CloudflareHistoryTask.LOCK_NAME) as second:
            assert second is False
        task.run_once()  # another worker holds the lock: nothing is fetched
        with engine.connect() as connection:
            kept = connection.execute(text("SELECT count(*) FROM cloudflare_daily_stats")).scalar()
        assert kept == 0
    task.run_once()  # the lock is free again
    with engine.connect() as connection:
        kept = connection.execute(
            text("SELECT count(*) FROM cloudflare_daily_stats WHERE kind = 'total'")
        ).scalar()
    assert kept == 1
