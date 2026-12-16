"""Veo (Vertex AI) via `google-genai` + service account. Import tardio: dependência opcional."""

import time

from app.core.config import settings

VIDEO_MODEL = "veo-3.1-lite-generate-001"


def _client():
    from google import genai
    from google.oauth2 import service_account

    path = settings.GOOGLE_APPLICATION_CREDENTIALS
    if not path or not settings.GCP_PROJECT:
        raise RuntimeError("GOOGLE_APPLICATION_CREDENTIALS e GCP_PROJECT são necessários para Veo")
    creds = service_account.Credentials.from_service_account_file(
        path, scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    return genai.Client(vertexai=True, project=settings.GCP_PROJECT, location=settings.GCP_LOCATION, credentials=creds)


def generate(spec: dict, *, client=None) -> tuple[bytes, str, str]:
    from google.genai import types

    p = spec.get("params") or {}
    client = client or _client()
    ratio = p.get("aspect_ratio") or ("9:16" if spec["height"] >= spec["width"] else "16:9")
    config = types.GenerateVideosConfig(
        aspect_ratio=ratio, duration_seconds=p.get("duration", 8), resolution=p.get("resolution", "720p"),
        number_of_videos=1, negative_prompt=p.get("negative_prompt"), seed=p.get("seed"),
        **({"generate_audio": p["audio"]} if "audio" in p else {}),
    )
    op = client.models.generate_videos(model=p.get("model", VIDEO_MODEL), prompt=spec["prompt"], config=config)
    deadline = time.monotonic() + float(p.get("timeout", 600))
    while not op.done:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Veo não terminou a tempo (operação {op.name})")
        time.sleep(float(p.get("poll_interval", 10)))
        op = client.operations.get(op)
    if op.error:
        raise RuntimeError(f"Veo falhou: {op.error}")
    videos = op.response.generated_videos if op.response else None
    if not videos:
        raise RuntimeError("Veo não retornou vídeo (filtrado?)")
    video = videos[0].video
    data = video.video_bytes
    if not data and getattr(video, "uri", None):
        client.files.download(file=video)
        data = video.video_bytes
    if not data:
        raise RuntimeError("Veo sem bytes de vídeo")
    return data, "video/mp4", p.get("model", VIDEO_MODEL)
