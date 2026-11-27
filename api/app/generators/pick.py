"""Escolha determinística de arquivos dentro de uma pasta de assets (`type: directory`)."""

import hashlib
import os
import random
from pathlib import Path

from app.core.config import settings

AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}


def _files(directory_key: str, exts: set[str] | None) -> tuple[Path, list[Path]]:
    root = Path(os.path.abspath(settings.STORAGE_DIR))
    base = Path(os.path.normpath(root / directory_key))
    if not base.is_relative_to(root) or not base.is_dir():
        raise FileNotFoundError(f"pasta não encontrada: {directory_key}")
    files = sorted(
        f for f in base.rglob("*")
        if f.is_file() and not f.name.startswith(".") and (exts is None or f.suffix.lower() in exts)
    )
    if not files:
        raise FileNotFoundError(f"pasta sem arquivos utilizáveis: {directory_key}")
    return root, files


def _digest(seed: str, directory_key: str) -> int:
    return int(hashlib.sha256(f"{seed}|{directory_key}".encode()).hexdigest(), 16)


def pick_file(directory_key: str, *, seed: str, exts: set[str] | None = None) -> str:
    """Chave do arquivo escolhido. O seed fixa o resultado (mesmo seed + pasta = mesmo arquivo).
    Quem chama define o escopo no seed: `{uid}|s{position}` (cena), `{uid}|c{chapter_position}`
    (capítulo), `{uid}|content` (conteúdo todo), `...|sfx{i}`, `...|bg`, `...|el{i}`."""
    root, files = _files(directory_key, exts)
    return files[_digest(seed, directory_key) % len(files)].relative_to(root).as_posix()


def pick_playlist(directory_key: str, *, seed: str, exts: set[str] | None = None) -> list[str]:
    """Todos os arquivos da pasta em ordem embaralhada pelo seed, começando por `pick_file(seed)`."""
    root, files = _files(directory_key, exts)
    keys = [f.relative_to(root).as_posix() for f in files]
    first = keys[_digest(seed, directory_key) % len(keys)]
    rest = [k for k in keys if k != first]
    random.Random(_digest(f"{seed}|playlist", directory_key)).shuffle(rest)
    return [first, *rest]
