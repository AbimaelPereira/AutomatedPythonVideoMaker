"""Pollinations (imagem). Provedor padrão; com fallback entre modelos (desligável)."""

from urllib.parse import quote

from app.core.config import settings
from app.generators import http

BASE_URL = "https://gen.pollinations.ai"
DEFAULT_MODEL = "flux"
FALLBACK_MODELS = ["flux", "zimage", "klein", "gptimage"]


def generate(spec: dict) -> tuple[bytes, str, str]:
    """`(bytes, content_type, model_used)`. `spec.params`: model, seed, enhance, negative_prompt, safe, quality,
    transparent, enable_fallback (false = estilo fixo, sem trocar de modelo)."""
    p = spec.get("params") or {}
    model = p.get("model", DEFAULT_MODEL)
    models = [model]
    if p.get("enable_fallback", True):
        models += [m for m in FALLBACK_MODELS if m != model]
    last: Exception | None = None
    for m in models:
        q = {
            "model": m, "width": spec["width"], "height": spec["height"],
            "enhance": str(p.get("enhance", False)).lower(),
            "negative_prompt": p.get("negative_prompt", "worst quality, blurry"),
            "safe": str(p.get("safe", False)).lower(),
            "quality": p.get("quality", "medium"),
            "transparent": str(p.get("transparent", False)).lower(),
        }
        if settings.POLLINATIONS_API_TOKEN:
            q["key"] = settings.POLLINATIONS_API_TOKEN
        if p.get("seed") is not None:
            q["seed"] = p["seed"]
        try:
            r = http.get(f"{BASE_URL}/image/{quote(spec['prompt'], safe='')}", params=q, timeout=90)
            ct = r.headers.get("content-type", "")
            if not ct.startswith("image"):
                raise ValueError(f"resposta não é imagem ({ct})")
            return r.content, ct, m
        except Exception as e:  # noqa: BLE001 — tenta o próximo modelo
            last = e
    raise RuntimeError(f"Pollinations falhou em {models}: {last}")
