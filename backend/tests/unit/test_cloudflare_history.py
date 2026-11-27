"""Spec 0002: Cloudflare's daily numbers kept for good (logic ported from bizesor's spec 0026).

The click filter lives in the site (site/tests/test_clicks.py)."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.container import build_cloudflare, build_container
from app.core.clock import FixedClock
from app.core.config import load_settings
from app.integrations.cloudflare import (
    CachedCloudflare,
    CloudflareAnalyticsClient,
    CloudflareSummary,
    CloudflareUnavailableError,
    CountedName,
    build_query,
)
from app.main import CloudflareHistoryTask
from app.models.site import CF_KEY_MAX_LENGTH, CF_ROWS_PER_KIND
from app.repositories.site import CloudflareRow
from app.service.cloudflare import (
    REFRESH_DAYS,
    RETENTION_DAYS,
    SKIPPED_OFF,
    CloudflareHistorySync,
    HistoryPlanner,
    HistoryRange,
)
from tests.conftest import UNREACHABLE_DATABASE_URL
from tests.support import MemoryStorage

ACCOUNT = "0123456789abcdef0123456789abcdef"
SITE = "fedcba9876543210fedcba9876543210"
# 2026-11-27 10:00 in Istanbul (UTC+3).
NOW = datetime(2026, 11, 27, 7, 0, tzinfo=UTC)
TODAY = date(2026, 11, 27)


# --- planner (CB-3) -----------------------------------------------------------------------------


def test_the_first_run_plans_every_day_cloudflare_still_has_newest_first_without_today() -> None:
    days = HistoryPlanner.days_to_fetch(TODAY, set())
    assert len(days) == RETENTION_DAYS
    assert days[0] == TODAY - timedelta(days=1) and days[-1] == TODAY - timedelta(RETENTION_DAYS)
    assert TODAY not in days and days == sorted(days, reverse=True)


def test_later_runs_fetch_the_last_two_days_again_and_only_the_missing_older_ones() -> None:
    stored = {TODAY - timedelta(days=n) for n in range(1, RETENTION_DAYS + 1)}
    stored.discard(TODAY - timedelta(days=40))
    days = HistoryPlanner.days_to_fetch(TODAY, stored)
    recent = [TODAY - timedelta(days=n) for n in range(1, REFRESH_DAYS + 1)]
    assert days == [*recent, TODAY - timedelta(days=40)]


def test_a_day_window_is_the_istanbul_day_and_the_query_asks_it_in_utc() -> None:
    start, end = HistoryPlanner.window(date(2026, 11, 26))
    query = build_query(ACCOUNT, SITE, start, end, top=100)
    assert 'datetime_geq: "2026-11-25T21:00:00Z"' in query
    assert 'datetime_leq: "2026-11-26T20:59:59Z"' in query
    assert "limit: 100," in query


def test_rows_keep_the_total_and_the_top_rows_of_each_list_with_cut_keys_added() -> None:
    long_name = "/" + "a" * (CF_KEY_MAX_LENGTH + 20)
    pages = [CountedName(long_name + "x", 2, 1), CountedName(long_name + "y", 3, 2)]
    pages += [CountedName(f"/p{n}", 1, 1) for n in range(CF_ROWS_PER_KIND + 5)]
    summary = CloudflareSummary(page_views=50, visits=20, lists={"pages": pages})
    rows = HistoryPlanner.rows(summary)
    assert rows[0] == CloudflareRow("total", "*", 50, 20)
    cut = [row for row in rows if row.kind == "pages" and len(row.key) == CF_KEY_MAX_LENGTH]
    assert cut == [CloudflareRow("pages", long_name[:CF_KEY_MAX_LENGTH], 5, 3)]
    assert len([row for row in rows if row.kind == "pages"]) == CF_ROWS_PER_KIND - 1


# --- date range of the history page (CB-5) ------------------------------------------------------


def test_the_default_range_is_the_last_twelve_calendar_months_up_to_yesterday() -> None:
    assert HistoryRange.resolve("", "", TODAY) == HistoryRange(
        date(2025, 12, 1), date(2026, 11, 26)
    )
    january = HistoryRange.default(date(2026, 1, 1))
    assert january == HistoryRange(date(2025, 1, 1), date(2025, 12, 31))


@pytest.mark.parametrize(
    ("first", "last", "notice"),
    [
        ("2026-13-01", "2026-12-01", "invalid"),
        ("2026-05-01", "2026-04-01", "invalid"),
        ("2010-01-01", "2026-01-01", "too_long"),
        ("<script>", "", "invalid"),
    ],
)
def test_a_bad_range_falls_back_to_the_default_with_a_notice(
    first: str, last: str, notice: str
) -> None:
    found = HistoryRange.resolve(first, last, TODAY)
    assert (found.first, found.last, found.notice) == (
        date(2025, 12, 1),
        TODAY - timedelta(1),
        notice,
    )


def test_a_good_range_is_kept() -> None:
    assert HistoryRange.resolve("2026-03-01", "2026-03-31", TODAY) == HistoryRange(
        date(2026, 3, 1), date(2026, 3, 31)
    )


# --- one run (CB-3) -----------------------------------------------------------------------------


class _Stats:
    def __init__(self, stored: set[date]) -> None:
        self.stored = stored
        self.saved: dict[date, list[CloudflareRow]] = {}

    def stored_days(self, first: date, last: date) -> set[date]:
        return self.stored

    def replace_day(self, day: date, rows: list[CloudflareRow], fetched_at: datetime) -> None:
        self.saved[day] = rows


class _Uow:
    def __init__(self, stored: set[date]) -> None:
        self.cloudflare_stats = _Stats(stored)
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        pass


class _Cloudflare:
    def __init__(self, failures: dict[date, str] | None = None) -> None:
        self.failures = failures or {}
        self.asked: list[date] = []

    def summary(self, start: datetime, end: datetime, top: int = 10) -> CloudflareSummary:
        day = start.date()
        self.asked.append(day)
        if day in self.failures:
            raise CloudflareUnavailableError(self.failures[day])
        return CloudflareSummary(page_views=day.day, visits=1)


def _sync(uow: _Uow, cloudflare: _Cloudflare | None) -> CloudflareHistorySync:
    cached = CachedCloudflare(cloudflare) if cloudflare else None  # type: ignore[arg-type]
    return CloudflareHistorySync(uow, cached, FixedClock(NOW))  # type: ignore[arg-type]


def _all_but_recent() -> set[date]:
    return {TODAY - timedelta(days=n) for n in range(REFRESH_DAYS + 1, RETENTION_DAYS + 1)}


def test_without_the_settings_a_run_does_nothing() -> None:
    assert _sync(_Uow(set()), None).run_once(lambda _: False).skipped == SKIPPED_OFF


def test_a_run_saves_each_planned_day_and_commits_it() -> None:
    uow, cloudflare = _Uow(_all_but_recent()), _Cloudflare()
    run = _sync(uow, cloudflare).run_once(lambda _: False)
    assert (run.planned, run.saved, run.failed, run.stopped) == (2, 2, 0, "")
    yesterday = TODAY - timedelta(days=1)
    assert uow.cloudflare_stats.saved[yesterday][0] == CloudflareRow("total", "*", 26, 1)
    assert uow.commits == 2


def test_a_passing_error_skips_the_day_and_a_refused_token_stops_the_run() -> None:
    yesterday, before = TODAY - timedelta(days=1), TODAY - timedelta(days=2)
    uow, cloudflare = _Uow(_all_but_recent()), _Cloudflare({yesterday: "http"})
    run = _sync(uow, cloudflare).run_once(lambda _: False)
    assert (run.saved, run.failed) == (1, 1) and list(uow.cloudflare_stats.saved) == [before]
    refused = _Cloudflare({yesterday: "auth"})
    run = _sync(_Uow(set()), refused).run_once(lambda _: False)
    assert run.stopped == "auth" and run.saved == 0 and refused.asked == [yesterday]


def test_a_run_ends_between_two_days_when_the_application_stops() -> None:
    cloudflare = _Cloudflare()
    run = _sync(_Uow(set()), cloudflare).run_once(lambda _: True)
    assert run.saved == 1 and len(cloudflare.asked) == 1


def test_the_dashboard_period_keeps_the_days_up_to_yesterday() -> None:
    assert HistoryRange.last_days(TODAY, 7) == HistoryRange(date(2026, 11, 20), date(2026, 11, 26))


# --- the Cloudflare client: errors never carry the token ----------------------------------------

TOKEN = "secret-token-value-0123456789"


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> CloudflareAnalyticsClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return CloudflareAnalyticsClient(TOKEN, ACCOUNT, SITE, http=http)


def _answer(status: int, body: Any = None) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(status, json=body)


def test_the_client_reads_totals_and_lists_and_sends_the_token_only_as_a_header() -> None:
    seen: list[httpx.Request] = []
    body = {
        "data": {
            "viewer": {
                "accounts": [
                    {
                        "total": [{"count": 40, "sum": {"visits": 12}}],
                        "pages": [
                            {"count": 30, "sum": {"visits": 9}, "dimensions": {"requestPath": "/"}}
                        ],
                    }
                ]
            }
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=body)

    found = _client(handler).summary(NOW - timedelta(days=7), NOW)
    assert (found.page_views, found.visits) == (40, 12)
    assert found.lists["pages"] == [CountedName("/", 30, 9)] and found.lists["devices"] == []
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in seen[0].content.decode()


@pytest.mark.parametrize(
    ("handler", "code"),
    [
        (_answer(401), "auth"),
        (_answer(403), "auth"),
        (_answer(502), "http"),
        (_answer(200, {"errors": [{"message": "not authorized for that account"}]}), "auth"),
        (_answer(200, {"errors": [{"message": "unknown field"}]}), "query"),
        (_answer(200, {"data": {"viewer": {"accounts": []}}}), "auth"),
    ],
)
def test_cloudflare_errors_have_a_code_and_never_the_token(
    handler: Callable[[httpx.Request], httpx.Response], code: str
) -> None:
    with pytest.raises(CloudflareUnavailableError) as error:
        _client(handler).summary(NOW - timedelta(days=7), NOW)
    assert error.value.code == code and TOKEN not in str(error.value)


def test_a_network_error_is_an_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(CloudflareUnavailableError) as error:
        _client(handler).summary(NOW - timedelta(days=7), NOW)
    assert error.value.code == "http"


def test_ids_that_are_not_32_hex_never_reach_the_query() -> None:
    with pytest.raises(CloudflareUnavailableError) as error:
        build_query('x" } evil', SITE, NOW, NOW)
    assert error.value.code == "auth"


# --- settings: off without all three, never started in tests ------------------------------------


@pytest.mark.parametrize(
    "missing",
    ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_WEB_ANALYTICS_SITE_TAG"],
)
def test_without_any_of_the_three_settings_cloudflare_is_off(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    values = {
        "CLOUDFLARE_API_TOKEN": TOKEN,
        "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
        "CLOUDFLARE_WEB_ANALYTICS_SITE_TAG": SITE,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    assert build_cloudflare(load_settings()) is not None
    monkeypatch.setenv(missing, "")
    assert build_cloudflare(load_settings()) is None
    monkeypatch.setenv(missing, "   ")
    assert build_cloudflare(load_settings()) is None


def test_the_history_task_never_starts_in_the_test_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("CLOUDFLARE_WEB_ANALYTICS_SITE_TAG", SITE)
    container = build_container(load_settings(), storage=MemoryStorage())
    assert container.deps.cloudflare is not None
    assert CloudflareHistoryTask.wanted(container) is False
    local = replace(
        container.deps, settings=load_settings().model_copy(update={"environment": "local"})
    )
    container.deps = local
    assert CloudflareHistoryTask.wanted(container) is True
