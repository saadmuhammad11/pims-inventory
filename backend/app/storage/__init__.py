from functools import lru_cache

from app.core.config import get_settings
from app.storage.base import Storage, StorageError
from app.storage.local import LocalStorage

__all__ = ["Storage", "StorageError", "get_storage"]


@lru_cache
def get_storage() -> Storage:
    """The configured storage backend. Add S3/GCS backends here."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalStorage(settings.storage_local_root)
    raise StorageError(f"Unknown storage backend: {settings.storage_backend}")
