"""Imagem por IA. `spec = {provider, prompt, width, height, params}` -> `{key, width, height}`."""

from app.core.storage import LocalStorage
from app.generators import common, media_probe
from app.generators.ai_image import gemini, modelscope, pollinations

PROVIDERS = {"pollinations": pollinations.generate, "gemini": gemini.generate, "modelscope": modelscope.generate}
DEFAULT_PROVIDER = "pollinations"


def generate(spec: dict, storage: LocalStorage, dest_stem: str) -> dict:
    provider = spec.get("provider") or DEFAULT_PROVIDER
    if provider not in PROVIDERS:
        raise ValueError(f"provedor de imagem IA desconhecido: {provider}")
    if common.is_fake():
        data, ct = common.tiny_png(), "image/png"
    else:
        data, ct = PROVIDERS[provider](spec)
    key = storage.put(f"{dest_stem}.{common.sniff_ext(data, ct)}", data)
    w, h = spec["width"], spec["height"]
    if not common.is_fake():
        pr = media_probe.probe(storage.local_path(key))  # o provedor pode arredondar (ex.: múltiplos de 32)
        w, h = pr.width or w, pr.height or h
    return {"key": key, "width": w, "height": h}
