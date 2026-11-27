"""Compositor de quadro: `build_scene_graph` monta o `filter_complex` de uma cena.

Usado por `frame` (mode="frame": mesmo grafo, mais `trim` em t e `-frames:v 1`) e, nas próximas
etapas, por `render-scene` (mode="video") e preview. Todo tempo nas expressões é o `t` absoluto da cena.
"""

import math
import os
from dataclasses import dataclass, field

from . import ass as assmod
from .layout import place_element, safe_rect, subtitle_box
from .paths import resolve_key
from .probe import probe as ffprobe_file
from .quality import fps_for
from .schema import Resolved, ResolvedVideoScene

IMAGE_SCENE_DURATION_S = 1.0


@dataclass
class Ctx:
    storage_root: str
    work_dir: str
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    out_scale: float = 1.0  # só mode="frame": reduz o PNG final
    extra: dict = field(default_factory=dict)


@dataclass
class _Seg:
    key: str
    kind: str
    start_ms: int
    duration_ms: int
    loop: bool


def _q(s: str) -> str:
    return assmod.fq(s)


def _sec(ms: float) -> str:
    return f"{ms / 1000:.4f}".rstrip("0").rstrip(".") or "0"


def _bg_segments(r: Resolved, ctx: Ctx, dur_ms: int) -> list[_Seg] | str:
    """Lista de segmentos, ou a cor (str, ffmpeg) para fundo `color`/ausente."""
    vis = r.settings.background.visual
    if vis is None:
        return "0x000000"
    if vis.type == "color":
        rr, gg, bb, _ = assmod.parse_color(vis.color)
        return f"0x{rr:02X}{gg:02X}{bb:02X}"
    if vis.type == "directory":
        return [_Seg(s.key, s.kind, s.start_ms, s.duration_ms, s.loop) for s in vis.segments]
    p = ffprobe_file(resolve_key(ctx.storage_root, vis.key), ctx.ffprobe)
    if p.kind == "image":
        return [_Seg(vis.key, "image", 0, dur_ms, False)]
    return [_Seg(vis.key, "video", 0, dur_ms, p.duration_ms < dur_ms)]


def build_scene_graph(
    r: Resolved, mode: str, ctx: Ctx, t_ms: int | None = None
) -> tuple[list[list[str]], str, list[str]]:
    """Retorna (inputs, filter_complex, maps). `inputs` = lista de grupos de args (opções + -i)."""
    if mode not in ("frame", "video"):
        raise ValueError(mode)
    is_video = isinstance(r, ResolvedVideoScene)
    W, H = r.output.width, r.output.height
    fps = fps_for(r.output.quality)
    dur_ms = r.scene.duration_ms if is_video else int(IMAGE_SCENE_DURATION_S * 1000)
    D = dur_ms / 1000
    inputs: list[list[str]] = []
    chains: list[str] = []

    def add_input(args: list[str]) -> int:
        inputs.append(args)
        return len(inputs) - 1

    # ---------------- fundo
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    segs = _bg_segments(r, ctx, dur_ms)
    if isinstance(segs, str):
        chains.append(f"color=c={segs}:s={W}x{H}:r={fps}:d={_sec(dur_ms)},setsar=1[bgc]")
    else:
        labels = []
        for k, s in enumerate(segs):
            path = resolve_key(ctx.storage_root, s.key)
            d = _sec(s.duration_ms)
            if s.kind == "image":
                i = add_input(["-loop", "1", "-framerate", str(fps), "-t", d, "-i", path])
                chains.append(
                    f"[{i}:v]fps={fps},{cover},trim=duration={d},setpts=PTS-STARTPTS[s{k}]"
                )
            else:
                i = add_input(["-i", path])
                loop = ""
                if s.loop:
                    # loop antes do cover: guarda só os quadros do clipe (resolução nativa), não 1080x1920
                    pr = ffprobe_file(resolve_key(ctx.storage_root, s.key), ctx.ffprobe)
                    n = max(1, math.ceil(max(pr.duration_ms - s.start_ms, 0) / 1000 * fps) + 2)
                    loop = f",loop=loop=-1:size={n}:start=0"
                chains.append(
                    f"[{i}:v]trim=start={_sec(s.start_ms)},setpts=PTS-STARTPTS,fps={fps}"
                    f"{loop},{cover},trim=duration={d},setpts=PTS-STARTPTS[s{k}]"
                )
            labels.append(f"[s{k}]")
        if len(labels) == 1:
            chains.append(f"{labels[0]}null[bgc]")
        else:
            chains.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0[bgc]")
    cur = "bgc"

    # garante a duração da cena (tpad clona o último quadro se a soma ficou curta)
    chains.append(f"[{cur}]format=yuv420p,tpad=stop_mode=clone:stop=-1,trim=duration={_sec(dur_ms)}[bgd]")
    cur = "bgd"

    # ---------------- quadro em t (mesmo grafo; trim mantém o PTS absoluto)
    T0 = None
    if mode == "frame":
        T0 = 0 if not is_video else max(0, min(t_ms if t_ms is not None else dur_ms // 2, dur_ms - 1))
        if T0 > 0:
            chains.append(f"[{cur}]trim=start={_sec(T0)}[bgt]")
            cur = "bgt"

    # ---------------- motion (só fundo)
    motion = r.scene.motion if is_video else None
    if motion is not None:
        inten = 0.1 if motion.intensity is None else motion.intensity
        p = f"min(1,max(0,t/{D:.4f}))"
        i_ = f"{inten:.4f}"
        if motion.type in ("zoom_in", "zoom_out"):
            z = f"(1+{i_}*{p})" if motion.type == "zoom_in" else f"(1+{i_}*(1-{p}))"
            chains.append(
                f"[{cur}]scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame,"
                f"crop={W}:{H}:'(in_w-{W})/2':'(in_h-{H})/2'[mo]"
            )
        else:
            bw, bh = int(W * (1 + inten) / 2) * 2, int(H * (1 + inten) / 2) * 2
            xe, ye = f"(in_w-{W})/2", f"(in_h-{H})/2"
            if motion.type == "pan_left":
                xe = f"(in_w-{W})*{p}"
            elif motion.type == "pan_right":
                xe = f"(in_w-{W})*(1-{p})"
            elif motion.type == "pan_up":
                ye = f"(in_h-{H})*{p}"
            else:
                ye = f"(in_h-{H})*(1-{p})"
            chains.append(f"[{cur}]scale={bw}:{bh},crop={W}:{H}:'{xe}':'{ye}'[mo]")
        cur = "mo"

    # ---------------- elementos image
    sa = r.settings.placement.safe_area
    safe = safe_rect(W, H, sa.top, sa.bottom, sa.side)
    for k, el in enumerate(r.scene.visual_elements):
        path = resolve_key(ctx.storage_root, el.key)
        rect = place_element(el.placement, (el.width, el.height), safe)
        i = add_input(["-loop", "1", "-framerate", str(fps), "-t", _sec(dur_ms), "-i", path])
        chains.append(f"[{i}:v]format=rgba,scale={rect.w}:{rect.h}[e{k}]")
        start = getattr(el, "start", 0.0) or 0.0
        end = getattr(el, "end", None)
        if start > 0 and end is not None:
            en = f":enable='between(t,{start:.3f},{end:.3f})'"
        elif start > 0:
            en = f":enable='gte(t,{start:.3f})'"
        elif end is not None:
            en = f":enable='lte(t,{end:.3f})'"
        else:
            en = ""
        chains.append(f"[{cur}][e{k}]overlay={rect.x}:{rect.y}{en}[o{k}]")
        cur = f"o{k}"

    # ---------------- legenda
    if is_video and r.settings.subtitle.enabled and r.scene.narration and r.scene.narration.words:
        sub = r.settings.subtitle
        font_path = resolve_key(ctx.storage_root, sub.font.key)
        family = assmod.font_family(font_path)
        scale = assmod.calibrate_scale(font_path, ctx.work_dir, ctx.ffmpeg)
        box = subtitle_box(sub.placement, safe)
        text = assmod.build_ass(sub, r.scene.narration.words, (W, H), box, family, scale)
        ass_path = os.path.join(ctx.work_dir, "scene.ass")
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write(text)
        chains.append(
            f"[{cur}]ass={_q(ass_path)}:fontsdir={_q(os.path.dirname(font_path))}[sub]"
        )
        cur = "sub"

    # ---------------- fade de/para preto dentro da cena (só render; `frame` mostra a cena sem fade)
    tr = r.settings.transitions if is_video else None
    if mode == "video" and tr is not None and tr.enabled and tr.duration > 0:
        fd = min(tr.duration, D / 2)
        chains.append(
            f"[{cur}]fade=t=in:st=0:d={fd:.4f},fade=t=out:st={D - fd:.4f}:d={fd:.4f}[fd]"
        )
        cur = "fd"

    # ---------------- saída
    tail = []
    if mode == "frame":
        if ctx.out_scale < 1.0:
            tail.append(f"scale=trunc(iw*{ctx.out_scale:.6f}/2)*2:trunc(ih*{ctx.out_scale:.6f}/2)*2")
        tail.append("format=rgb24")
    else:
        tail.append("format=yuv420p")
    chains.append(f"[{cur}]{','.join(tail)}[vout]")
    return inputs, ";".join(chains), ["-map", "[vout]"]
