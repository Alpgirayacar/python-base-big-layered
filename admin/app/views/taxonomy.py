"""Categories, tags and authors: one shape (list, create, edit, delete by slug), one class."""

from typing import Any

from flask import Blueprint, redirect, render_template, url_for
from werkzeug.wrappers import Response

from app.backend import ApiError, BackendClient, Json, TaxonomyApi
from app.views.common import FormReader, backend, flash_error, flash_notice


class TaxonomyArea:
    """The pages of one collection. Subclasses say which fields the form has."""

    name: str  # blueprint name, URL prefix and template folder

    def __init__(self) -> None:
        self.blueprint = Blueprint(self.name, __name__, url_prefix=f"/{self.name}")
        bp = self.blueprint
        bp.add_url_rule("", "index", self.index, methods=["GET"])
        bp.add_url_rule("/new", "new", self.new, methods=["GET"])
        bp.add_url_rule("/new", "create", self.create, methods=["POST"])
        bp.add_url_rule("/<slug>/edit", "edit", self.edit, methods=["GET"])
        bp.add_url_rule("/<slug>/edit", "update", self.update, methods=["POST"])
        bp.add_url_rule("/<slug>/delete", "delete", self.delete, methods=["POST"])

    # --- what subclasses define ----------------------------------------------------------

    def api(self, client: BackendClient) -> TaxonomyApi:
        raise NotImplementedError

    def read_form(self, form: FormReader, client: BackendClient, creating: bool) -> Json:
        raise NotImplementedError

    def context(self, client: BackendClient) -> dict[str, Any]:
        return {}

    # --- the pages -------------------------------------------------------------------

    def _form_page(
        self, item: Json | None, values: Json, error: str | None = None, status: int = 200
    ) -> tuple[str, int]:
        client = backend()
        page = render_template(
            f"{self.name}/form.html",
            item=item,
            values=values,
            error=error,
            **self.context(client),
        )
        return page, status

    def index(self) -> str:
        client = backend()
        return render_template(
            f"{self.name}/list.html", items=self.api(client).list(), **self.context(client)
        )

    def new(self) -> tuple[str, int]:
        return self._form_page(None, {})

    def create(self) -> tuple[str, int] | Response:
        form = FormReader()
        client = backend()
        try:
            self.api(client).create(self.read_form(form, client, creating=True))
        except ApiError as exc:
            if not exc.shows_on_form:
                raise
            return self._form_page(None, form.as_dict(), exc.code, 422)
        flash_notice("saved")
        return redirect(url_for(f"{self.name}.index"))

    def edit(self, slug: str) -> tuple[str, int]:
        item = self.api(backend()).get(slug)
        return self._form_page(item, item)

    def update(self, slug: str) -> tuple[str, int] | Response:
        form = FormReader()
        client = backend()
        try:
            changes = self.read_form(form, client, creating=False)
            self.api(client).update(slug, changes)
        except ApiError as exc:
            if not exc.shows_on_form:
                raise
            return self._form_page(self.api(client).get(slug), form.as_dict(), exc.code, 422)
        flash_notice("saved")
        return redirect(url_for(f"{self.name}.index"))

    def delete(self, slug: str) -> Response:
        try:
            self.api(backend()).delete(slug)
        except ApiError as exc:
            if not exc.shows_on_form:
                raise
            flash_error(exc.code)
        else:
            flash_notice("deleted")
        return redirect(url_for(f"{self.name}.index"))


def _slug(form: FormReader, creating: bool) -> Json:
    """An empty slug: generated from the name on create, unchanged on edit."""
    slug = form.optional("slug")
    return {"slug": slug} if slug or creating else {}


class CategoriesArea(TaxonomyArea):
    name = "categories"

    def api(self, client: BackendClient) -> TaxonomyApi:
        return client.categories

    def read_form(self, form: FormReader, client: BackendClient, creating: bool) -> Json:
        return {
            "name": form.text("name"),
            "description": form.text("description"),
            "parent_slug": form.optional("parent_slug"),
            "position": max(0, form.number("position")),
        } | _slug(form, creating)

    def context(self, client: BackendClient) -> dict[str, Any]:
        categories = client.categories.list()
        return {"categories": categories, "by_id": {c["id"]: c for c in categories}}


class TagsArea(TaxonomyArea):
    name = "tags"

    def api(self, client: BackendClient) -> TaxonomyApi:
        return client.tags

    def read_form(self, form: FormReader, client: BackendClient, creating: bool) -> Json:
        return {"name": form.text("name")} | _slug(form, creating)


class AuthorsArea(TaxonomyArea):
    name = "authors"

    def api(self, client: BackendClient) -> TaxonomyApi:
        return client.authors

    def read_form(self, form: FormReader, client: BackendClient, creating: bool) -> Json:
        body: Json = {
            "name": form.text("name"),
            "title": form.text("title"),
            "bio": form.text("bio"),
        } | _slug(form, creating)
        avatar = form.upload("avatar")
        if avatar is not None:
            body["avatar_file_id"] = str(client.files.upload("image", avatar)["id"])
        elif form.flag("remove_avatar") and not creating:
            body["avatar_file_id"] = None
        return body


AREAS = (CategoriesArea(), TagsArea(), AuthorsArea())
