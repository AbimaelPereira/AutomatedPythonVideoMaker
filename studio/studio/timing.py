"""Formatação de tempo para expressões ffmpeg."""


def sec(ms: float) -> str:
    return f"{ms / 1000:.4f}".rstrip("0").rstrip(".") or "0"
