"""Kokoro (modelo local, venv isolado). Sem timestamps nativos: passa pelo Whisper."""

import subprocess
import tempfile
from pathlib import Path

from app.generators.timestamps.whisper import run_runner


def synthesize(text: str, cfg: dict) -> bytes:
    """WAV 24 kHz do runner -> MP3 (ffmpeg), igual aos outros provedores."""
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "k.wav"
        mp3 = Path(d) / "k.mp3"
        run_runner("kokoro", {"text": text, "out": str(wav), "voice": cfg["voice"],
                              "speed": cfg.get("speed") or 1.0, "lang_code": "p"})
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-q:a", "2", str(mp3)],
                       check=True, timeout=300)
        return mp3.read_bytes()
