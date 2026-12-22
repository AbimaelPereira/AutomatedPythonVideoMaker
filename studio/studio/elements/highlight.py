"""Elemento `highlight` (marca-texto): retângulo de cor sólida, borda suave, revelado por `reveal_x`.

Com `text` (+ `font`/`font_size`): caixa = `ceil(getlength)` x `ascent+descent` (+2·padding), `placement.width` ignorado.
Sem `text`: largura = `placement.width` (default 40% da área segura) e altura = largura/5;
`padding` soma nos quatro lados. Raster Pillow: cor, raio, alfa com `GaussianBlur(softness)`. Se o `motion` tem
`reveal_x` > 1 (preset `highlight_wipe`, pico 1.04), o raster ganha uma faixa à direita de `(max-1)*w` com a mesma
cor, escondida quando `reveal_x` volta a 1. Rotação estática (Pillow, `expand=True`) antes do recorte; o recorte
usa a caixa nominal (`ElementOut.extra["reveal_box"]` = x, y, w, h dentro do raster).
"""

import hashlib
import json
import math
import os
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..ass import parse_color
from ..atomic import touch, write_atomic
from ..context import ElementCtx, ElementOut, hold_static, italic_extra, text_extra
from ..errors import InvalidInput
from ..layout import Rect, parse_size, place_element
from ..paths import italic_path, resolve_key
from ..timing import sec

ASPECT = 5  # largura / altura nominais


def check(el) -> None:
    return None


def _max_reveal(motion) -> float:
    tr = getattr(getattr(motion, "tracks", None), "reveal_x", None)
    if tr is None:
        return 1.0
    return max([float(k.v) for k in tr.keys if not isinstance(k.v, str)] + [1.0])


def raster(work_dir: str, color: str, w: int, h: int, radius: int, softness: float, opacity: float,
           rotation: float, margin_r: int) -> tuple[str, int, int, tuple[int, int]]:
    """PNG RGBA; devolve (caminho, W, H, (bx, by)) com (bx, by) = canto da caixa nominal no raster."""
    spec = [color, w, h, radius, softness, opacity, rotation, margin_r]
    key = hashlib.sha1(json.dumps(spec).encode()).hexdigest()[:16]
    path = os.path.join(work_dir, f"highlight_{key}.png")
    sm = int(math.ceil(3 * softness))
    cw, ch = w + margin_r + 2 * sm, h + 2 * sm
    r = max(0, min(radius, min(w, h) // 2))
    mask = Image.new("L", (cw, ch), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((sm, sm, sm + w - 1, sm + h - 1), radius=r, fill=255)
    if margin_r > 0:
        d.rectangle((sm + w, sm, sm + w + margin_r - 1, sm + h - 1), fill=255)
    if softness > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(softness))
    rc, gc, bc, ac = parse_color(color)
    a = mask.point(lambda v: int(v * opacity * ac / 255 + 0.5))
    img = Image.new("RGBA", (cw, ch), (rc, gc, bc, 0))
    img.putalpha(a)
    # centro da caixa nominal em relação ao centro do raster (rotação gira em torno do centro do raster)
    ox, oy = (sm + w / 2) - cw / 2, (sm + h / 2) - ch / 2
    if rotation:
        img = img.rotate(-rotation, resample=Image.BICUBIC, expand=True)  # horário positivo (como motion)
        t = math.radians(rotation)
        ox, oy = ox * math.cos(t) - oy * math.sin(t), ox * math.sin(t) + oy * math.cos(t)
    ncx, ncy = img.width / 2 + ox, img.height / 2 + oy
    bx, by = int(round(ncx - w / 2)), int(round(ncy - h / 2))
    if os.path.isfile(path):
        touch(path)
    else:
        write_atomic(path, lambda p: img.save(p, format="PNG"))
    return path, img.width, img.height, (bx, by)


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    pl = el.placement
    fb = False
    if getattr(el, "text", None):  # caixa medida pelo texto: largura = getlength, altura = ascent + descent
        if el.font is None or el.font_size is None:
            raise InvalidInput("highlight com text sem font/font_size (o resolved deve vir completo)")
        key, fb = italic_path(env.ctx.storage_root, el.font.key, el.italic)
        font = ImageFont.truetype(resolve_key(env.ctx.storage_root, key), el.font_size)
        asc, desc = font.getmetrics()
        w0, h0 = max(2, math.ceil(font.getlength(el.text))), max(2, asc + desc)
    else:
        w0 = parse_size(pl.width, env.safe.w) if pl is not None and pl.width is not None else round(env.safe.w * 0.4)
        h0 = max(2, round(w0 / ASPECT))
    p = el.padding
    anchor = pl.anchor if pl is not None else None
    nom = place_element(SimpleNamespace(anchor=anchor, width=None), (w0 + 2 * p, h0 + 2 * p), env.safe)
    mx = _max_reveal(getattr(el, "motion", None))
    mr = int(math.ceil((mx - 1) * nom.w)) if mx > 1 else 0
    path, W, H, (bx, by) = raster(env.ctx.work_dir, el.color, nom.w, nom.h, el.radius, el.softness, el.opacity,
                                  el.rotation, mr)
    rect = Rect(nom.x - bx, nom.y - by, W, H)
    inputs = [["-i", path]]
    chain = f"[{ec.first_input}:v]format=rgba,{hold_static(env.fps, sec(env.dur_ms))}[{ec.label}]"
    extra = {"reveal_box": (bx, by, nom.w, nom.h)}
    if getattr(el, "text", None):  # corpo fixo (não reduz): sempre cabe
        extra |= text_extra(el.font_size, 1) | italic_extra(el.italic, fb)
    return ElementOut(inputs, [chain], rect, extra)
