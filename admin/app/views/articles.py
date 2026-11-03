"""Articles: list with search and paging, the editor (create / edit), document import, delete.

Files are uploaded first (POST /files), server side in the form handler; the article JSON then
carries the returned ids (`cover_file_id`, `audio_file_id`, `documents[]`).
"""

from dataclasses import dataclass, field
from typing import Any

from flask import Blueprint, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError, BackendClient, Json
from app.views.common import (
    PAGE_SIZE,
    FormReader,
    as_upload,
    backend,
    flash_error,
    flash_notice,
    page_offset,
)

blueprint = Blueprint("articles", __name__, url_prefix="/articles")

STATUSES = ("draft", "published")


@dataclass
class ArticleFormData:
    """What the editor shows: an article from the backend, or what was just submitted."""

    title: str = ""
    slug: str = ""
    summary: str = ""
    seo_title: str = ""
    seo_description: str = ""
    status: str = "draft"
    category: str = ""
    body_html: str = ""
    tags: list[str] = field(default_factory=list)
    # Author slugs in their order on the article.
    authors: list[str] = field(default_factory=list)

    @classmethod
    def from_article(cls, article: Json) -> ArticleFormData:
        category = article.get("category") or {}
        return cls(
            title=article.get("title", ""),
            slug=article.get("slug", ""),
            summary=article.get("summary", ""),
            seo_title=article.get("seo_title", ""),
            seo_description=article.get("seo_description", ""),
            status=article.get("status", "draft"),
            category=category.get("slug", ""),
            body_html=article.get("body_html", ""),
            tags=[t["slug"] for t in article.get("tags", [])],
            authors=[a["slug"] for a in article.get("authors", [])],
        )

    @classmethod
    def from_form(cls, form: FormReader) -> ArticleFormData:
        status = form.text("status")
        return cls(
            title=form.text("title"),
            slug=form.text("slug"),
            summary=form.text("summary"),
            seo_title=form.text("seo_title"),
            seo_description=form.text("seo_description"),
            status=status if status in STATUSES else "draft",
            category=form.text("category"),
            body_html=request.form.get("body_html", ""),
            tags=[t for t in form.values("tags") if t],
            authors=_ordered_authors(form),
        )

    def payload(self) -> Json:
        return {
            "title": self.title,
            "slug": self.slug or None,
            "summary": self.summary,
            "seo_title": self.seo_title,
            "seo_description": self.seo_description,
            "status": self.status,
            "category": self.category or None,
            "body_html": self.body_html,
            "tags": self.tags,
            "authors": self.authors,
        }

    def author_position(self, slug: str) -> int | str:
        return self.authors.index(slug) + 1 if slug in self.authors else ""


def _ordered_authors(form: FormReader) -> list[str]:
    """Checked authors, ordered by their position inputs (then by the order on the page)."""
    chosen = [slug for slug in form.values("authors") if slug]
    ranked = [(form.number(f"author_position_{s}", 1000), i, s) for i, s in enumerate(chosen)]
    return [slug for _, _, slug in sorted(ranked)]


class ArticleFiles:
    """Uploads the files chosen on the editor and says which ids the article must link."""

    def __init__(self, client: BackendClient, form: FormReader) -> None:
        self._client = client
        self._form = form

    def _upload(self, kind: str, name: str) -> str | None:
        upload = self._form.upload(name)
        if upload is None:
            return None
        return str(self._client.files.upload(kind, upload)["id"])

    def changes(self) -> Json:
        """File fields for the article JSON. A key left out means "unchanged" (PATCH)."""
        changes: Json = {}
        for kind, name in (("image", "cover"), ("audio", "audio")):
            new_id = self._upload(kind, name)
            if new_id is not None:
                changes[f"{name}_file_id"] = new_id
            elif self._form.flag(f"remove_{name}"):
                changes[f"{name}_file_id"] = None
        changes["documents"] = self._documents()
        return changes

    def _documents(self) -> list[Json]:
        removed = set(self._form.values("doc_remove"))
        ids = self._form.values("doc_file_id")
        titles = self._form.values("doc_title")
        positions = self._form.values("doc_position")
        kept: list[tuple[int, int, Json]] = []
        for index, file_id in enumerate(ids):
            if not file_id or file_id in removed:
                continue
            title = titles[index] if index < len(titles) else ""
            try:
                position = int(positions[index]) if index < len(positions) else index
            except ValueError:
                position = index
            kept.append((position, index, {"file_id": file_id, "title": title}))
        documents = [doc for _, _, doc in sorted(kept, key=lambda row: (row[0], row[1]))]
        new_titles = self._form.values("new_doc_title")
        for index, upload in enumerate(self._form.uploads("new_doc_file")):
            if upload is None:
                continue
            stored = self._client.files.upload("document", upload)
            title = new_titles[index] if index < len(new_titles) else ""
            documents.append({"file_id": str(stored["id"]), "title": title})
        return documents


def _choices(client: BackendClient) -> dict[str, Any]:
    return {
        "categories": client.categories.list(),
        "all_tags": client.tags.list(),
        "all_authors": client.authors.list(),
    }


def _editor(
    data: ArticleFormData, article: Json | None, error: str | None = None, status: int = 200
) -> tuple[str, int]:
    page = render_template(
        "articles/form.html",
        data=data,
        article=article,
        error=error,
        statuses=STATUSES,
        new_document_rows=3,
        **_choices(backend()),
    )
    return page, status


@blueprint.get("")
def index() -> str:
    search = request.args.get("search", "").strip()[:100]
    status = request.args.get("status", "")
    status = status if status in STATUSES else ""
    page = backend().articles.list(
        search=search, status=status, limit=PAGE_SIZE, offset=page_offset()
    )
    return render_template(
        "articles/list.html", page=page, search=search, status=status, statuses=STATUSES
    )


@blueprint.get("/new")
def new() -> tuple[str, int]:
    return _editor(ArticleFormData(), None)


@blueprint.post("/new")
def create() -> tuple[str, int] | Response:
    form = FormReader()
    data = ArticleFormData.from_form(form)
    client = backend()
    try:
        body = data.payload() | ArticleFiles(client, form).changes()
        created = client.articles.create(body)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        return _editor(data, None, exc.code, 422)
    flash_notice("saved")
    return redirect(url_for("articles.edit", slug=created["slug"]))


@blueprint.get("/<slug>/edit")
def edit(slug: str) -> tuple[str, int]:
    article = backend().articles.get(slug)
    return _editor(ArticleFormData.from_article(article), article)


@blueprint.post("/<slug>/edit")
def update(slug: str) -> tuple[str, int] | Response:
    form = FormReader()
    data = ArticleFormData.from_form(form)
    client = backend()
    try:
        changes = data.payload()
        if changes["slug"] is None:
            del changes["slug"]  # an emptied slug field keeps the current slug
        changes |= ArticleFiles(client, form).changes()
        updated = client.articles.update(slug, changes)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        return _editor(data, client.articles.get(slug), exc.code, 422)
    flash_notice("saved")
    return redirect(url_for("articles.edit", slug=updated["slug"]))


@blueprint.post("/<slug>/delete")
def delete(slug: str) -> Response:
    try:
        backend().articles.delete(slug)
    except ApiError as exc:
        if not exc.shows_on_form:
            raise
        flash_error(exc.code)
        return redirect(url_for("articles.edit", slug=slug))
    flash_notice("deleted")
    return redirect(url_for("articles.index"))


@blueprint.post("/import-document")
def import_document() -> tuple[dict[str, str], int]:
    """DOCX/PDF -> {title, html} for the editor's script (nothing is stored)."""
    upload = as_upload(request.files.get("file"))
    if upload is None:
        return {"code": "file_empty"}, 400
    try:
        result = backend().articles.import_document(upload)
    except ApiError as exc:
        return {"code": exc.code}, exc.status
    return {"title": str(result.get("title", "")), "html": str(result.get("html", ""))}, 200
