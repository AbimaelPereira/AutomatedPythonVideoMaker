"""Chamada do Whisper/Kokoro no venv isolado (`api/.venv-whisper`) por subprocesso."""

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.generators import cache

RESULT_PREFIX = "__RESULT__"
RUNNER = Path(__file__).with_name("runner.py")


def run_runner(mode: str, params: dict[str, Any], timeout: int = 1800) -> dict[str, Any]:
    py = settings.WHISPER_PYTHON
    if not py.exists():
        raise RuntimeError(
            f"venv do Whisper não encontrado em {py}. Crie: "
            "`uv venv .venv-whisper && uv pip install --python .venv-whisper/bin/python "
            "openai-whisper 'kokoro>=0.9.4' soundfile`"
        )
    proc = subprocess.run(
        [str(py), str(RUNNER), mode, json.dumps(params, ensure_ascii=False)],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"runner {mode} falhou (rc={proc.returncode}): {proc.stderr.strip()[-600:]}")
    for line in proc.stdout.splitlines():
        if line.startswith(RESULT_PREFIX):
            return json.loads(line[len(RESULT_PREFIX):])
    raise RuntimeError(f"runner {mode} sem resultado: {proc.stdout[-300:]} {proc.stderr[-300:]}")


def transcribe(audio_path: Path | str, *, language: str = "pt", cache_dir: Path | None = None) -> list[dict]:
    """Palavras com tempo (bruto, sem sanitizar). `cache_dir`: `<sha>.json` com as palavras, chave =
    sha256 do áudio + modelo + idioma (mesmo áudio no mesmo conteúdo não roda o Whisper de novo)."""
    key = None
    if cache_dir is not None:
        audio_sha = hashlib.sha256(Path(audio_path).read_bytes()).hexdigest()
        key = cache.digest({"audio": audio_sha, "model": settings.WHISPER_MODEL, "language": language})
        hit = cache.load_json(cache_dir / f"{key}.json")
        if hit is not None:
            return hit
    out = run_runner("transcribe", {"audio": str(audio_path), "model": settings.WHISPER_MODEL, "language": language})
    words = out["words"]
    if key is not None:
        cache.write_atomic(cache_dir / f"{key}.json", json.dumps(words, ensure_ascii=False).encode("utf-8"))
    return words
