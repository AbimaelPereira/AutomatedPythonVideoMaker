"""TTS: narração + palavras com tempo. Serviço puro (spec + storage + destino -> `{key, ...meta}`)."""

import json

from app.core.storage import LocalStorage
from app.generators import cache, common, media_probe, narration_fx, timestamps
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


def _synth_cached(text: str, cfg: dict, storage: LocalStorage, cache_dir: str | None):
    """`_synth` com cache em `<cache_dir>/tts/<sha>.{ext,json}` (sha = provedor + cfg inteira + texto).
    `local_file` não entra (é o arquivo do próprio usuário). Sem `cache_dir`: sem cache."""
    if cache_dir is None or cfg["provider"] == "local_file":
        return _synth(text, cfg, storage)
    base = f"{cache_dir}/tts/{cache.digest({'cfg': cfg, 'text': text})}"
    meta = cache.load_json(storage.local_path(f"{base}.json"))
    if meta is not None and storage.exists(f"{base}.{meta['ext']}"):
        return storage.get(f"{base}.{meta['ext']}"), meta["ext"], meta["native"], meta["dur"]
    audio, ext, native, dur = _synth(text, cfg, storage)
    storage.put(f"{base}.{ext}", audio)  # áudio antes do json: o json é o marcador de entrada completa
    cache.write_atomic(storage.local_path(f"{base}.json"),
                       json.dumps({"ext": ext, "native": native, "dur": dur}, ensure_ascii=False).encode())
    return audio, ext, native, dur


def narrate(text: str, cfg: dict, storage: LocalStorage, scene_dir: str, fx: dict | None = None,
            cache_dir: str | None = None) -> dict:
    """Grava a narração em `scene_dir` (palavras só no retorno, sem arquivo de timestamps).

    Sem `fx` ativo: `narration.<ext>`. Com `fx` (silence_removal/voice_fx): `narration.raw.<ext>` (saída
    crua; `local_file` não copia) e `narration.wav` (final). `fx` = `settings.narration_fx` mesclado.
    `cache_dir` (ex.: `contents/<uid>/_cache`): cache de síntese e de Whisper só dentro dele.

    Devolve `{audio_key, timestamps_source, words, duration_ms, raw_audio_key, postprocess}`.
    """
    fxc = narration_fx.resolve(fx)
    audio, ext, native, dur = _synth_cached(text, cfg, storage, cache_dir)
    provider = cfg["provider"]
    raw_key = postprocess = None
    if not narration_fx.is_active(fxc):
        audio_key = storage.put(f"{scene_dir}/narration.{ext}", audio)
        if dur is None:
            dur = media_probe.duration_ms(storage.local_path(audio_key))
    else:
        if provider == "local_file":
            raw_key = cfg["audio_file"]  # o original do usuário; nunca sobrescrito
        else:
            raw_key = storage.put(f"{scene_dir}/narration.raw.{ext}", audio)
        raw_path = storage.local_path(raw_key)
        if dur is None:
            dur = media_probe.duration_ms(raw_path)
        data, final, kept = narration_fx.process(raw_path, dur, fxc, common.is_fake(), src_bytes=audio)
        audio_key = storage.put(f"{scene_dir}/narration.wav", data)
        if native:  # sem corte: identidade, só limita à duração final (pitch pode variar alguns ms)
            native = narration_fx.remap_words(native, kept or [(0, dur, 0)], final)
        postprocess = {"silence_removed_ms": dur - final if fxc["silence"] else 0,
                       "pitch_shift": fxc["pitch"], "compressor": fxc["compressor"], "layers": fxc["layers"]}
        dur = final
    lang = (cfg.get("language_code") or "pt-BR").split("-")[0]
    words, source = timestamps.route(
        provider, native, audio_path=storage.local_path(audio_key), text=text, duration_ms=dur, language=lang,
        cache_dir=storage.local_path(f"{cache_dir}/whisper") if cache_dir else None,
    )
    return {"audio_key": audio_key, "timestamps_source": source,
            "words": words, "duration_ms": dur, "raw_audio_key": raw_key, "postprocess": postprocess}
