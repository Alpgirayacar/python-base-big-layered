"""/api/v1/categories, /tags, /authors."""

from fastapi import APIRouter

from app.api.deps import CurrentCaller, Services
from app.api.presenters import Presenter
from app.api.schemas.content import (
    AuthorIn,
    AuthorOut,
    AuthorUpdate,
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    TagIn,
    TagOut,
    TagUpdate,
)

router = APIRouter()


@router.get("/categories", response_model=list[CategoryOut], tags=["categories"])
def list_categories(services: Services, _: CurrentCaller) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in services.categories.list_all()]


@router.get("/categories/{slug}", response_model=CategoryOut, tags=["categories"])
def get_category(slug: str, services: Services, _: CurrentCaller) -> CategoryOut:
    return CategoryOut.model_validate(services.categories.get(slug))


@router.post("/categories", response_model=CategoryOut, status_code=201, tags=["categories"])
def create_category(body: CategoryIn, services: Services, _: CurrentCaller) -> CategoryOut:
    return CategoryOut.model_validate(services.categories.create(body.model_dump()))


@router.patch("/categories/{slug}", response_model=CategoryOut, tags=["categories"])
def update_category(
    slug: str, body: CategoryUpdate, services: Services, _: CurrentCaller
) -> CategoryOut:
    changes = body.model_dump(exclude_unset=True)
    return CategoryOut.model_validate(services.categories.update(slug, changes))


@router.delete("/categories/{slug}", status_code=204, tags=["categories"])
def delete_category(slug: str, services: Services, _: CurrentCaller) -> None:
    services.categories.delete(slug)


@router.get("/tags", response_model=list[TagOut], tags=["tags"])
def list_tags(services: Services, _: CurrentCaller) -> list[TagOut]:
    return [TagOut.model_validate(t) for t in services.tags.list_all()]


@router.get("/tags/{slug}", response_model=TagOut, tags=["tags"])
def get_tag(slug: str, services: Services, _: CurrentCaller) -> TagOut:
    return TagOut.model_validate(services.tags.get(slug))


@router.post("/tags", response_model=TagOut, status_code=201, tags=["tags"])
def create_tag(body: TagIn, services: Services, _: CurrentCaller) -> TagOut:
    return TagOut.model_validate(services.tags.create(body.model_dump()))


@router.patch("/tags/{slug}", response_model=TagOut, tags=["tags"])
def update_tag(slug: str, body: TagUpdate, services: Services, _: CurrentCaller) -> TagOut:
    return TagOut.model_validate(services.tags.update(slug, body.model_dump(exclude_unset=True)))


@router.delete("/tags/{slug}", status_code=204, tags=["tags"])
def delete_tag(slug: str, services: Services, _: CurrentCaller) -> None:
    services.tags.delete(slug)


@router.get("/authors", response_model=list[AuthorOut], tags=["authors"])
def list_authors(services: Services, _: CurrentCaller) -> list[AuthorOut]:
    present = Presenter(services)
    return [present.author(a) for a in services.authors.list_all()]


@router.get("/authors/{slug}", response_model=AuthorOut, tags=["authors"])
def get_author(slug: str, services: Services, _: CurrentCaller) -> AuthorOut:
    return Presenter(services).author(services.authors.get(slug))


@router.post("/authors", response_model=AuthorOut, status_code=201, tags=["authors"])
def create_author(body: AuthorIn, services: Services, _: CurrentCaller) -> AuthorOut:
    return Presenter(services).author(services.authors.create(body.model_dump()))


@router.patch("/authors/{slug}", response_model=AuthorOut, tags=["authors"])
def update_author(slug: str, body: AuthorUpdate, services: Services, _: CurrentCaller) -> AuthorOut:
    changes = body.model_dump(exclude_unset=True)
    return Presenter(services).author(services.authors.update(slug, changes))


@router.delete("/authors/{slug}", status_code=204, tags=["authors"])
def delete_author(slug: str, services: Services, _: CurrentCaller) -> None:
    services.authors.delete(slug)
