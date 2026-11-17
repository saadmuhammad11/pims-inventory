from typing import BinaryIO, Protocol


class StorageError(Exception):
    pass


class Storage(Protocol):
    """Where photo bytes live. Application code only ever sees opaque string
    keys (e.g. "assets/2026/11/<uuid>.jpg") - never filesystem paths or URLs -
    so the backend can be swapped for S3/GCS without touching callers."""

    def save(self, key: str, data: BinaryIO) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...
