"""Placement (anchor/width/region) dentro da área segura. Funções puras.

Semântica (api/app/contents/schemas.py l.27-31):
  anchor x: left|center|right|"70%"|px   y: top|center|bottom|"50%"|px
  width (visual): "70%" (da área segura) | px; alvo, mas nunca passa da área segura (proporção mantida)
  region (legenda): largura da faixa; anchor[0] diz onde ela começa
Percentual/px de anchor: posição do canto superior esquerdo, relativa à área segura.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


def safe_rect(width: int, height: int, top: int, bottom: int, side: int) -> Rect:
    w = max(1, width - 2 * side)
    h = max(1, height - top - bottom)
    return Rect(side, top, w, h)


def parse_size(v: Any, base: int) -> int:
    if isinstance(v, str) and v.endswith("%"):
        return max(1, int(round(base * float(v[:-1]) / 100.0)))
    return max(1, int(v))


def _axis(a: Any, start: int, length: int, size: int, names: tuple[str, str]) -> int:
    lo, hi = names
    if a == lo:
        return start
    if a == hi:
        return start + length - size
    if a == "center":
        return start + (length - size) // 2
    if isinstance(a, str) and a.endswith("%"):
        return start + int(length * float(a[:-1]) / 100.0)
    return start + int(a)


def place_element(placement: Any, native: tuple[int, int], safe: Rect) -> Rect:
    """Retorna (x, y, w, h) finais do elemento. `placement` pode ser None."""
    nw, nh = native
    anchor = ("center", "center")
    width = None
    if placement is not None:
        anchor = tuple(placement.anchor) if placement.anchor else anchor
        width = placement.width
    w = parse_size(width, safe.w) if width is not None else nw
    h = max(1, round(w * nh / nw))
    k = min(1.0, safe.w / w, safe.h / h)
    if k < 1.0:
        w, h = max(1, int(w * k)), max(1, int(h * k))
    x = _axis(anchor[0], safe.x, safe.w, w, ("left", "right"))
    y = _axis(anchor[1], safe.y, safe.h, h, ("top", "bottom"))
    return Rect(x, y, w, h)


@dataclass(frozen=True)
class SubtitleBox:
    cx: int  # centro horizontal da faixa
    left: int
    right: int
    y: int  # ponto vertical de ancoragem do bloco de texto
    an: int  # alinhamento ASS (\an): 8 topo, 5 meio, 2 base (centro horizontal)


def subtitle_box(placement: Any, safe: Rect) -> SubtitleBox:
    anchor = ("center", "bottom")
    region = None
    if placement is not None:
        anchor = tuple(placement.anchor) if placement.anchor else anchor
        region = placement.region
    rw = min(parse_size(region, safe.w), safe.w) if region is not None else safe.w
    left = _axis(anchor[0], safe.x, safe.w, rw, ("left", "right"))
    left = max(safe.x, min(left, safe.x + safe.w - rw))
    ay = anchor[1]
    if ay == "top":
        y, an = safe.y, 8
    elif ay == "bottom":
        y, an = safe.y + safe.h, 2
    elif ay == "center":
        y, an = safe.y + safe.h // 2, 5
    elif isinstance(ay, str) and ay.endswith("%"):
        y, an = safe.y + int(safe.h * float(ay[:-1]) / 100.0), 5
    else:
        y, an = safe.y + int(ay), 5
    return SubtitleBox(cx=left + rw // 2, left=left, right=left + rw, y=y, an=an)
