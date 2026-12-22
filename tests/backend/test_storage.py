"""File storage of the uploaded sources (WBS-4.3, sources.md section 4)."""

import asyncio
import re

import pytest
from google.api_core.exceptions import NotFound, ServiceUnavailable

from app.services.storage import (
    GcsStorage,
    LocalStorage,
    StorageError,
    get_storage,
    new_source_key,
)


def run(coroutine):
    return asyncio.run(coroutine)


def test_local_write_and_read(tmp_path):
    storage = LocalStorage(tmp_path)
    run(storage.write("sources/a.pdf", b"%PDF-1.7"))
    assert run(storage.read("sources/a.pdf")) == b"%PDF-1.7"


def test_local_read_of_missing_file(tmp_path):
    with pytest.raises(StorageError):
        run(LocalStorage(tmp_path).read("sources/none.pdf"))


def test_local_delete(tmp_path):
    storage = LocalStorage(tmp_path)
    run(storage.write("sources/a.pdf", b"x"))
    run(storage.delete("sources/a.pdf"))
    with pytest.raises(StorageError):
        run(storage.read("sources/a.pdf"))


def test_local_delete_of_missing_file_is_no_error(tmp_path):
    run(LocalStorage(tmp_path).delete("sources/none.pdf"))


@pytest.mark.parametrize("key", ["../x.pdf", "sources/../../x.pdf", "/etc/passwd", "C:/x.pdf"])
def test_local_refuses_keys_outside_the_folder(tmp_path, key):
    with pytest.raises(ValueError):
        run(LocalStorage(tmp_path).write(key, b"x"))


def test_new_source_key():
    first, second = new_source_key(), new_source_key()
    assert re.fullmatch(r"sources/[0-9a-f-]{36}\.pdf", first)
    assert first != second
    assert re.fullmatch(r"sources/[0-9a-f-]{36}\.pptx", new_source_key("pptx"))


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


class FakeBlob:
    def __init__(self, files, types, key: str, error: Exception | None) -> None:
        self.files, self.types, self.key, self.error = files, types, key, error

    def upload_from_string(self, data: bytes, content_type: str) -> None:
        if self.error:
            raise self.error
        self.files[self.key] = data
        self.types[self.key] = content_type

    def download_as_bytes(self) -> bytes:
        if self.error:
            raise self.error
        if self.key not in self.files:
            raise NotFound("no such object")
        return self.files[self.key]

    def delete(self) -> None:
        if self.error:
            raise self.error
        if self.files.pop(self.key, None) is None:
            raise NotFound("no such object")


class FakeClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.files: dict[str, bytes] = {}
        self.types: dict[str, str] = {}
        self.error = error
        self.bucket_names: list[str] = []

    def bucket(self, name: str):
        self.bucket_names.append(name)
        client = self

        class Bucket:
            def blob(self, key: str) -> FakeBlob:
                return FakeBlob(client.files, client.types, key, client.error)

        return Bucket()


def test_gcs_write_read_delete():
    client = FakeClient()
    storage = GcsStorage("chiron-files", client=client)
    run(storage.write("sources/a.pdf", b"data"))
    assert run(storage.read("sources/a.pdf")) == b"data"
    run(storage.delete("sources/a.pdf"))
    assert client.files == {}
    assert set(client.bucket_names) == {"chiron-files"}


def test_gcs_stores_the_content_type_of_the_format():
    """#168: a DOCX or a PPTX is not stored as a PDF."""
    client = FakeClient()
    storage = GcsStorage("b", client=client)
    for key in ("sources/a.pdf", "sources/b.docx", "sources/c.pptx"):
        run(storage.write(key, b"data"))
    assert client.types == {
        "sources/a.pdf": "application/pdf",
        "sources/b.docx": DOCX_TYPE,
        "sources/c.pptx": PPTX_TYPE,
    }


def test_gcs_delete_of_missing_file_is_no_error():
    run(GcsStorage("b", client=FakeClient()).delete("sources/none.pdf"))


def test_gcs_read_of_missing_file():
    with pytest.raises(StorageError):
        run(GcsStorage("b", client=FakeClient()).read("sources/none.pdf"))


@pytest.mark.parametrize("operation", ["write", "read", "delete"])
def test_gcs_service_error_is_a_storage_error(operation):
    storage = GcsStorage("b", client=FakeClient(ServiceUnavailable("down")))
    call = {
        "write": lambda: storage.write("k", b"x"),
        "read": lambda: storage.read("k"),
        "delete": lambda: storage.delete("k"),
    }[operation]
    with pytest.raises(StorageError):
        run(call())


def test_get_storage_without_bucket_is_local(monkeypatch, tmp_path):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    storage = get_storage()
    assert isinstance(storage, LocalStorage)
    assert storage.root == tmp_path


def test_get_storage_with_bucket_is_gcs(monkeypatch):
    monkeypatch.setenv("GCS_BUCKET", "chiron-files")
    storage = get_storage()
    assert isinstance(storage, GcsStorage)
    assert storage.bucket_name == "chiron-files"
