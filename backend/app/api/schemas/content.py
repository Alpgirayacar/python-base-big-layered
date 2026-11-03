import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.api.schemas.common import InputModel, OutputModel

SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"
Status = Literal["draft", "published"]
FileKind = Literal["image", "audio", "document"]


class FileOut(OutputModel):
    id: uuid.UUID
    kind: str
    content_type: str
    size_bytes: int
    original_name: str
    width: int | None
    height: int | None
    duration_seconds: int | None
    url: str
    created_at: datetime


class AttachmentIn(InputModel):
    file_id: uuid.UUID
    title: str = Field(default="", max_length=150)


class AttachmentOut(OutputModel):
    title: str
    position: int
    file: FileOut


# --- taxonomy -------------------------------------------------------------------------


class CategoryIn(InputModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    description: str = Field(default="", max_length=2000)
    parent_slug: str | None = Field(default=None, max_length=200)
    position: int = Field(default=0, ge=0, le=10_000)


class CategoryUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    description: str | None = Field(default=None, max_length=2000)
    parent_slug: str | None = Field(default=None, max_length=200)
    position: int | None = Field(default=None, ge=0, le=10_000)


class CategoryOut(OutputModel):
    id: int
    name: str
    slug: str
    description: str
    parent_id: int | None
    position: int


class TagIn(InputModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)


class TagUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)


class TagOut(OutputModel):
    id: int
    name: str
    slug: str


class AuthorIn(InputModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    title: str = Field(default="", max_length=200)
    bio: str = Field(default="", max_length=5000)
    avatar_file_id: uuid.UUID | None = None


class AuthorUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    title: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=5000)
    avatar_file_id: uuid.UUID | None = None


class AuthorOut(OutputModel):
    id: int
    name: str
    slug: str
    title: str
    bio: str
    avatar: FileOut | None


# --- articles -----------------------------------------------------------------------


class ArticleIn(InputModel):
    title: str = Field(min_length=1, max_length=300)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    summary: str = Field(default="", max_length=500)
    body_html: str = Field(default="", max_length=500_000)
    seo_title: str = Field(default="", max_length=70)
    seo_description: str = Field(default="", max_length=160)
    status: Status = "draft"
    published_at: datetime | None = None
    category: str | None = Field(default=None, max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=50)
    authors: list[str] = Field(default_factory=list, max_length=20)
    cover_file_id: uuid.UUID | None = None
    audio_file_id: uuid.UUID | None = None
    documents: list[AttachmentIn] = Field(default_factory=list, max_length=50)


class ArticleUpdate(InputModel):
    """Only the fields sent are changed; send null to clear category, cover or audio."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    slug: str | None = Field(default=None, max_length=200, pattern=SLUG)
    summary: str | None = Field(default=None, max_length=500)
    body_html: str | None = Field(default=None, max_length=500_000)
    seo_title: str | None = Field(default=None, max_length=70)
    seo_description: str | None = Field(default=None, max_length=160)
    status: Status | None = None
    published_at: datetime | None = None
    category: str | None = Field(default=None, max_length=200)
    tags: list[str] | None = Field(default=None, max_length=50)
    authors: list[str] | None = Field(default=None, max_length=20)
    cover_file_id: uuid.UUID | None = None
    audio_file_id: uuid.UUID | None = None
    documents: list[AttachmentIn] | None = Field(default=None, max_length=50)


class ArticleItem(OutputModel):
    id: int
    title: str
    slug: str
    summary: str
    status: str
    published_at: datetime | None
    view_count: int
    category: CategoryOut | None
    tags: list[TagOut]
    authors: list[AuthorOut]
    cover: FileOut | None
    created_at: datetime
    updated_at: datetime


class ArticleDetail(ArticleItem):
    body_html: str
    seo_title: str
    seo_description: str
    audio: FileOut | None
    documents: list[AttachmentOut]


class ArticleViewIn(InputModel):
    # The site's salted hash of the visitor (HMAC-SHA256 hex); the raw IP never comes here.
    visitor_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ArticleViewOut(OutputModel):
    counted: bool
    view_count: int


class ImportedDocumentOut(OutputModel):
    title: str
    html: str
