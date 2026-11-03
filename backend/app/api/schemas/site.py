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
