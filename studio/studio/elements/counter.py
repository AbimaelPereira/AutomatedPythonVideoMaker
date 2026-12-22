"""Elemento `counter`: sequência de textos (`values`) rasterizados com o MESMO tamanho de fonte e a
mesma caixa (a do texto mais largo), trocados por tempo via concat de PNGs (um input só)."""

import os
from types import SimpleNamespace

from PIL import ImageFont

from ..context import ElementCtx, ElementOut, italic_extra, text_extra
from ..errors import InvalidInput
from ..layout import place_element
from ..paths import italic_path, resolve_key
from ..textraster import MIN_SIZE, NO_LIMITS, Layout, Limits, _layout, limits_of, overflow, raster
from ..timing import sec


def check(el) -> None:
    return None


def common_layout(el, font_path: str, max_w: int, max_h: int) -> Layout:
    """Layout comum: `size` = maior corpo em que todos os textos cabem em uma linha (piso `min_font_size`,
    senão 6); `w`/`h` = a maior caixa. Só com `min_font_size` pode devolver `fits=False`."""
    texts = [v.text for v in el.values]
    floor = el.min_font_size or MIN_SIZE
    fs = el.font_size
    while True:  # número não quebra linha: reduz até o mais largo caber em uma linha
        font = ImageFont.truetype(font_path, fs)
        ok = (max(font.getlength(t) for t in texts) + 2 * el.padding <= max_w
              and round(fs * 1.2) + 2 * el.padding <= max_h)
        if ok or fs <= floor:
            break
        fs -= 1
    fits = ok or el.min_font_size is None
    lays = [_layout(t, font_path, fs, max_w, max_h, el.padding, 0, None, _frozen(el, fs)) for t in texts]
    return lays[0]._replace(
        w=max(x.w for x in lays), h=max(x.h for x in lays), needed_h=max(x.needed_h for x in lays),
        lines=lays[0].lines[:1], fits=fits, violations=[] if fits else ["min_font_size"],
    )


def _frozen(el, fs: int) -> Limits:
    """Com `min_font_size`, o corpo comum já está decidido: nenhum texto reduz sozinho."""
    return NO_LIMITS if el.min_font_size is None else Limits(min_font_size=fs)


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    if el.font is None or el.font_size is None or el.color is None:
        raise InvalidInput("counter sem font/font_size/color (o resolved deve vir completo)")
    key, fb = italic_path(env.ctx.storage_root, el.font.key, el.italic)
    font_path = resolve_key(env.ctx.storage_root, key)
    lay = common_layout(el, font_path, env.safe.w, env.safe.h)
    if ec.strict and not lay.fits:
        raise overflow(ec.index, el.type, lay, limits_of(el, env.safe.h))
    fs, W, H = lay.size, lay.w, lay.h
    paths = []
    for v in el.values:
        p, _ = raster(env.ctx.work_dir, v.text, font_path, fs, el.color, el.background_color,
                      el.padding, el.radius, "center", None, 0, env.safe.w, env.safe.h, W, _frozen(el, fs))
        paths.append(p)
    ts = [v.t for v in el.values]
    lines = []
    for i, p in enumerate(paths):
        lines.append(f"file '{p}'")
        if i + 1 < len(paths):
            dur = ts[i + 1] - (0.0 if i == 0 else ts[i])
        else:
            dur = max(env.D - ts[i], 1.0 / env.fps)
        lines.append(f"duration {dur:.5f}")
    lines.append(f"file '{paths[-1]}'")
    lst = os.path.join(env.ctx.scratch_dir, f"counter_{ec.index}.ffconcat")
    with open(lst, "w") as f:
        f.write("ffconcat version 1.0\n" + "\n".join(lines) + "\n")
    pl = el.placement
    anchor = pl.anchor if pl is not None else None
    rect = place_element(SimpleNamespace(anchor=anchor, width=None), (W, H), env.safe)
    inputs = [["-f", "concat", "-safe", "0", "-i", lst]]
    chain = (f"[{ec.first_input}:v]fps={env.fps},format=rgba,scale={rect.w}:{rect.h},"
             f"tpad=stop_mode=clone:stop=-1,trim=duration={sec(env.dur_ms)},setpts=PTS-STARTPTS[{ec.label}]")
    return ElementOut(inputs, [chain], rect, text_extra(fs, 1, lay.fits, lay.violations) | italic_extra(el.italic, fb))
