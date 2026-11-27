"""Driver de storage local. Chaves relativas a `settings.STORAGE_DIR` (trocável por R2/S3 depois)."""

import os
import shutil
import uuid
from pathlib import Path

from app.core.config import settings


class LocalStorage:
    @property
    def root(self) -> Path:
        return Path(os.path.abspath(settings.STORAGE_DIR))

    def path(self, key: str) -> Path:
        """Caminho absoluto no disco da chave (normpath, sem seguir symlink; fora da raiz -> ValueError)."""
        return self._path(key)

    def _path(self, key: str) -> Path:
        # normpath (sem seguir symlinks): `assets/` pode ser link para outra pasta
        root = self.root
        p = Path(os.path.normpath(root / key))
        if not p.is_relative_to(root) or p == root:
            raise ValueError(f"chave fora do storage: {key}")
        return p

    def put(self, key: str, data: bytes) -> str:
        """Grava de forma atômica (`.tmp` + rename): leitor nunca vê arquivo pela metade."""
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_tree(self, key: str) -> None:
        shutil.rmtree(self._path(key), ignore_errors=True)

    def find(self, stem_key: str) -> str | None:
        """Primeira chave `stem_key.<ext>` existente (ext desconhecida), ignorando `.tmp`."""
        p = self._path(stem_key)
        if not p.parent.is_dir():
            return None
        for f in sorted(p.parent.glob(f"{p.name}.*")):
            if f.is_file() and not f.name.endswith(".tmp"):
                return f.relative_to(Path(os.path.abspath(settings.STORAGE_DIR))).as_posix()
        return None

    def local_path(self, key: str) -> Path:
        """Caminho no disco (para ffprobe/ffmpeg/subprocessos). Só existe no driver local."""
        return self._path(key)

    def url(self, key: str) -> str:
        return self._path(key).as_uri()
