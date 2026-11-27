"""Narração enviada pelo usuário (`assets/narrations/...`). Sem timestamps: passa pelo Whisper."""

from app.core.storage import LocalStorage


def read(cfg: dict, storage: LocalStorage) -> tuple[bytes, str]:
    key = cfg["audio_file"]
    if not storage.exists(key):
        raise FileNotFoundError(f"audio_file não encontrado: {key}")
    ext = key.rsplit(".", 1)[-1].lower() if "." in key else "mp3"
    return storage.get(key), ext
