"""Escolha determinística de um arquivo dentro de uma pasta de assets (`type: directory`)."""

import hashlib
import os
from pathlib import Path

from app.core.config import settings

AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}


def pick_file(directory_key: str, *, seed: str, exts: set[str] | None = None) -> str:
    """Chave do arquivo escolhido. Seed (uid + position + caminho) fixa o resultado: mesmo
    conteúdo/cena escolhe sempre o mesmo arquivo; cenas diferentes variam."""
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
    idx = int(hashlib.sha256(f"{seed}|{directory_key}".encode()).hexdigest(), 16) % len(files)
    return files[idx].relative_to(root).as_posix()
