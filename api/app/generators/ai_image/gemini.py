"""Gemini imagem (Nano Banana, AI Studio) via REST."""

import base64

from app.core.config import settings
from app.generators import http

IMAGE_MODEL = "gemini-3.1-flash-image"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
RATIOS = {"1:1": 1, "2:3": 2 / 3, "3:2": 3 / 2, "3:4": 3 / 4, "4:3": 4 / 3, "4:5": 4 / 5, "5:4": 5 / 4,
          "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9}


def nearest_ratio(width: int, height: int) -> str:
    r = width / height
    return min(RATIOS, key=lambda k: abs(RATIOS[k] - r))


def extract_image(data: dict) -> tuple[bytes, str]:
    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"]), inline.get("mimeType") or inline.get("mime_type") or "image/png"
    raise RuntimeError(f"Gemini sem imagem na resposta: {str(data)[:300]}")


def generate(spec: dict) -> tuple[bytes, str, str]:
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY não configurada")
    p = spec.get("params") or {}
    img_cfg = {"aspectRatio": p.get("aspect_ratio") or nearest_ratio(spec["width"], spec["height"])}
    if p.get("resolution"):
        img_cfg["imageSize"] = p["resolution"]
    body = {
        "contents": [{"parts": [{"text": spec["prompt"]}]}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": img_cfg},
    }
    models = [p.get("model", IMAGE_MODEL), *(p.get("fallback_models") or [])]
    last: Exception | None = None
    for m in models:
        try:
            r = http.post(f"{BASE_URL}/{m}:generateContent", json=body, timeout=120,
                          headers={"x-goog-api-key": settings.GEMINI_API_KEY})
            data, ct = extract_image(r.json())
            return data, ct, m
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"Gemini imagem falhou em {models}: {last}")
