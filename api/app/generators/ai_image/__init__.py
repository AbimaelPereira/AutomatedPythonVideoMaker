"""Imagem por IA. `spec = {provider, prompt, width, height, params}` -> `{key, width, height, model}`.

`model` = modelo que respondeu (pollinations pode cair num fallback)."""

from app.core.storage import LocalStorage
from app.generators import common, media_probe
from app.generators.ai_image import gemini, modelscope, pollinations

PROVIDERS = {"pollinations": pollinations.generate, "gemini": gemini.generate, "modelscope": modelscope.generate}
DEFAULT_MODELS = {"pollinations": pollinations.DEFAULT_MODEL, "gemini": gemini.IMAGE_MODEL,
                  "modelscope": modelscope.DEFAULT_MODEL}
DEFAULT_PROVIDER = "pollinations"


def default_model(provider: str | None) -> str:
    return DEFAULT_MODELS[provider or DEFAULT_PROVIDER]


def generate(spec: dict, storage: LocalStorage, dest_stem: str) -> dict:
    provider = spec.get("provider") or DEFAULT_PROVIDER
    if provider not in PROVIDERS:
        raise ValueError(f"provedor de imagem IA desconhecido: {provider}")
    if common.is_fake():
        data, ct, model = common.tiny_png(), "image/png", default_model(provider)
    else:
        data, ct, model = PROVIDERS[provider](spec)
    key = storage.put(f"{dest_stem}.{common.sniff_ext(data, ct)}", data)
    w, h = spec["width"], spec["height"]
    if not common.is_fake():
        pr = media_probe.probe(storage.local_path(key))  # o provedor pode arredondar (ex.: múltiplos de 32)
        w, h = pr.width or w, pr.height or h
    return {"key": key, "width": w, "height": h, "model": model}
