"""Segmentos de mídia (fundo `directory`/image/video e, em V2, elemento `directory`).

`bg_segments` resolve o fundo em lista de `Seg` (ou cor); `segments_chain` gera os trechos de
filter_complex que cortam/loopam/escalam (cover) cada segmento e os concatenam num rótulo só.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

from . import ass as assmod
from .context import Ctx
from .paths import resolve_key
from .probe import probe as ffprobe_file
from .timing import sec


@dataclass
class Seg:
    key: str
    kind: str
    start_ms: int
    duration_ms: int
    loop: bool


def bg_segments(r, ctx: Ctx, dur_ms: int) -> list[Seg] | str:
    """Lista de segmentos, ou a cor (str, ffmpeg) para fundo `color`/ausente."""
    vis = r.settings.background.visual
    if vis is None:
        return "0x000000"
    if vis.type == "color":
        rr, gg, bb, _ = assmod.parse_color(vis.color)
        return f"0x{rr:02X}{gg:02X}{bb:02X}"
    if vis.type == "directory":
        return [Seg(s.key, s.kind, s.start_ms, s.duration_ms, s.loop) for s in vis.segments]
    p = ffprobe_file(resolve_key(ctx.storage_root, vis.key), ctx.ffprobe)
    if p.kind == "image":
        return [Seg(vis.key, "image", 0, dur_ms, False)]
    return [Seg(vis.key, "video", 0, dur_ms, p.duration_ms < dur_ms)]


def segments_chain(
    segs: list[Seg],
    ctx: Ctx,
    fps: int,
    size: tuple[int, int],
    add_input: Callable[[list[str]], int],
    out_label: str,
    prefix: str = "s",
) -> list[str]:
    """Trechos de filter_complex que produzem `[out_label]` (WxH, `fps`) concatenando `segs`.
    `add_input(args) -> índice` registra cada `-i`."""
    W, H = size
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    chains: list[str] = []
    labels = []
    for k, s in enumerate(segs):
        path = resolve_key(ctx.storage_root, s.key)
        d = sec(s.duration_ms)
        if s.kind == "image":
            i = add_input(["-loop", "1", "-framerate", str(fps), "-t", d, "-i", path])
            chains.append(
                f"[{i}:v]fps={fps},{cover},trim=duration={d},setpts=PTS-STARTPTS[{prefix}{k}]"
            )
        else:
            i = add_input(["-i", path])
            loop = ""
            if s.loop:
                # loop antes do cover: guarda só os quadros do clipe (resolução nativa), não 1080x1920
                pr = ffprobe_file(path, ctx.ffprobe)
                n = max(1, math.ceil(max(pr.duration_ms - s.start_ms, 0) / 1000 * fps) + 2)
                loop = f",loop=loop=-1:size={n}:start=0"
            chains.append(
                f"[{i}:v]trim=start={sec(s.start_ms)},setpts=PTS-STARTPTS,fps={fps}"
                f"{loop},{cover},trim=duration={d},setpts=PTS-STARTPTS[{prefix}{k}]"
            )
        labels.append(f"[{prefix}{k}]")
    if len(labels) == 1:
        chains.append(f"{labels[0]}null[{out_label}]")
    else:
        chains.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0[{out_label}]")
    return chains
