"""Amazon Polly: timestamps nativos (speech marks `word`)."""

import json

from app.core.config import settings

MIN_WORD_MS = 160
LAST_WORD_MS = 400


def _client():
    import boto3

    return boto3.client(
        "polly",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def marks_to_words(marks: list[dict]) -> list[dict]:
    """Speech marks (`time` = início) -> `{word, start_ms, end_ms}` (fim = próximo início - 1)."""
    marks = [m for m in marks if (m.get("value") or "").strip()]
    out = []
    for i, m in enumerate(marks):
        start = int(m.get("time", 0))
        end = max(int(marks[i + 1]["time"]) - 1, start + MIN_WORD_MS) if i + 1 < len(marks) else start + LAST_WORD_MS
        out.append({"word": m["value"].strip(), "start_ms": start, "end_ms": end})
    return out


def synthesize(text: str, cfg: dict, client=None) -> tuple[bytes, list[dict]]:
    polly = client or _client()
    common = dict(Text=text, TextType="text", VoiceId=cfg["voice"], LanguageCode=cfg.get("language_code", "pt-BR"))
    if cfg.get("engine"):
        common["Engine"] = cfg["engine"]
    audio = polly.synthesize_speech(OutputFormat="mp3", **common)["AudioStream"].read()
    raw = polly.synthesize_speech(OutputFormat="json", SpeechMarkTypes=["word"], **common)["AudioStream"].read()
    marks = []
    for line in raw.decode("utf-8").splitlines():
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("type") == "word":
            marks.append(obj)
    words = marks_to_words(marks)
    if not audio or not words:
        raise ValueError("Polly sem áudio/speech marks")
    return audio, words
