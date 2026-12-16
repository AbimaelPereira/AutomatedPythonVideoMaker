"""Pollinations (vídeo): mesmo endpoint `/image/`, com fallback entre modelos."""

from urllib.parse import quote

from app.core.config import settings
from app.generators import http

BASE_URL = "https://gen.pollinations.ai"
DEFAULT_MODEL = "veo"
FALLBACK_MODELS = ["veo", "seedance-2", "seedance-pro"]


def generate(spec: dict) -> tuple[bytes, str, str]:
    p = spec.get("params") or {}
    model = p.get("model", DEFAULT_MODEL)
    models = [model]
    if p.get("enable_fallback", True):
        models += [m for m in FALLBACK_MODELS if m != model]
    ratio = "9:16" if spec["height"] >= spec["width"] else "16:9"
    last: Exception | None = None
    for m in models:
        q = {
            "model": m, "width": spec["width"], "height": spec["height"],
            "duration": p.get("duration", 4), "aspectRatio": p.get("aspect_ratio", ratio),
            "enhance": str(p.get("enhance", False)).lower(),
            "negative_prompt": p.get("negative_prompt", "worst quality, blurry"),
            "safe": str(p.get("safe", False)).lower(), "audio": str(p.get("audio", False)).lower(),
        }
        if settings.POLLINATIONS_API_TOKEN:
            q["key"] = settings.POLLINATIONS_API_TOKEN
        if p.get("seed") is not None:
            q["seed"] = p["seed"]
        if p.get("image"):
            q["image"] = p["image"]
        try:
            r = http.get(f"{BASE_URL}/image/{quote(spec['prompt'], safe='')}", params=q, timeout=300)
            ct = r.headers.get("content-type", "")
            if not ct.startswith("video"):
                raise ValueError(f"resposta não é vídeo ({ct})")
            return r.content, ct, m
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"Pollinations vídeo falhou em {models}: {last}")
