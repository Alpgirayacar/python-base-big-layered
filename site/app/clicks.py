"""Which clicks count (spec 0002 CB-6; bizesor's ClickFilter, taken from ST's ClickCountFilter).

Visits and page views come from Cloudflare Web Analytics now; clicks stay the site's own count,
but a click counts only when every check passes:

- the name is on the allow-list (CLICK_NAMES),
- the user agent is not a bot,
- the request comes from a page of this site (Sec-Fetch-Site, or Origin for older browsers),
- the address is not a private one (loopback, Docker or home networks, link-local),
- the same address group, browser and name did not come within CLICK_REPEAT_SECONDS.

Signed-in panel users are NOT filtered here: the panel is a separate app on its own host
(admin.example.com) whose session cookie is never sent to the site, so the site cannot know who
is signed in. A project that serves both from one host can add that check here.

Memory only. The repeat check keeps a hash of address group + user agent + name, never the
address itself.
"""

import hashlib
import ipaddress
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from app.insights import CLICK_NAMES, UserAgentClassifier

CLICK_REPEAT_SECONDS = 2.0
CLICK_FILTER_MAX_KEYS = 10_000
IPV6_GROUP_PREFIX = 64


class ClientAddress:
    """The address a request came from (uvicorn sets it from Nginx's X-Forwarded-For).

    An IPv4 address is one client. An IPv6 address is not: a home line gets a whole /64 block
    and may use a new address for every request, so an IPv6 client is grouped by its /64."""

    def __init__(self, ip: str) -> None:
        self.ip = ip

    @classmethod
    def of(cls, connection: HTTPConnection) -> ClientAddress:
        return cls(connection.client.host if connection.client else "")

    @property
    def group(self) -> str:
        try:
            parsed = ipaddress.ip_address(self.ip)
        except ValueError:
            return self.ip
        if isinstance(parsed, ipaddress.IPv4Address):
            return str(parsed)
        if parsed.ipv4_mapped is not None:  # ::ffff:1.2.3.4 is the IPv4 client 1.2.3.4
            return str(parsed.ipv4_mapped)
        return str(ipaddress.ip_network(f"{parsed}/{IPV6_GROUP_PREFIX}", strict=False))

    @property
    def private(self) -> bool:
        """Loopback, private networks (Docker) and link-local addresses never count."""
        try:
            parsed = ipaddress.ip_address(self.ip)
        except ValueError:
            return False
        return parsed.is_private or parsed.is_loopback or parsed.is_link_local


class ClickFilter:
    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._seen: OrderedDict[str, float] = OrderedDict()

    @staticmethod
    def same_origin(connection: HTTPConnection) -> bool:
        """Sent by a page of this site: Sec-Fetch-Site says so, or (older browsers) Origin is
        this host. A request with neither is not counted."""
        fetch_site = connection.headers.get("sec-fetch-site", "").strip().lower()
        if fetch_site:
            return fetch_site == "same-origin"
        origin = urlsplit(connection.headers.get("origin", "").strip())
        host = connection.headers.get("host", "").split(":", 1)[0].lower()
        return origin.scheme in ("http", "https") and bool(host) and origin.hostname == host

    @staticmethod
    def private(ip: str) -> bool:
        return ClientAddress(ip).private

    def repeat(self, client: str, name: str) -> bool:
        """True when the same client sent the same name within CLICK_REPEAT_SECONDS; the first
        one is remembered (a repeat does not stretch the window)."""
        key = hashlib.sha256(f"{client}|{name}".encode()).hexdigest()
        now = self._now()
        with self._lock:
            seen = self._seen.get(key)
            if seen is not None and now - seen < CLICK_REPEAT_SECONDS:
                return True
            self._seen[key] = now
            self._seen.move_to_end(key)
            while self._seen:
                oldest_key, oldest = next(iter(self._seen.items()))
                if now - oldest < CLICK_REPEAT_SECONDS and len(self._seen) <= CLICK_FILTER_MAX_KEYS:
                    break
                del self._seen[oldest_key]
            return False

    def counts(self, connection: HTTPConnection, name: str) -> bool:
        user_agent = connection.headers.get("user-agent", "")
        address = ClientAddress.of(connection)
        if (
            name not in CLICK_NAMES
            or UserAgentClassifier.is_bot(user_agent)
            or not self.same_origin(connection)
            or address.private
        ):
            return False
        return not self.repeat(f"{address.group}|{user_agent}", name)
