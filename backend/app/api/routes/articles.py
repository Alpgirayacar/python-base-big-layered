"""/api/v1/articles: list, detail, create, update, delete, document import, view counter.

The public site (X-Api-Key) only ever sees published articles: the service filters for it, so a
draft cannot leak through a forgotten query parameter.
"""

from typing import Annotated

from fastapi import APIRouter, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.deps import CurrentCaller, Services
from app.api.presenters import Presenter
from app.api.schemas.common import PageOut
from app.api.schemas.content import (
    ArticleDetail,
    ArticleIn,
    ArticleItem,
    ArticleUpdate,
    ArticleViewIn,
    ArticleViewOut,
    ImportedDocumentOut,
)
from app.api.uploads import read_limited
from app.core.pagination import MAX_LIMIT, PageRequest
from app.service.articles import ArticleInput, ArticleQuery
from app.service.auth import Caller
from app.service.documents import MAX_BYTES as IMPORT_MAX_BYTES
from app.service.files.service import AttachmentInput

router = APIRouter(prefix="/articles", tags=["articles"])


def _published_only(caller: Caller) -> bool:
    return not caller.is_person


@router.get("", response_model=PageOut[ArticleItem])
def list_articles(
    services: Services,
    caller: CurrentCaller,
    status: Annotated[str | None, Query(pattern="^(draft|published)$")] = None,
    category: Annotated[str | None, Query(max_length=200)] = None,
    tag: Annotated[str | None, Query(max_length=200)] = None,
    author: Annotated[str | None, Query(max_length=200)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    sort: Annotated[str, Query(pattern="^(published|created|views|title)$")] = "published",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageOut[ArticleItem]:
    query = ArticleQuery(status, category, tag, author, search, sort)  # type: ignore[arg-type]
    page = services.articles.search(query, PageRequest(limit, offset), _published_only(caller))
    present = Presenter(services)
    return PageOut[ArticleItem](
        items=[present.article_item(a) for a in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/import-document", response_model=ImportedDocumentOut)
async def import_document(
    file: UploadFile, services: Services, _: CurrentCaller
) -> ImportedDocumentOut:
    """DOCX or PDF -> {title, html} for the editor. Nothing is stored."""
    data = await read_limited(file, IMPORT_MAX_BYTES)
    imported = await run_in_threadpool(services.documents.convert, data)
    return ImportedDocumentOut(title=imported.title, html=imported.html)


@router.get("/{slug}", response_model=ArticleDetail)
def get_article(slug: str, services: Services, caller: CurrentCaller) -> ArticleDetail:
    article = services.articles.get(slug, _published_only(caller))
    return Presenter(services).article_detail(article)


@router.post("", response_model=ArticleDetail, status_code=201)
def create_article(body: ArticleIn, services: Services, _: CurrentCaller) -> ArticleDetail:
    fields = body.model_dump(exclude={"documents"})
    documents = [AttachmentInput(**d.model_dump()) for d in body.documents]
    article = services.articles.create(ArticleInput(**fields, documents=documents))
    return Presenter(services).article_detail(article)


@router.patch("/{slug}", response_model=ArticleDetail)
def update_article(
    slug: str, body: ArticleUpdate, services: Services, _: CurrentCaller
) -> ArticleDetail:
    article = services.articles.update(slug, body.model_dump(exclude_unset=True))
    return Presenter(services).article_detail(article)


@router.delete("/{slug}", status_code=204)
def delete_article(slug: str, services: Services, _: CurrentCaller) -> None:
    services.articles.delete(slug)


@router.post("/{slug}/views", response_model=ArticleViewOut)
def count_view(
    slug: str, body: ArticleViewIn, services: Services, _: CurrentCaller
) -> ArticleViewOut:
    counted, views = services.articles.count_view(slug, body.visitor_hash)
    return ArticleViewOut(counted=counted, view_count=views)
