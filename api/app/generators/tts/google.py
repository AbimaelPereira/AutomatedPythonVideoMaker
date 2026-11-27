"""Google Cloud TTS (REST, service account). Sem timestamps nativos: passa pelo Whisper."""

import base64

from app.core.config import settings
from app.generators import http

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def _token() -> tuple[str, str]:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    path = settings.GOOGLE_APPLICATION_CREDENTIALS
    if not path:
        raise RuntimeError("GOOGLE_APPLICATION_CREDENTIALS não configurado (Google TTS)")
    creds = service_account.Credentials.from_service_account_file(path, scopes=SCOPES)
    creds.refresh(Request())
    return creds.token, creds.project_id or ""


def build_payload(text: str, cfg: dict) -> dict:
    audio: dict = {"audioEncoding": "MP3"}
    voice = cfg["voice"]
    if "Chirp3-HD" not in voice:  # Chirp3-HD ignora rate/pitch
        if cfg.get("speaking_rate"):
            audio["speakingRate"] = cfg["speaking_rate"]
        if cfg.get("pitch") is not None:
            audio["pitch"] = cfg["pitch"]
    return {
        "input": {"text": text},
        "voice": {"languageCode": cfg.get("language_code") or "pt-BR", "name": voice},
        "audioConfig": audio,
    }


def synthesize(text: str, cfg: dict, token: str | None = None) -> bytes:
    token = token or _token()[0]
    version = "v1beta1" if "Chirp3-HD" in cfg["voice"] else "v1"
    r = http.post(
        f"https://texttospeech.googleapis.com/{version}/text:synthesize",
        json=build_payload(text, cfg),
        headers={"Authorization": f"Bearer {token}"},
    )
    content = r.json().get("audioContent")
    if not content:
        raise ValueError("Google TTS sem audioContent")
    return base64.b64decode(content)
