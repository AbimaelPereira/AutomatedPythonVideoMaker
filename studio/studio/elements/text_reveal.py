"""Elemento `text_reveal`: texto que aparece por letra/palavra (fade + blur + subida).

Pillow gera UM APNG por elemento com só a janela de revelação (`ceil(stagger*(n-1) + unit_duration)` quadros),
lido como um input ffmpeg. Antes da janela o elemento é invisível (`tpad` transparente); depois segura o último
quadro (`tpad clone`). Layout/quebra de linha = `textraster._layout` (mesma regra do `text_box`, sem fundo).
Quadro f da janela: a unidade k tem progresso p = (f + 1 - k*stagger) / unit_duration (ease), então o último
quadro da janela é o texto completo.
"""

import hashlib
import json
import math
import os
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFilter

from ..ass import parse_color
from ..atomic import touch, write_atomic
from ..context import ElementCtx, ElementOut, italic_extra, text_extra
from ..errors import InvalidInput
from ..fx import easing
from ..layout import parse_size, place_element
from ..paths import italic_path, resolve_key
from ..textraster import NO_LIMITS, Layout, Limits, _layout, limits_of, overflow
from ..timing import sec

MAX_UNITS = 400
DEFAULTS = {"letter": (1.0, 4), "word": (2.0, 3)}  # (stagger_frames, unit_duration_frames)


def check(el) -> None:
    if el.ease not in easing.CATALOG:
        from ..errors import Unsupported

        raise Unsupported(f"easing={el.ease}")


def params(el) -> tuple[float, int]:
    st, ud = DEFAULTS[el.unit]
    return (st if el.stagger_frames is None else el.stagger_frames,
            ud if el.unit_duration_frames is None else el.unit_duration_frames)


def margin(el) -> int:
    """Folga (px) em volta do texto na caixa: sombra, blur inicial e subida não são cortados. É o `padding`
    do `_layout`; um `text_box` com esse padding, sem fundo, produz o quadro final."""
    m = max(abs(el.rise_px), 2 * el.blur_from)
    if el.shadow is not None:
        m = max(m, 2 * el.shadow.blur + max(abs(el.shadow.dx), abs(el.shadow.dy)))
    return int(math.ceil(m))


def units(lines: list[str], font, unit: str, align: str, W: int, pad: int, lh: int):
    """[(texto, x, linha)] na ordem de leitura. x = posição do início da unidade na caixa."""
    out = []
    for li, ln in enumerate(lines):
        lw = font.getlength(ln)
        x0 = pad if align == "left" else (W - pad - lw if align == "right" else (W - lw) / 2)
        if unit == "letter":
            for k, ch in enumerate(ln):
                if not ch.isspace():
                    out.append((ch, x0 + font.getlength(ln[:k + 1]) - font.getlength(ch), li))
        else:
            pos = 0
            for part in ln.split(" "):
                if part:
                    out.append((part, x0 + font.getlength(ln[:pos + len(part)]) - font.getlength(part), li))
                pos += len(part) + 1
    return out


def _blur(img: Image.Image, sigma: float) -> Image.Image:
    """Blur gaussiano RGBA com alfa pré-multiplicado (sem borda escura nas cores)."""
    if sigma <= 0.05:
        return img
    return img.convert("RGBa").filter(ImageFilter.GaussianBlur(sigma)).convert("RGBA")


def _with_alpha(img: Image.Image, e: float) -> Image.Image:
    e = max(0.0, min(1.0, e))
    if e >= 1.0:
        return img
    img = img.copy()
    img.putalpha(img.getchannel("A").point(lambda v: int(v * e + 0.5)))
    return img


def layout_of(el, font_path: str, max_w: int, max_h: int, fixed_w, limits: Limits = NO_LIMITS) -> Layout:
    sw = el.stroke_width if el.stroke_color else 0
    return _layout(el.text, font_path, el.font_size, max_w, max_h, margin(el), sw, fixed_w, limits)


def build_apng(el, font_path: str, work_dir: str, fps: int, max_w: int, max_h: int, fixed_w,
               limits: Limits = NO_LIMITS) -> tuple[str, int, int, int]:
    """Grava o APNG e devolve (caminho, W, H, quadros)."""
    stagger, ud = params(el)
    pad = margin(el)
    sw = el.stroke_width if el.stroke_color else 0
    spec = [el.text, font_path, os.path.getmtime(font_path), el.font_size, el.color, el.unit, el.align,
            el.stroke_color, sw, stagger, ud, el.blur_from, el.rise_px, el.ease,
            None if el.shadow is None else el.shadow.model_dump(), fps, max_w, max_h, fixed_w]
    if limits != NO_LIMITS:
        spec.append(list(limits))
    h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(work_dir, f"text_reveal_{h}.apng")
    font, lines, lh, W, H = layout_of(el, font_path, max_w, max_h, fixed_w, limits)[:5]
    us = units(lines, font, el.unit, el.align, W, pad, lh)
    n = len(us)
    if n == 0:
        raise InvalidInput("text_reveal com texto vazio")
    if n > MAX_UNITS:
        raise InvalidInput(f"text_reveal com {n} unidades (máx. {MAX_UNITS})")
    nf = int(math.ceil(stagger * (n - 1) + ud - 1e-9))
    if os.path.isfile(path):
        touch(path)
        return path, W, H, nf
    fill = parse_color(el.color)
    stroke = parse_color(el.stroke_color) if sw else None
    sh = el.shadow
    scol = parse_color(sh.color) if sh else None
    asc, desc = font.getmetrics()
    y0 = pad + (lh - (asc + desc)) / 2  # mesma conta do textraster.raster
    m = int(math.ceil(el.blur_from * 3)) + sw + 2

    def glyph(i: int, color, scolor) -> tuple[Image.Image, tuple[int, int]]:
        """Patch RGBA da unidade i e posição (x, y) do canto na caixa."""
        txt, x, li = us[i]
        yy = y0 + li * lh
        fx, fy = x - math.floor(x), yy - math.floor(yy)
        size = (int(math.ceil(font.getlength(txt))) + 2 * sw + 2 * m + 2, lh + 2 * m + 2)
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(img).text((m + fx, m + fy), txt, font=font, fill=color, stroke_width=sw, stroke_fill=scolor)
        return img, (math.floor(x) - m, math.floor(yy) - m)

    def put(layer: Image.Image, patch: Image.Image, pos, dx: float = 0.0, dy: float = 0.0) -> None:
        t = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        t.paste(patch, (pos[0] + int(round(dx)), pos[1] + int(round(dy))))
        layer.alpha_composite(t)

    done_text = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    done_sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    first_active = 0  # unidades < first_active já completas (desenhadas uma vez em done_*)
    frames = []
    for f in range(nf):
        ps = [min(1.0, max(0.0, (f + 1 - k * stagger) / ud)) for k in range(n)]
        while first_active < n and ps[first_active] >= 1.0:
            patch, pos = glyph(first_active, fill, stroke)
            put(done_text, patch, pos)
            if sh:
                spatch, _ = glyph(first_active, scol, scol)
                put(done_sh, spatch, pos, sh.dx, sh.dy)
            first_active += 1
        text_l = done_text.copy()
        sh_l = done_sh.copy() if sh else None
        for k in range(first_active, n):
            p = ps[k]
            if p <= 0:
                break
            e = easing.py(el.ease, p)
            bl, rise = el.blur_from * max(0.0, 1 - e), el.rise_px * (1 - e)
            patch, pos = glyph(k, fill, stroke)
            put(text_l, _with_alpha(_blur(patch, bl), e), pos, 0, rise)
            if sh:
                spatch, _ = glyph(k, scol, scol)
                put(sh_l, _with_alpha(_blur(spatch, bl), e), pos, sh.dx, sh.dy + rise)
        if sh:
            sh_l = _blur(sh_l, sh.blur / 2)
            sh_l.alpha_composite(text_l)
            text_l = sh_l
        frames.append(text_l)
    # durações em ms com arredondamento acumulado (sem deriva); Pillow funde quadros idênticos somando durações
    durs = [round((i + 1) * 1000 / fps) - round(i * 1000 / fps) for i in range(nf)]
    write_atomic(path, lambda p: frames[0].save(p, format="PNG", save_all=True, append_images=frames[1:],
                                                 duration=durs, loop=0))
    return path, W, H, nf


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    if el.font is None or el.font_size is None or el.color is None:
        raise InvalidInput("text_reveal sem font/font_size/color (o resolved deve vir completo)")
    key, fb = italic_path(env.ctx.storage_root, el.font.key, el.italic)
    font_path = resolve_key(env.ctx.storage_root, key)
    pl = el.placement
    fixed_w = None
    if pl is not None and pl.width is not None:
        fixed_w = min(parse_size(pl.width, env.safe.w), env.safe.w)
    lim = limits_of(el, env.safe.h)
    lay = layout_of(el, font_path, env.safe.w, env.safe.h, fixed_w, lim)
    if ec.strict and not lay.fits:  # antes de gerar os quadros
        raise overflow(ec.index, el.type, lay, lim)
    path, w, h, nf = build_apng(el, font_path, env.ctx.work_dir, env.fps, env.safe.w, env.safe.h, fixed_w, lim)
    anchor = pl.anchor if pl is not None else None
    rect = place_element(SimpleNamespace(anchor=anchor, width=None), (w, h), env.safe)
    n0 = int(round(el.reveal_t * env.fps))
    inputs = [["-f", "apng", "-i", path]]
    scale = f",scale={rect.w}:{rect.h}" if (rect.w, rect.h) != (w, h) else ""
    pre = f"tpad=start={n0}:start_mode=add:color=0x00000000," if n0 > 0 else ""
    chain = (f"[{ec.first_input}:v]fps={env.fps},format=rgba{scale},{pre}"
             f"tpad=stop_mode=clone:stop=-1,trim=duration={sec(env.dur_ms)},setpts=PTS-STARTPTS[{ec.label}]")
    return ElementOut(inputs, [chain], rect,
                      text_extra(lay.size, len(lay.lines), lay.fits, lay.violations, lim.max_height)
                      | italic_extra(el.italic, fb))
