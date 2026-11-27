"""TTS: narração + palavras com tempo. Serviço puro (spec + storage + destino -> `{key, ...meta}`)."""

import json

from app.core.storage import LocalStorage
from app.generators import common, media_probe, timestamps
from app.generators.tts import edge, google, kokoro, local_file, polly

FAKE_WORD_MS = 350


def _synth(text: str, cfg: dict, storage: LocalStorage) -> tuple[bytes, str, list[dict] | None, int | None]:
    """`(audio, ext, words nativas|None, duration_ms|None)` (duration None = medir com ffprobe)."""
    provider = cfg["provider"]
    if provider == "local_file":
        data, ext = local_file.read(cfg, storage)
        return data, ext, None, None
    if common.is_fake():
        n = max(1, len(text.split()))
        dur = max(1000, n * FAKE_WORD_MS)
        words = timestamps.fake_words(text, dur) if provider in timestamps.NATIVE_PROVIDERS else None
        return f"FAKE-TTS {provider} {cfg.get('voice')} {text}".encode(), "mp3", words, dur
    if provider == "edge":
        audio, words = edge.synthesize(text, cfg)
        return audio, "mp3", words, None
    if provider == "polly":
        audio, words = polly.synthesize(text, cfg)
        return audio, "mp3", words, None
    if provider == "google":
        return google.synthesize(text, cfg), "mp3", None, None
    if provider == "kokoro":
        return kokoro.synthesize(text, cfg), "mp3", None, None
    raise ValueError(f"provedor de TTS desconhecido: {provider}")


def narrate(text: str, cfg: dict, storage: LocalStorage, scene_dir: str) -> dict:
    """Grava `narration.<ext>` e `timestamps.json` em `scene_dir`.

    Devolve `{audio_key, timestamps_key, timestamps_source, words, duration_ms}`.
    """
    audio, ext, native, dur = _synth(text, cfg, storage)
    audio_key = storage.put(f"{scene_dir}/narration.{ext}", audio)
    if dur is None:
        dur = media_probe.duration_ms(storage.local_path(audio_key))
    lang = (cfg.get("language_code") or "pt-BR").split("-")[0]
    words, source = timestamps.route(
        cfg["provider"], native, audio_path=storage.local_path(audio_key), text=text, duration_ms=dur, language=lang
    )
    ts_key = storage.put(
        f"{scene_dir}/timestamps.json", json.dumps(words, ensure_ascii=False, indent=1).encode()
    )
    return {"audio_key": audio_key, "timestamps_key": ts_key, "timestamps_source": source,
            "words": words, "duration_ms": dur}
