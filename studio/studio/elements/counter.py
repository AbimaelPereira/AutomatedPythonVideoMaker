"""Elemento `counter`: sequência de textos (`values`) rasterizados com o MESMO tamanho de fonte e a
mesma caixa (a do texto mais largo), trocados por tempo via concat de PNGs (um input só)."""

import os
from types import SimpleNamespace

from PIL import ImageFont

from ..context import ElementCtx, ElementOut
from ..errors import InvalidInput
from ..layout import place_element
from ..paths import resolve_key
from ..textraster import _layout, raster
from ..timing import sec


def check(el) -> None:
    return None


def common_layout(el, font_path: str, max_w: int, max_h: int) -> tuple[int, int, int]:
    """(font_size, largura, altura) comuns: maior corpo em que todos os textos cabem; caixa = a maior."""
    texts = [v.text for v in el.values]
    fs = el.font_size
    while fs > 6:  # número não quebra linha: reduz até o mais largo caber em uma linha
        font = ImageFont.truetype(font_path, fs)
        if max(font.getlength(t) for t in texts) + 2 * el.padding <= max_w and round(fs * 1.2) + 2 * el.padding <= max_h:
            break
        fs -= 1
    w = h = 0
    for t in texts:
        _, _, _, tw, th = _layout(t, font_path, fs, max_w, max_h, el.padding, 0, None)
        w, h = max(w, tw), max(h, th)
    return fs, w, h


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    if el.font is None or el.font_size is None or el.color is None:
        raise InvalidInput("counter sem font/font_size/color (o resolved deve vir completo)")
    font_path = resolve_key(env.ctx.storage_root, el.font.key)
    fs, W, H = common_layout(el, font_path, env.safe.w, env.safe.h)
    paths = []
    for v in el.values:
        p, _, _ = raster(env.ctx.work_dir, v.text, font_path, fs, el.color, el.background_color,
                         el.padding, el.radius, "center", None, 0, env.safe.w, env.safe.h, W)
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
    lst = os.path.join(env.ctx.work_dir, f"counter_{ec.index}.ffconcat")
    with open(lst, "w") as f:
        f.write("ffconcat version 1.0\n" + "\n".join(lines) + "\n")
    pl = el.placement
    anchor = pl.anchor if pl is not None else None
    rect = place_element(SimpleNamespace(anchor=anchor, width=None), (W, H), env.safe)
    inputs = [["-f", "concat", "-safe", "0", "-i", lst]]
    chain = (f"[{ec.first_input}:v]fps={env.fps},format=rgba,scale={rect.w}:{rect.h},"
             f"tpad=stop_mode=clone:stop=-1,trim=duration={sec(env.dur_ms)},setpts=PTS-STARTPTS[{ec.label}]")
    return ElementOut(inputs, [chain], rect)
