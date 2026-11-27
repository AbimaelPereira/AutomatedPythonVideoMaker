"""Driver de storage local. Chaves relativas a `settings.STORAGE_DIR` (trocável por R2/S3 depois)."""

from pathlib import Path

from app.core.config import settings


class LocalStorage:
    def _path(self, key: str) -> Path:
        root = settings.STORAGE_DIR.resolve()
        p = (root / key).resolve()
        if not p.is_relative_to(root):
            raise ValueError(f"chave fora do storage: {key}")
        return p

    def put(self, key: str, data: bytes) -> str:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def url(self, key: str) -> str:
        return self._path(key).as_uri()
