"""robots.txt and sitemap.xml, both built from the public base URL (canonical addresses)."""

from xml.sax.saxutils import escape

from app.api_client import ApiClient
from app.paths import Paths


class RobotsTxt:
    def __init__(self, public_base: str) -> None:
        self._public_base = public_base

    def render(self) -> str:
        return f"User-agent: *\nAllow: /\nSitemap: {self._public_base}{Paths.SITEMAP}\n"


class SitemapBuilder:
    """Every published article, read from the API 100 at a time."""

    PAGE_SIZE = ApiClient.MAX_LIMIT
    MAX_URLS = 50_000  # the sitemap protocol's limit for one file

    def __init__(self, client: ApiClient, public_base: str) -> None:
        self._client = client
        self._public_base = public_base

    def urls(self) -> list[tuple[str, str | None]]:
        """(absolute URL, lastmod date or None) pairs."""
        entries: list[tuple[str, str | None]] = [
            (self._absolute(Paths.HOME), None),
            (self._absolute(Paths.ARTICLES), None),
        ]
        offset = 0
        while len(entries) < self.MAX_URLS:
            page = self._client.articles(limit=self.PAGE_SIZE, offset=offset)
            for item in page.items:
                changed = item.updated_at or item.published_at
                lastmod = changed.date().isoformat() if changed else None
                entries.append((self._absolute(Paths.article(item.slug)), lastmod))
            offset += self.PAGE_SIZE
            if not page.items or offset >= page.total:
                break
        return entries[: self.MAX_URLS]

    def render(self) -> str:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        ]
        for loc, lastmod in self.urls():
            lines.append("  <url>")
            lines.append(f"    <loc>{escape(loc)}</loc>")
            if lastmod:
                lines.append(f"    <lastmod>{lastmod}</lastmod>")
            lines.append("  </url>")
        lines.append("</urlset>")
        return "\n".join(lines) + "\n"

    def _absolute(self, path: str) -> str:
        return f"{self._public_base}{path}"
