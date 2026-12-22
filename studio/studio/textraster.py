"""Rasteriza `text_box` em PNG RGBA (Pillow): quebra por largura, align, padding, radius, fundo, stroke.

Medida e desenho idênticos no `frame` e no render (sem drawtext). Cache por hash dos parâmetros.
"""

import hashlib
import json
import os
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

from .ass import parse_color
from .atomic import touch, write_atomic
from .errors import InvalidInput, TextOverflow
from .layout import parse_size

LINE_GAP = 1.2  # altura da linha = font_size * LINE_GAP
MIN_SIZE = 6  # piso da redução sem `min_font_size`


class Limits(NamedTuple):
    """Limites opcionais de um elemento de texto."""

    max_lines: int | None = None
    max_height: int | None = None  # px, já resolvido
    min_font_size: int | None = None


NO_LIMITS = Limits()


def limits_of(el, safe_h: int) -> Limits:
    """Limites do elemento do resolved (campo que o tipo não tem = None)."""
    mh = getattr(el, "max_height", None)
    return Limits(getattr(el, "max_lines", None), None if mh is None else parse_size(mh, safe_h),
                  getattr(el, "min_font_size", None))


class Layout(NamedTuple):
    font: ImageFont.FreeTypeFont
    lines: list[str]
    lh: int
    w: int
    h: int  # altura da caixa (cortada no máximo quando não cabe nem no piso)
    size: int  # corpo efetivo
    needed_h: int  # altura sem o corte
    fits: bool  # sem limites informados: sempre True (comportamento antigo)
    violations: list[str]


def overflow(index: int, el_type: str, lay: Layout, lim: Limits) -> TextOverflow:
    why = []
    if "max_lines" in lay.violations:
        why.append(f"max_lines={lim.max_lines}: {len(lay.lines)} linhas")
    if "max_height" in lay.violations:
        why.append(f"max_height={lim.max_height}px: {lay.needed_h}px")
    if not why:
        why.append("precisa de fonte menor")
    floor = lim.min_font_size or MIN_SIZE
    return TextOverflow(f"elemento {index} ({el_type}): não coube com min_font_size={floor} ({'; '.join(why)})")


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            # palavra maior que a largura: quebra por caractere
            pieces = [word]
            if font.getlength(word) > max_w:
                pieces, buf = [], ""
                for ch in word:
                    if buf and font.getlength(buf + ch) > max_w:
                        pieces.append(buf)
                        buf = ch
                    else:
                        buf += ch
                pieces.append(buf)
            for i, w in enumerate(pieces):
                cand = w if not cur else f"{cur} {w}"
                if cur and (i > 0 or font.getlength(cand) > max_w):
                    lines.append(cur)
                    cur = w
                else:
                    cur = cand
        lines.append(cur)
    return lines or [""]


def _layout(text, font_path, size, max_w, max_h, padding, stroke_w, fixed_w, limits: Limits = NO_LIMITS) -> Layout:
    """Reduz o corpo da fonte até a caixa caber em (max_w, min(max_h, limits.max_height)) e em
    `limits.max_lines`, sem passar do piso (`limits.min_font_size`, senão 6)."""
    floor = limits.min_font_size or MIN_SIZE
    top_h = max_h if limits.max_height is None else min(max_h, limits.max_height)
    # com limites, quebra dentro da caixa de largura fixa; sem eles mantém o comportamento antigo (quebra por max_w)
    wrap_w = fixed_w if fixed_w and limits != NO_LIMITS else max_w
    while True:
        font = ImageFont.truetype(font_path, size)
        pad = padding + stroke_w
        lines = _wrap(text, font, max(1, wrap_w - 2 * pad))
        lh = int(round(size * LINE_GAP))
        widths = [font.getlength(ln) for ln in lines]
        w = fixed_w if fixed_w else int(min(max_w, max(widths) + 2 * pad + 1))
        h = lh * len(lines) + 2 * pad
        ok = (h <= top_h and max(widths) + 2 * pad <= w + 1
              and (limits.max_lines is None or len(lines) <= limits.max_lines))
        if ok or size <= floor:
            break
        size -= 1
    violations: list[str] = []
    if not ok and limits != NO_LIMITS:
        if limits.max_lines is not None and len(lines) > limits.max_lines:
            violations.append("max_lines")
        if limits.max_height is not None and h > limits.max_height:
            violations.append("max_height")
        if limits.min_font_size is not None or not violations:  # precisava de fonte menor que o piso
            violations.append("min_font_size")
    box_h = min(h, top_h) if size <= floor else h
    return Layout(font, lines, lh, w, box_h, size, h, not violations, violations)


def raster(
    work_dir: str, text: str, font_path: str, font_size: int, color: str, background_color: str | None,
    padding: int, radius: int, align: str, stroke_color: str | None, stroke_width: int,
    max_w: int, max_h: int, fixed_w: int | None = None, limits: Limits = NO_LIMITS,
) -> tuple[str, Layout]:
    """Grava o PNG em `work_dir` e devolve (caminho, layout); tamanho do PNG = (layout.w, layout.h)."""
    if not text.strip():
        raise InvalidInput("text_box com texto vazio")
    sw = stroke_width if stroke_color else 0
    spec = [text, font_path, os.path.getmtime(font_path), font_size, color, background_color, padding, radius,
            align, stroke_color, sw, max_w, max_h, fixed_w]
    if limits != NO_LIMITS:
        spec.append(list(limits))
    h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(work_dir, f"textbox_{h}.png")
    lay = _layout(text, font_path, font_size, max_w, max_h, padding, sw, fixed_w, limits)
    font, lines, lh, W, H = lay[:5]
    if os.path.isfile(path):
        touch(path)
        return path, lay

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if background_color:
        bg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        r = max(0, min(radius, min(W, H) // 2))
        ImageDraw.Draw(bg).rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=parse_color(background_color))
        img = bg
    d = ImageDraw.Draw(img)
    fill = parse_color(color)
    stroke = parse_color(stroke_color) if sw else None
    pad = padding + sw
    asc, desc = font.getmetrics()
    y0 = pad + (lh - (asc + desc)) / 2
    for i, ln in enumerate(lines):
        lw = font.getlength(ln)
        if align == "left":
            x = pad
        elif align == "right":
            x = W - pad - lw
        else:
            x = (W - lw) / 2
        d.text((x, y0 + i * lh), ln, font=font, fill=fill, stroke_width=sw, stroke_fill=stroke)
    write_atomic(path, lambda p: img.save(p, format="PNG"))
    return path, lay
