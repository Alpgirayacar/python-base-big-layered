"""The site's own anonymous click counts, sent to the backend every minute.

Clicks arrive from site.js through the beacon endpoint; app.clicks decides which ones count
(allow-list, not a bot, from this site, not a private address, no repeat within 2 seconds).
Nothing that identifies a visitor is kept: the IP is used only for a short in-memory rate limit
and is never stored or sent.

Page views (off, spec 0002 CB-1): visits and page views come from Cloudflare Web Analytics.
PageViewMiddleware below is no longer added in app/__init__.py; it is kept, with its tests, to
turn it back on if a project ever wants the site's own count again (it counts every successful
HTML GET that does not call itself a bot, so hidden bots inflate it).
"""

import asyncio
import contextlib
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api_client import ApiClient, ApiUnavailableError
from app.models import AnalyticsEvent

logger = logging.getLogger("site.insights")

ISTANBUL = ZoneInfo("Europe/Istanbul")

# The clicks that are counted; anything else sent to the beacon is dropped.
CLICK_NAMES = frozenset({"nav", "audio_play", "document_download", "share", "contact_sent"})


class UserAgentClassifier:
    _BOTS = re.compile(
        r"bot|crawl|spider|slurp|bingpreview|facebookexternalhit|headless|lighthouse|pingdom"
        r"|curl|wget|python-requests|httpx|python-urllib|go-http-client|java/",
        re.IGNORECASE,
    )
    _TABLET = re.compile(r"ipad|tablet|kindle|silk|playbook|(android(?!.*mobile))", re.IGNORECASE)
    _MOBILE = re.compile(r"mobi|iphone|ipod|android|windows phone|opera mini", re.IGNORECASE)

    @classmethod
    def is_bot(cls, user_agent: str) -> bool:
        return not user_agent or cls._BOTS.search(user_agent) is not None

    @classmethod
    def device(cls, user_agent: str) -> str:
        if cls._TABLET.search(user_agent):
            return "tablet"
        if cls._MOBILE.search(user_agent):
            return "mobile"
        return "desktop"


class RateLimiter:
    """At most `limit` events per address per `window` seconds, in memory only."""

    def __init__(
        self,
        limit: int = 60,
        window: float = 60.0,
        max_addresses: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window
        self._max_addresses = max_addresses
        self._clock = clock
        self._seen: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def allow(self, address: str) -> bool:
        now = self._clock()
        with self._lock:
            start, used = self._seen.get(address, (now, 0))
            if now - start >= self._window:
                start, used = now, 0
            if used >= self._limit:
                return False
            self._seen[address] = (start, used + 1)
            if len(self._seen) > self._max_addresses:
                self._seen = {a: v for a, v in self._seen.items() if now - v[0] < self._window}
            return True


@dataclass(frozen=True, slots=True)
class _Key:
    day: date
    kind: str
    name: str
    device: str
    source: str


class InsightsBuffer:
    """Thread-safe counters in memory until the next flush (the beacon handler runs in a pool)."""

    MAX_KEYS = 20_000  # a backend that stays away long does not fill the memory
    MAX_NAME = 300
    MAX_SOURCE = 100
    BATCH = 500

    def __init__(
        self,
        own_host: str,
        *,
        rate_limiter: RateLimiter | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._own_host = own_host.lower()
        self._limiter = rate_limiter or RateLimiter()
        self._now = now
        self._counts: dict[_Key, list[int]] = {}
        self._lock = threading.Lock()

    # --- recording -----------------------------------------------------------------------

    def record_page(self, path: str, user_agent: str, referrer: str, address: str) -> bool:
        if UserAgentClassifier.is_bot(user_agent) or not self._limiter.allow(address):
            return False
        source, visit = self.source_of(referrer)
        self._add("page", path, user_agent, source, visit=visit)
        return True

    def record_click(self, name: str, user_agent: str, address: str) -> bool:
        if name not in CLICK_NAMES or UserAgentClassifier.is_bot(user_agent):
            return False
        if not self._limiter.allow(address):
            return False
        self._add("click", name, user_agent, "", visit=False)
        return True

    def source_of(self, referrer: str) -> tuple[str, bool]:
        """The referring host (without "www.") and whether this page view starts a visit: it came
        from another site or from nowhere. A page reached from inside the site: ("", False)."""
        host = (urlsplit(referrer).hostname or "").lower() if referrer else ""
        if host and host == self._own_host:
            return "", False
        host = host.removeprefix("www.")
        return host[: self.MAX_SOURCE], True

    def day(self) -> date:
        return self._now().astimezone(ISTANBUL).date()

    def _add(self, kind: str, name: str, user_agent: str, source: str, *, visit: bool) -> None:
        key = _Key(
            self.day(), kind, name[: self.MAX_NAME], UserAgentClassifier.device(user_agent), source
        )
        with self._lock:
            row = self._counts.get(key)
            if row is None:
                if len(self._counts) >= self.MAX_KEYS:
                    return
                row = self._counts[key] = [0, 0]
            row[0] += 1
            row[1] += 1 if visit else 0

    # --- flushing ------------------------------------------------------------------------

    def take(self) -> list[AnalyticsEvent]:
        with self._lock:
            counts, self._counts = self._counts, {}
        return [
            AnalyticsEvent(
                day=k.day,
                kind=k.kind,
                name=k.name,
                device=k.device,
                source=k.source,
                count=c,
                visits=v,
            )
            for k, (c, v) in counts.items()
        ]

    def put_back(self, events: list[AnalyticsEvent]) -> None:
        """A failed send: the rows wait for the next flush."""
        with self._lock:
            for e in events:
                key = _Key(e.day, e.kind, e.name, e.device, e.source)
                row = self._counts.setdefault(key, [0, 0])
                row[0] += e.count
                row[1] += e.visits

    def flush(self, client: ApiClient) -> int:
        events = self.take()
        sent = 0
        for start in range(0, len(events), self.BATCH):
            chunk = events[start : start + self.BATCH]
            try:
                client.send_events(chunk)
            except ApiUnavailableError as exc:
                logger.warning("statistics not sent, kept for the next flush: %s", exc)
                self.put_back(events[start:])
                return sent
            sent += len(chunk)
        return sent


class InsightsFlusher:
    """The lifespan background task: flush every `interval` seconds, and once more at shutdown."""

    def __init__(self, buffer: InsightsBuffer, client: ApiClient, interval: float = 60.0) -> None:
        self._buffer = buffer
        self._client = client
        self._interval = interval
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await asyncio.to_thread(self._buffer.flush, self._client)

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                await asyncio.to_thread(self._buffer.flush, self._client)
            except Exception:  # the loop must survive anything; the next round tries again
                logger.exception("statistics flush failed")


class PageViewMiddleware:
    """Counts successful HTML GETs (pure ASGI; sees the final status and content type)."""

    def __init__(self, app: ASGIApp, buffer: InsightsBuffer) -> None:
        self.app = app
        self.buffer = buffer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "GET":
            await self.app(scope, receive, send)
            return
        counted = False

        async def wrapped(message: Message) -> None:
            nonlocal counted
            if message["type"] == "http.response.start" and not counted:
                counted = True
                content_type = Headers(raw=message.get("headers", [])).get("content-type", "")
                if message["status"] == 200 and content_type.startswith("text/html"):
                    self._record(scope)
            await send(message)

        await self.app(scope, receive, wrapped)

    def _record(self, scope: Scope) -> None:
        headers = Headers(scope=scope)
        client = scope.get("client")
        address = client[0] if client else ""
        self.buffer.record_page(
            scope["path"],
            headers.get("user-agent", ""),
            headers.get("referer", ""),
            address,
        )
