"""Utilidades dos geradores: modo fake, stubs determinísticos, tipos."""

import struct
import zlib

from app.core.config import settings


def is_fake() -> bool:
    return bool(settings.FAKE_GENERATORS)


def tiny_png(color: tuple[int, int, int] = (200, 200, 200)) -> bytes:
    """PNG 1x1 válido (stub: as dimensões reportadas vêm do spec, não do arquivo)."""

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    raw = b"\x00" + bytes(color)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def sniff_ext(data: bytes, content_type: str | None = None) -> str:
    """Extensão pelo conteúdo (ou content-type)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp":
        return "mp4"
    if content_type:
        sub = content_type.split(";")[0].split("/")[-1].lower()
        return {"jpeg": "jpg", "quicktime": "mov"}.get(sub, sub or "bin")
    return "bin"
