"""Catálogo de assets = o próprio storage. Sem tabela: a pasta `storage/assets/` é a fonte."""

from pathlib import Path

from app.assets.schemas import Asset, AssetKind
from app.core.config import settings

PREFIX = "assets"


def _root() -> Path:
    return settings.STORAGE_DIR / PREFIX


def list_assets(kind: AssetKind | None = None, q: str | None = None) -> list[Asset]:
    kinds = [kind] if kind else list(AssetKind)
    needle = q.lower() if q else None
    out: list[Asset] = []
    for k in kinds:
        base = _root() / k.value
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*")):
            if not f.is_file() or f.name.startswith(".") or ".crop_" in f.name:
                continue
            key = f.relative_to(settings.STORAGE_DIR).as_posix()
            if needle and needle not in key.lower():
                continue
            out.append(Asset(key=key, kind=k, size_bytes=f.stat().st_size))
    return out


def resolve_key(key: str) -> Path | None:
    """Caminho do asset (arquivo ou pasta) pela chave, ou None se não existe ou sai de `assets/`."""
    root = _root().resolve()
    path = (settings.STORAGE_DIR / key).resolve()
    if not path.is_relative_to(root) or path == root or not path.exists():
        return None
    return path
