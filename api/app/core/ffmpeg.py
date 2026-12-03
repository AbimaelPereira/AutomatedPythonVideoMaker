"""ffmpeg para as imagens da API: quadro de vídeo (thumb) e conversão para JPEG (publicação)."""

import subprocess
from pathlib import Path

from app.generators import media_probe


def _run(args: list[str], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(out)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not out.is_file():
        raise RuntimeError(f"ffmpeg falhou: {r.stderr.strip()[:300] or 'nenhum quadro gerado'}")


def extract_frame(video: Path, at: float, out: Path) -> None:
    """Quadro em `at` segundos (limitado ao fim do vídeo)."""
    duration = (media_probe.probe(video).duration_ms or 0) / 1000
    t = min(max(at, 0.0), max(duration - 0.1, 0.0)) if duration else max(at, 0.0)
    _run(["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-update", "1"], out)


def to_jpeg(image: Path, out: Path, max_bytes: int | None = None) -> Path:
    """JPEG de `image`; com `max_bytes`, baixa qualidade e depois resolução até caber."""
    for scale, q in [(1, 2), (1, 5), (1, 10), (0.75, 8), (0.5, 8), (0.35, 10), (0.25, 12)]:
        vf = [] if scale == 1 else ["-vf", f"scale=trunc(iw*{scale}/2)*2:-2"]
        _run(["-i", str(image), *vf, "-frames:v", "1", "-update", "1", "-q:v", str(q)], out)
        if max_bytes is None or out.stat().st_size <= max_bytes:
            return out
    raise RuntimeError(f"imagem não coube em {max_bytes} bytes: {image.name}")
