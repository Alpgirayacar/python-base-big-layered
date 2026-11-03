"""Turns service results (entities) into API models; the only place file URLs are built."""

from typing import Any

from app.api.schemas.content import (
    ArticleDetail,
    ArticleItem,
    AttachmentOut,
    AuthorOut,
    CategoryOut,
    FileOut,
    TagOut,
)
from app.service.registry import ServiceRegistry


class Presenter:
    def __init__(self, services: ServiceRegistry) -> None:
        self._services = services

    def file(self, file: Any) -> FileOut | None:
        if file is None:
            return None
        return FileOut(
            id=file.public_id,
            kind=file.kind,
            content_type=file.content_type,
            size_bytes=file.size_bytes,
            original_name=file.original_name,
            width=file.width,
            height=file.height,
            duration_seconds=file.duration_seconds,
            url=self._services.files.url(file) or "",
            created_at=file.created_at,
        )

    def category(self, category: Any) -> CategoryOut | None:
        return CategoryOut.model_validate(category) if category is not None else None

    def tag(self, tag: Any) -> TagOut:
        return TagOut.model_validate(tag)

    def author(self, author: Any) -> AuthorOut:
        return AuthorOut(
            id=author.id,
            name=author.name,
            slug=author.slug,
            title=author.title,
            bio=author.bio,
            avatar=self.file(author.avatar),
        )

    def _article_fields(self, article: Any) -> dict[str, Any]:
        return {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "summary": article.summary,
            "status": article.status,
            "published_at": article.published_at,
            "view_count": article.view_count,
            "category": self.category(article.category),
            "tags": [self.tag(t) for t in article.tags],
            "authors": [self.author(a) for a in article.authors],
            "cover": self.file(article.cover),
            "created_at": article.created_at,
            "updated_at": article.updated_at,
        }

    def article_item(self, article: Any) -> ArticleItem:
        return ArticleItem(**self._article_fields(article))

    def article_detail(self, article: Any) -> ArticleDetail:
        documents = [
            AttachmentOut(title=a.title, position=a.position, file=self.file(a.file))
            for a in self._services.articles.documents(article)
        ]
        return ArticleDetail(
            **self._article_fields(article),
            body_html=article.body_html,
            seo_title=article.seo_title,
            seo_description=article.seo_description,
            audio=self.file(article.audio),
            documents=documents,
        )
