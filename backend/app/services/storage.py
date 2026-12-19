"""File storage of the uploaded sources (sources.md section 4).

- Cloud Storage when `GCS_BUCKET` is set (production; the bucket comes from WBS-9.1).
- A local folder (`STORAGE_DIR`, default `./storage`) otherwise: development and tests.

A missing file on delete counts as deleted. A missing file on read is an error.
"""

import asyncio
import os
import uuid
from functools import cache, cached_property
from pathlib import Path, PurePosixPath
from typing import Any, Protocol


class StorageError(Exception):
    """The storage cannot write, read or delete a file."""


class Storage(Protocol):
    async def write(self, key: str, data: bytes) -> None: ...

    async def read(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


# The content type of each source format in Cloud Storage (FR-13, FR-14).
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def new_source_key(file_format: str = "pdf") -> str:
    """A new key for each upload. It has no name, file name or portal ID (privacy, Burak)."""
    return f"sources/{uuid.uuid4()}.{file_format}"


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        parts = PurePosixPath(key).parts
        if not parts or key.startswith("/") or ":" in key or "\\" in key or ".." in parts:
            raise ValueError(f"Not a valid storage key: {key!r}")
        return self.root.joinpath(*parts)

    async def write(self, key: str, data: bytes) -> None:
        path = self._path(key)

        def go() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        try:
            await asyncio.to_thread(go)
        except OSError as error:
            raise StorageError(str(error)) from error

    async def read(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except OSError as error:
            raise StorageError(str(error)) from error

    async def delete(self, key: str) -> None:
        path = self._path(key)
        try:
            await asyncio.to_thread(path.unlink, missing_ok=True)
        except OSError as error:
            raise StorageError(str(error)) from error


class GcsStorage:
    """The calls of `google-cloud-storage` are not async, so they run in a thread."""

    def __init__(self, bucket_name: str, client: Any = None) -> None:
        self.bucket_name = bucket_name
        self._client = client

    @cached_property
    def _bucket(self) -> Any:
        if self._client is None:
            from google.cloud import storage  # Import only when Cloud Storage is used.

            self._client = storage.Client()
        return self._client.bucket(self.bucket_name)

    async def _call(self, key: str, method: str, *args: Any, **kwargs: Any) -> Any:
        from google.api_core.exceptions import GoogleAPIError

        def go() -> Any:
            return getattr(self._bucket.blob(key), method)(*args, **kwargs)

        try:
            return await asyncio.to_thread(go)
        except GoogleAPIError as error:
            raise StorageError(str(error)) from error

    async def write(self, key: str, data: bytes) -> None:
        content_type = CONTENT_TYPES.get(key.rsplit(".", 1)[-1], "application/octet-stream")
        await self._call(key, "upload_from_string", data, content_type=content_type)

    async def read(self, key: str) -> bytes:
        return await self._call(key, "download_as_bytes")

    async def delete(self, key: str) -> None:
        from google.api_core.exceptions import NotFound

        try:
            await self._call(key, "delete")
        except StorageError as error:
            if not isinstance(error.__cause__, NotFound):
                raise


@cache
def _gcs(bucket: str) -> GcsStorage:
    # One client for each process: a client keeps its connections and credentials.
    return GcsStorage(bucket)


def get_storage() -> Storage:
    bucket = os.environ.get("GCS_BUCKET")
    if bucket:
        return _gcs(bucket)
    return LocalStorage(Path(os.environ.get("STORAGE_DIR", "storage")))
