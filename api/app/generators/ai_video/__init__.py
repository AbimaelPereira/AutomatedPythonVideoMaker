"""Vídeo por IA. `spec = {provider, prompt, width, height, params}` -> `{key, width, height, duration_ms, model}`.

Serviço isolado, pronto para um futuro `POST /generators/ai-video`. `model` = modelo que respondeu.
"""

from app.core.storage import LocalStorage
from app.generators import common, media_probe
from app.generators.ai_video import gemini, pollinations

PROVIDERS = {"pollinations": pollinations.generate, "gemini": gemini.generate}
DEFAULT_MODELS = {"pollinations": pollinations.DEFAULT_MODEL, "gemini": gemini.VIDEO_MODEL}
DEFAULT_PROVIDER = "pollinations"
FAKE_DURATION_MS = 4000


def default_model(provider: str | None) -> str:
    return DEFAULT_MODELS[provider or DEFAULT_PROVIDER]


def generate(spec: dict, storage: LocalStorage, dest_stem: str) -> dict:
    provider = spec.get("provider") or DEFAULT_PROVIDER
    if provider not in PROVIDERS:
        raise ValueError(f"provedor de vídeo IA desconhecido: {provider}")
    if common.is_fake():
        key = storage.put(f"{dest_stem}.mp4", f"FAKE-MP4 {provider} {spec['prompt']}".encode())
        return {"key": key, "width": spec["width"], "height": spec["height"], "duration_ms": FAKE_DURATION_MS,
                "model": default_model(provider)}
    data, ct, model = PROVIDERS[provider](spec)
    key = storage.put(f"{dest_stem}.{common.sniff_ext(data, ct)}", data)
    pr = media_probe.probe(storage.local_path(key))
    return {"key": key, "width": pr.width or spec["width"], "height": pr.height or spec["height"],
            "duration_ms": pr.duration_ms or 0, "model": model}
