"""Dimensões e duração de mídia via ffprobe."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Probe:
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None


def probe(path: Path | str) -> Probe:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe falhou em {path}: {out.stderr.strip()[:300]}")
    data = json.loads(out.stdout or "{}")
    p = Probe()
    for st in data.get("streams", []):
        if st.get("codec_type") == "video" and p.width is None:
            p.width, p.height = int(st["width"]), int(st["height"])
    dur = (data.get("format") or {}).get("duration")
    if dur not in (None, "N/A"):
        p.duration_ms = int(round(float(dur) * 1000))
    return p


def duration_ms(path: Path | str) -> int:
    d = probe(path).duration_ms
    if not d:
        raise RuntimeError(f"sem duração em {path}")
    return d
