"""Elemento `text_box`: texto rasterizado em PNG RGBA (Pillow) e usado como imagem em loop."""

from types import SimpleNamespace

from ..context import ElementCtx, ElementOut, text_extra
from ..errors import InvalidInput
from ..layout import parse_size, place_element
from ..paths import resolve_key
from ..textraster import limits_of, overflow, raster
from ..timing import sec


def check(el) -> None:
    return None


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    if el.font is None or el.font_size is None or el.color is None:
        raise InvalidInput("text_box sem font/font_size/color (o resolved deve vir completo)")
    font_path = resolve_key(env.ctx.storage_root, el.font.key)
    pl = el.placement
    fixed_w = None
    if pl is not None and pl.width is not None:
        fixed_w = min(parse_size(pl.width, env.safe.w), env.safe.w)
    lim = limits_of(el, env.safe.h)
    path, lay = raster(
        env.ctx.work_dir, el.text, font_path, el.font_size, el.color, el.background_color, el.padding,
        el.radius, el.align, el.stroke_color, el.stroke_width, env.safe.w, env.safe.h, fixed_w, lim,
    )
    if ec.strict and not lay.fits:
        raise overflow(ec.index, el.type, lay, lim)
    w, h = lay.w, lay.h
    anchor = pl.anchor if pl is not None else None
    rect = place_element(SimpleNamespace(anchor=anchor, width=None), (w, h), env.safe)
    inputs = [["-loop", "1", "-framerate", str(env.fps), "-t", sec(env.dur_ms), "-i", path]]
    chain = f"[{ec.first_input}:v]format=rgba,scale={rect.w}:{rect.h}[{ec.label}]"
    return ElementOut(inputs, [chain], rect,
                      text_extra(lay.size, len(lay.lines), lay.fits, lay.violations, lim.max_height))
