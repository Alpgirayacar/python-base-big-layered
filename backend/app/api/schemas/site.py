from datetime import date, datetime
from typing import Any, Literal

from pydantic import EmailStr, Field

from app.api.schemas.common import InputModel, OutputModel

MessageStatus = Literal["new", "read", "archived"]


class ContactIn(InputModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    captcha_token: str = Field(default="", max_length=4096)
    # The visitor's address as the site saw it, only for the captcha check; never stored.
    remote_ip: str | None = Field(default=None, max_length=45)


class ContactOut(OutputModel):
    id: int
    name: str
    email: str
    subject: str
    body: str
    status: str
    created_at: datetime


class ContactUpdate(InputModel):
    status: MessageStatus


class SettingValueIn(InputModel):
    value: Any


class RedirectIn(InputModel):
    source_path: str = Field(min_length=1, max_length=500)
    target_path: str = Field(min_length=1, max_length=500)
    status_code: Literal[301, 302] = 301


class RedirectOut(OutputModel):
    id: int
    source_path: str
    target_path: str
    status_code: int
    hit_count: int
    last_hit_at: datetime | None


class EventIn(InputModel):
    day: date
    kind: Literal["page", "click"]
    name: str = Field(min_length=1, max_length=300)
    device: Literal["desktop", "mobile", "tablet"] = "desktop"
    source: str = Field(default="", max_length=200)
    count: int = Field(ge=1, le=1_000_000)
    visits: int = Field(default=0, ge=0, le=1_000_000)


class EventsIn(InputModel):
    events: list[EventIn] = Field(max_length=500)


class EventsOut(OutputModel):
    rows: int


# --- visitor numbers from Cloudflare Web Analytics (spec 0002) ---------------------------------


class CountedNameOut(OutputModel):
    name: str
    count: int
    visits: int = 0


class CloudflareDayOut(OutputModel):
    day: date
    page_views: int
    visits: int


class CloudflareMonthOut(OutputModel):
    month: date
    page_views: int
    visits: int


class CloudflareRangeOut(OutputModel):
    first: date
    last: date
    # "" when the asked range was used; "invalid" or "too_long" when it fell back to the default.
    notice: str
    days: int


class CloudflareSummaryOut(OutputModel):
    """The last `days` days asked live, plus the kept daily numbers of the same days.

    `state` "off": the three settings are missing; "failed": Cloudflare did not answer (`error`
    is "auth", "http" or "query"). In both cases the numbers are null and the lists empty: the
    panel never shows made-up numbers."""

    state: Literal["off", "ok", "failed"]
    error: str
    days: int
    page_views: int | None
    visits: int | None
    fetched_at: datetime | None
    lists: dict[str, list[CountedNameOut]]
    kept: list[CloudflareDayOut]


class CloudflareHistoryOut(OutputModel):
    """The kept numbers of a date range (any range up to 10 years)."""

    configured: bool
    range: CloudflareRangeOut
    page_views: int
    visits: int
    per_day: list[CloudflareDayOut]
    per_month: list[CloudflareMonthOut]
    lists: dict[str, list[CountedNameOut]]
    first_kept: date | None
    last_kept: date | None
    fetched_at: datetime | None
    missing_days: int
    shows_days: bool
