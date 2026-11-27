"""Rasteriza `text_box` em PNG RGBA (Pillow): quebra por largura, align, padding, radius, fundo, stroke.

Medida e desenho idênticos no `frame` e no render (sem drawtext). Cache por hash dos parâmetros.
"""

import hashlib
import json
import os

from PIL import Image, ImageDraw, ImageFont

from .ass import parse_color
from .errors import InvalidInput

LINE_GAP = 1.2  # altura da linha = font_size * LINE_GAP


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


def _layout(text, font_path, size, max_w, max_h, padding, stroke_w, fixed_w):
    """Reduz o corpo da fonte até a caixa caber em (max_w, max_h)."""
    while True:
        font = ImageFont.truetype(font_path, size)
        pad = padding + stroke_w
        lines = _wrap(text, font, max(1, max_w - 2 * pad))
        lh = int(round(size * LINE_GAP))
        widths = [font.getlength(ln) for ln in lines]
        w = fixed_w if fixed_w else int(min(max_w, max(widths) + 2 * pad + 1))
        h = lh * len(lines) + 2 * pad
        if (h <= max_h and max(widths) + 2 * pad <= w + 1) or size <= 6:
            return font, lines, lh, w, min(h, max_h) if size <= 6 else h
        size -= 1


def raster(
    work_dir: str, text: str, font_path: str, font_size: int, color: str, background_color: str | None,
    padding: int, radius: int, align: str, stroke_color: str | None, stroke_width: int,
    max_w: int, max_h: int, fixed_w: int | None = None,
) -> tuple[str, int, int]:
    """Grava o PNG em `work_dir` e devolve (caminho, largura, altura)."""
    if not text.strip():
        raise InvalidInput("text_box com texto vazio")
    sw = stroke_width if stroke_color else 0
    spec = [text, font_path, os.path.getmtime(font_path), font_size, color, background_color, padding, radius,
            align, stroke_color, sw, max_w, max_h, fixed_w]
    h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(work_dir, f"textbox_{h}.png")
    font, lines, lh, W, H = _layout(text, font_path, font_size, max_w, max_h, padding, sw, fixed_w)
    if os.path.isfile(path):
        return path, W, H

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
    img.save(path)
    return path, W, H
