"""What the site reads from the backend, parsed and checked (unknown fields are ignored)."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class MediaFile(ApiModel):
    kind: str
    content_type: str
    size_bytes: int
    original_name: str
    width: int | None = None
    height: int | None = None
    duration_seconds: int | None = None
    url: str


class Attachment(ApiModel):
    title: str
    position: int
    file: MediaFile


class Category(ApiModel):
    name: str
    slug: str
    description: str = ""


class Tag(ApiModel):
    name: str
    slug: str


class Author(ApiModel):
    name: str
    slug: str
    title: str = ""
    bio: str = ""
    avatar: MediaFile | None = None


class ArticleItem(ApiModel):
    title: str
    slug: str
    summary: str = ""
    status: str
    published_at: datetime | None = None
    view_count: int = 0
    category: Category | None = None
    tags: list[Tag] = []
    authors: list[Author] = []
    cover: MediaFile | None = None
    updated_at: datetime | None = None


class ArticleDetail(ArticleItem):
    # Already cleaned by the backend with an allow-list HTML sanitizer.
    body_html: str = ""
    seo_title: str = ""
    seo_description: str = ""
    audio: MediaFile | None = None
    documents: list[Attachment] = []


class ArticlePage(ApiModel):
    items: list[ArticleItem]
    total: int
    limit: int
    offset: int


class Redirect(ApiModel):
    target_path: str
    status_code: int


class AnalyticsEvent(ApiModel):
    """One aggregated row for POST /api/v1/analytics/events."""

    day: date
    kind: str
    name: str
    device: str
    source: str
    count: int
    visits: int
