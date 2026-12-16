"""ModelScope (Z-Image-Turbo). Dimensão exata; API assíncrona (POST + poll). Sem fallback de modelo."""

import time

from app.core.config import settings
from app.generators import http

BASE_URL = "https://api-inference.modelscope.ai"
DEFAULT_MODEL = "Tongyi-MAI/Z-Image-Turbo"
POLL_INTERVAL = 5.0


def generate(spec: dict, *, sleep=time.sleep, poll_interval: float = POLL_INTERVAL) -> tuple[bytes, str, str]:
    if not settings.MODELSCOPE_TOKEN:
        raise RuntimeError("MODELSCOPE_TOKEN não configurado")
    p = spec.get("params") or {}
    model = p.get("model", DEFAULT_MODEL)
    if model in ("zimage", "z-image", ""):
        model = DEFAULT_MODEL
    body = {
        "model": model, "prompt": spec["prompt"], "size": f"{spec['width']}x{spec['height']}",
        "guidance": p.get("guidance", 1.0), "steps": p.get("steps", 9),
    }
    if p.get("seed") is not None:
        body["seed"] = p["seed"]
    if p.get("negative_prompt"):
        body["negative_prompt"] = p["negative_prompt"]
    auth = {"Authorization": f"Bearer {settings.MODELSCOPE_TOKEN}"}
    r = http.post(f"{BASE_URL}/v1/images/generations", json=body, timeout=60,
                  headers={**auth, "X-ModelScope-Async-Mode": "true"})
    task_id = r.json().get("task_id")
    if not task_id:
        raise RuntimeError(f"ModelScope sem task_id: {r.text[:200]}")
    deadline = time.monotonic() + float(p.get("timeout", 300))
    while time.monotonic() < deadline:
        sleep(poll_interval)
        s = http.get(f"{BASE_URL}/v1/tasks/{task_id}", timeout=60,
                     headers={**auth, "X-ModelScope-Task-Type": "image_generation"}).json()
        status = s.get("task_status")
        if status == "SUCCEED":
            urls = s.get("output_images") or []
            if not urls:
                raise RuntimeError(f"ModelScope SUCCEED sem imagem: {s}")
            img = http.get(urls[0], timeout=120)
            return img.content, img.headers.get("content-type", "image/png"), model
        if status == "FAILED":
            raise RuntimeError(f"ModelScope task falhou: {s}")
    raise RuntimeError(f"ModelScope timeout no task {task_id}")
