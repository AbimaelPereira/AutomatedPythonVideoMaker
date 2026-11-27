"""ffprobe: tipo de mídia, duração, dimensões."""

import json
import subprocess
from dataclasses import dataclass

from .errors import FfmpegFailed


@dataclass
class Probe:
    kind: str  # "video" | "image"
    width: int
    height: int
    duration_ms: int
    fps: float
    frames: int
    codec: str


def _fraction(s: str | None) -> float:
    try:
        a, b = (s or "0/1").split("/")
        return float(a) / float(b) if float(b) else 0.0
    except ValueError:
        return 0.0


def probe(path: str, ffprobe: str = "ffprobe") -> Probe:
    cmd = [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-500:]}")
    info = json.loads(r.stdout)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if v is None:
        raise FfmpegFailed(f"sem stream de vídeo: {path}")
    fmt = info.get("format", {})
    name = fmt.get("format_name", "")
    is_image = "image2" in name or name.endswith("_pipe")
    dur = float(v.get("duration") or fmt.get("duration") or 0)
    fps = _fraction(v.get("avg_frame_rate")) or _fraction(v.get("r_frame_rate"))
    frames = int(v.get("nb_frames") or 0)
    if not frames and dur and fps:
        frames = round(dur * fps)
    return Probe(
        kind="image" if is_image else "video",
        width=int(v["width"]), height=int(v["height"]),
        duration_ms=0 if is_image else round(dur * 1000),
        fps=fps, frames=1 if is_image else frames, codec=v.get("codec_name", ""),
    )
