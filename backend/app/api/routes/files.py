"""/api/v1/files: upload a file, look it up, delete an unused one.

Upload first, then link: the form sends the returned id in an entity's file field
(`cover_file_id`, `documents[]`...). Files never linked are purged after a day.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.deps import CurrentCaller, Services
from app.api.presenters import Presenter
from app.api.schemas.content import FileKind, FileOut
from app.api.uploads import read_limited

router = APIRouter(prefix="/files", tags=["files"])


@router.post("", response_model=FileOut, status_code=201)
async def upload_file(
    file: UploadFile,
    kind: Annotated[FileKind, Form()],
    services: Services,
    caller: CurrentCaller,
) -> FileOut | None:
    data = await read_limited(file, services.files.max_bytes(kind))
    stored = await run_in_threadpool(
        services.files.upload, kind, data, file.filename or "", caller.email or ""
    )
    return Presenter(services).file(stored)


@router.get("/{file_id}", response_model=FileOut)
def get_file(file_id: uuid.UUID, services: Services, _: CurrentCaller) -> FileOut | None:
    return Presenter(services).file(services.files.get(file_id))


@router.delete("/{file_id}", status_code=204)
def delete_file(file_id: uuid.UUID, services: Services, _: CurrentCaller) -> None:
    """Only a file nothing links to (409 file_in_use otherwise)."""
    services.files.delete(file_id)
