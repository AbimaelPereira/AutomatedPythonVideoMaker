"""Google Cloud TTS (REST, service account). Sem timestamps nativos: passa pelo Whisper."""

import base64
import re

from app.core.config import settings
from app.generators import http

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]

_WORD = re.compile(r"\w+")
_SENTENCE_START = re.compile(r"(^|[.!?]\s+)(\W*)([^\W\d_])")


def _is_caps(word: str) -> bool:
    return word.upper() == word and word.lower() != word


def normalize_caps(text: str, keep_caps: list[str] | None) -> str:
    """Chirp3-HD soletra palavras em MAIÚSCULAS: vira minúscula, exceto `keep_caps` (exato, case-sensitive).

    Depois, a primeira letra do texto e de cada frase (após `. ! ?` + espaço) vai para maiúscula.
    """
    keep = set(keep_caps or [])

    def lower_word(m: re.Match) -> str:
        w = m.group(0)
        return w if w in keep or not _is_caps(w) else w.lower()

    def capitalize(m: re.Match) -> str:
        letter = m.group(3)
        upper = letter.upper()
        return m.group(1) + m.group(2) + (upper if letter.islower() and len(upper) == 1 else letter)

    return _SENTENCE_START.sub(capitalize, _WORD.sub(lower_word, text))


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
    if "Chirp3-HD" in voice:  # caixa alta é soletrada pelo Chirp3-HD; legenda usa o texto original
        text = normalize_caps(text, cfg.get("keep_caps"))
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
