"""Template rendering: one PageRenderer holds the Jinja environment and its globals.

All visible text lives in the templates; this module passes data and machine codes only.
"""

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import Settings
from app.paths import Paths

APP_DIR = Path(__file__).parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"
ISTANBUL = ZoneInfo("Europe/Istanbul")


class PageRenderer:
    ERROR_TEMPLATES: Mapping[int, str] = {
        404: "errors/404.html",
        500: "errors/500.html",
        503: "errors/503.html",
    }
    CLIENT_ERROR_TEMPLATE = "errors/4xx.html"

    def __init__(self, settings: Settings) -> None:
        self._public_base = settings.public_base
        self.templates = Jinja2Templates(directory=TEMPLATES_DIR)
        env = self.templates.env
        env.globals["paths"] = Paths
        env.globals["turnstile_site_key"] = settings.turnstile_site_key
        env.filters["local_date"] = self.local_date
        env.filters["filesize"] = self.filesize

    def page(
        self,
        request: Request,
        name: str,
        context: Mapping[str, Any] | None = None,
        *,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> HTMLResponse:
        data = {"canonical": self.canonical(request.url.path), **(context or {})}
        return self.templates.TemplateResponse(
            request, name, data, status_code=status, headers=dict(headers or {})
        )

    def error(
        self, request: Request, status: int, headers: Mapping[str, str] | None = None
    ) -> HTMLResponse:
        template = self.ERROR_TEMPLATES.get(status)
        if template is None:
            template = self.CLIENT_ERROR_TEMPLATE if 400 <= status < 500 else "errors/500.html"
        return self.page(request, template, {"status": status}, status=status, headers=headers)

    def canonical(self, path: str) -> str:
        return f"{self._public_base}{path}"

    @staticmethod
    def local_date(value: datetime | None) -> str:
        if value is None:
            return ""
        return value.astimezone(ISTANBUL).strftime("%d.%m.%Y")

    @staticmethod
    def filesize(size: int) -> str:
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        if size >= 1024:
            return f"{size / 1024:.0f} KB"
        return f"{size} B"
