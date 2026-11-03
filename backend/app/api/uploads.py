"""Reading an uploaded file without ever holding more than the limit in memory."""

from fastapi import UploadFile

from app.core.errors import PayloadTooLargeError

CHUNK = 1024 * 1024


async def read_limited(upload: UploadFile, max_bytes: int) -> bytes:
    parts: list[bytes] = []
    size = 0
    while chunk := await upload.read(CHUNK):
        size += len(chunk)
        if size > max_bytes:
            raise PayloadTooLargeError("file_too_large", f"at most {max_bytes // CHUNK} MB")
        parts.append(chunk)
    return b"".join(parts)
