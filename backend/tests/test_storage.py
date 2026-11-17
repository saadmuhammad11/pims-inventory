import io
from pathlib import Path

import pytest

from app.storage.base import StorageError
from app.storage.local import LocalStorage


def test_save_open_delete_roundtrip(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    storage.save("assets/2026/photo.jpg", io.BytesIO(b"jpeg-bytes"))

    assert storage.exists("assets/2026/photo.jpg")
    with storage.open("assets/2026/photo.jpg") as f:
        assert f.read() == b"jpeg-bytes"

    storage.delete("assets/2026/photo.jpg")
    assert not storage.exists("assets/2026/photo.jpg")


@pytest.mark.parametrize("key", ["../escape.jpg", "/etc/passwd", "a/../../b", ""])
def test_keys_cannot_escape_root(tmp_path: Path, key: str) -> None:
    with pytest.raises(StorageError):
        LocalStorage(tmp_path / "root").save(key, io.BytesIO(b"x"))


def test_open_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        LocalStorage(tmp_path).open("nope.jpg")
