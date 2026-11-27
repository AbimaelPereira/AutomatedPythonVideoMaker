"""Compositor de quadro: `build_scene_graph` orquestra o `filter_complex` de uma cena.

Usado por `frame` (mode="frame": mesmo grafo, mais `trim` em t e `-frames:v 1`) e por `render-scene`
(mode="video"). Todo tempo nas expressões é o `t` absoluto da cena.

Ordem de composição (fixa): 1 fundo -> 2 elementos -> 3 filtros -> 4 transição -> 5 legenda.
Este arquivo só orquestra; a lógica mora em `segments.py`, `elements/` e `fx/`.
"""

import os

from . import ass as assmod
from .context import Ctx, ElementCtx, SceneEnv
from .elements import REGISTRY
from .fx import animation, filters, motion, transitions
from .layout import safe_rect, subtitle_box
from .paths import resolve_key
from .quality import fps_for
from .schema import Resolved, ResolvedVideoScene
from .segments import bg_segments, segments_chain
from .timing import sec as _sec

__all__ = ["Ctx", "build_scene_graph", "IMAGE_SCENE_DURATION_S"]

IMAGE_SCENE_DURATION_S = 1.0


def _q(s: str) -> str:
    return assmod.fq(s)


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
    inputs: list[list[str]] = []
    chains: list[str] = []

    def add_input(args: list[str]) -> int:
        inputs.append(args)
        return len(inputs) - 1

    sa = r.settings.placement.safe_area
    safe = safe_rect(W, H, sa.top, sa.bottom, sa.side)
    env = SceneEnv(ctx, mode, W, H, fps, dur_ms, safe, is_video)

    # ---------------- 1. fundo
    segs = bg_segments(r, ctx, dur_ms)
    if isinstance(segs, str):
        chains.append(f"color=c={segs}:s={W}x{H}:r={fps}:d={_sec(dur_ms)},setsar=1[bgc]")
    else:
        chains.extend(segments_chain(segs, ctx, fps, (W, H), add_input, "bgc"))
    cur = "bgc"

    # garante a duração da cena (tpad clona o último quadro se a soma ficou curta)
    chains.append(f"[{cur}]format=yuv420p,tpad=stop_mode=clone:stop=-1,trim=duration={_sec(dur_ms)}[bgd]")
    cur = "bgd"

    # quadro em t (mesmo grafo; trim mantém o PTS absoluto)
    if mode == "frame":
        T0 = 0 if not is_video else max(0, min(t_ms if t_ms is not None else dur_ms // 2, dur_ms - 1))
        if T0 > 0:
            chains.append(f"[{cur}]trim=start={_sec(T0)}[bgt]")
            cur = "bgt"

    # motion do fundo
    c, cur = motion.apply_background(r.scene.motion if is_video else None, cur, env)
    chains.extend(c)

    # ---------------- 2. elementos
    for k, el in enumerate(r.scene.visual_elements):
        ec = ElementCtx(env, k, len(inputs))
        out = REGISTRY[el.type].build(el, ec)
        inputs.extend(out.inputs)
        chains.extend(out.chains)
        rect, lab = out.rect, ec.label
        emo = getattr(el, "motion", None)
        if emo is not None:
            c, lab = motion.apply_element(emo, lab, rect, env, f"{ec.prefix}m")
            chains.extend(c)
        start = getattr(el, "start", 0.0) or 0.0
        end = getattr(el, "end", None)
        an = animation.apply(getattr(el, "animation", None), lab, rect, start, end, env, f"{ec.prefix}a")
        chains.extend(an.chains)
        lab = an.label or lab
        if start > 0 and end is not None:
            en = f":enable='between(t,{start:.3f},{end:.3f})'"
        elif start > 0:
            en = f":enable='gte(t,{start:.3f})'"
        elif end is not None:
            en = f":enable='lte(t,{end:.3f})'"
        else:
            en = ""
        x, y = an.x or str(rect.x), an.y or str(rect.y)
        chains.append(f"[{cur}][{lab}]overlay={x}:{y}{en}[o{k}]")
        cur = f"o{k}"

    # ---------------- 3. filtros de cena
    c, cur = filters.apply(r.scene.filters if is_video else None, cur, env)
    chains.extend(c)

    # ---------------- 4. legenda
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

    # ---------------- 5. transição por último: cobre a cena inteira, legenda inclusa (como no legado).
    # Só render; `frame` mostra a cena sem transição.
    if is_video:
        c, cur = transitions.apply(r.settings.transitions, cur, env)
        chains.extend(c)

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
