"""Ponto de foco (rosto) de uma mídia para o crop `focus: "face"` (contrato 2026-12-07, seção 3.4).

Haar cascade do OpenCV (`haarcascade_frontalface_default.xml`). Qualquer falha ou zero rostos -> None (crop central)."""

import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from app.generators import media_probe

VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}
MIN_FACE = (40, 40)


@lru_cache(maxsize=1)
def _cascade():
    import cv2

    return cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))


def _video_frame(path: Path, out: Path) -> None:
    """Grava 1 quadro (no meio do vídeo, até 1 s) em PNG."""
    dur_ms = media_probe.probe(path).duration_ms or 0
    t = min(1.0, dur_ms / 1000 / 2)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", str(out)],
        check=True, capture_output=True, timeout=60,
    )


def _load(path: Path):
    import cv2

    if path.suffix.lower() not in VIDEO_EXT:
        return cv2.imread(str(path))
    with tempfile.TemporaryDirectory() as tmp:
        frame = Path(tmp) / "frame.png"
        _video_frame(path, frame)
        return cv2.imread(str(frame))


def detect(path: Path) -> dict | None:
    """{"x", "y"} = centro do maior rosto, fração da largura/altura da mídia; None se não achar."""
    try:
        import cv2

        img = _load(Path(path))
        if img is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = _cascade().detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=MIN_FACE)
        if len(faces) == 0:
            return None
        x, y, w, h = (int(v) for v in max(faces, key=lambda f: int(f[2]) * int(f[3])))
        H, W = gray.shape[:2]
        return {"x": round(min(max((x + w / 2) / W, 0.0), 1.0), 4),
                "y": round(min(max((y + h / 2) / H, 0.0), 1.0), 4)}
    except Exception:  # noqa: BLE001  (sem foco é o fallback, nunca erro de prepare)
        return None
