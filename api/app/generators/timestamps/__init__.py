"""Palavras com tempo da narração: nativas do provedor (edge/polly) ou Whisper (os demais)."""

from pathlib import Path

from app.generators import common
from app.generators.timestamps import whisper
from app.generators.timestamps.sanitize import sanitize

NATIVE_PROVIDERS = {"edge", "polly"}


def fake_words(text: str, duration_ms: int) -> list[dict]:
    toks = text.split() or ["..."]
    step = max(1, duration_ms // len(toks))
    return [{"word": w, "start_ms": i * step, "end_ms": (i + 1) * step} for i, w in enumerate(toks)]


def route(provider: str, words: list[dict] | None, *, audio_path: Path | str, text: str,
          duration_ms: int, language: str = "pt", cache_dir: Path | None = None) -> tuple[list[dict], str]:
    """`(words, source)`. Provedor com timestamps nativos usa as `words` dele (`native`);
    os demais passam pelo Whisper (`whisper`), sanitizado contra o texto. `cache_dir`: cache das palavras brutas."""
    if provider in NATIVE_PROVIDERS and words:
        return words, "native"
    if common.is_fake():
        return fake_words(text, duration_ms), "whisper"
    raw = whisper.transcribe(audio_path, language=language, cache_dir=cache_dir)
    return sanitize(raw, text, duration_ms), "whisper"
