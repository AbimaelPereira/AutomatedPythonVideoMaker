"""Qualidade de encode (contrato seção 3.3). Fixo no studio."""

QUALITY = {
    "low": {"crf": 23, "preset": "veryfast", "fps": 30},
    "medium": {"crf": 20, "preset": "medium", "fps": 30},
    "high": {"crf": 18, "preset": "slow", "fps": 30},
}


def fps_for(quality: str) -> int:
    return QUALITY[quality]["fps"]


def encode_args(quality: str) -> list[str]:
    q = QUALITY[quality]
    return [
        "-c:v", "libx264", "-crf", str(q["crf"]), "-preset", q["preset"],
        "-pix_fmt", "yuv420p", "-profile:v", "high",
        "-g", "60", "-keyint_min", "1", "-sc_threshold", "0",
        "-video_track_timescale", "15360", "-an",
    ]


def scene_frames(duration_ms: int, fps: int) -> int:
    """N de quadros de uma cena (contrato S2): round(duration_ms * fps / 1000)."""
    return round(duration_ms * fps / 1000)
