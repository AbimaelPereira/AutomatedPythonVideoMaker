"""Recorte de elementos de imagem por `aspect` (`W:H`) e `focus` (`center`|`face`), no prepare.

O original fica intacto. O recorte é um arquivo ao lado dele: `<dir>/<stem>.crop_<W>x<H>_<focus>.<ext>`.
Existe -> reaproveita. Não existe -> gera com ffmpeg (`crop=w:h:x:y`, sem upscale)."""

import os
import re
import subprocess
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

from app.core.storage import LocalStorage
from app.generators import face_focus, media_probe

MARK = ".crop_"
ASPECT_RE = re.compile(r"^[1-9]\d*:[1-9]\d*$")


def parse_aspect(aspect: str) -> tuple[int, int]:
    if not ASPECT_RE.match(aspect):
        raise ValueError(f"aspect inválido: {aspect}")
    aw, ah = aspect.split(":")
    return int(aw), int(ah)


def geometry(sw: int, sh: int, aw: int, ah: int, fx: float = 0.5, fy: float = 0.5) -> tuple[int, int, int, int]:
    """(w, h, x, y) do maior retângulo de proporção aw:ah dentro de sw x sh, centrado no foco (frações)."""
    a = aw / ah
    if sw / sh > a:
        h, w = sh, int(sh * a)
    else:
        w, h = sw, int(sw / a)
    w -= w % 2  # dimensões pares
    h -= h % 2
    if w < 2 or h < 2:
        raise ValueError(f"imagem pequena demais para aspect {aw}:{ah} ({sw}x{sh})")
    x = min(max(round(fx * sw - w / 2), 0), sw - w)
    y = min(max(round(fy * sh - h / 2), 0), sh - h)
    return w, h, x, y


def crop_key(key: str, aw: int, ah: int, focus: str) -> str:
    p = PurePosixPath(key)
    return p.with_name(f"{p.stem}{MARK}{aw}x{ah}_{focus}{p.suffix}").as_posix()


def ensure(storage: LocalStorage, key: str, aspect: str, focus: str = "center") -> dict[str, Any]:
    """Garante o recorte de `key` e devolve `{key, width, height}` do recorte."""
    aw, ah = parse_aspect(aspect)
    out_key = crop_key(key, aw, ah, focus)
    if storage.exists(out_key):
        pr = media_probe.probe(storage.local_path(out_key))
        return {"key": out_key, "width": pr.width, "height": pr.height}

    src = storage.local_path(key)
    if PurePosixPath(key).suffix.lower() in face_focus.VIDEO_EXT:
        raise ValueError(f"aspect só vale para imagem: {key}")
    pr = media_probe.probe(src)
    if not pr.width or not pr.height:
        raise ValueError(f"asset sem dimensões: {key}")
    fx, fy = 0.5, 0.5
    if focus == "face":
        if pt := face_focus.detect(src):
            fx, fy = pt["x"], pt["y"]
    w, h, x, y = geometry(pr.width, pr.height, aw, ah, fx, fy)

    dest = storage.local_path(out_key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.stem}.{uuid.uuid4().hex[:8]}{dest.suffix}")
    try:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"crop={w}:{h}:{x}:{y}",
             "-frames:v", "1", str(tmp)],
            check=True, capture_output=True, timeout=120,
        )
        os.replace(tmp, dest)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"key": out_key, "width": w, "height": h}
