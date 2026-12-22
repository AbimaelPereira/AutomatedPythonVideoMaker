"""Compositor de quadro: `build_scene_graph` orquestra o `filter_complex` de uma cena.

Usado por `frame` (mode="frame": mesmo grafo, mais `trim` em t e `-frames:v 1`) e por `render-scene`
(mode="video"). Todo tempo nas expressões é o `t` absoluto da cena.

Ordem de composição (fixa): 1 fundo -> 2 elementos -> 3 filtros -> 4 legenda -> 5 intro/outro.
Este arquivo só orquestra; a lógica mora em `segments.py`, `elements/` e `fx/`.
"""

import os
import re

from . import ass as assmod
from .context import Ctx, ElementCtx, SceneEnv
from .elements import REGISTRY
from .fx import animation, filters, motion, transitions
from .layout import safe_rect, subtitle_box
from .paths import italic_path, resolve_key
from .quality import fps_for, scene_frames
from .schema import Resolved, ResolvedVideoScene
from .segments import bg_segments, segments_chain
from .timing import sec as _sec

__all__ = ["Ctx", "build_scene_graph", "IMAGE_SCENE_DURATION_S"]

IMAGE_SCENE_DURATION_S = 1.0


def _q(s: str) -> str:
    return assmod.fq(s)


def visible_window(start: float, end: float | None, vis: tuple[float, float] | None
                   ) -> tuple[float, float | None] | None:
    """(início, fim; None = sem fim) de `start/end` cruzados com `motion.visible`; None = nunca visível."""
    lo, hi = start, end
    if vis is not None:
        lo = max(lo, vis[0])
        hi = vis[1] if hi is None else min(hi, vis[1])
        if hi < lo:
            return None
    return lo, hi


def _enable(start: float, end: float | None, vis: tuple[float, float] | None) -> str:
    win = visible_window(start, end, vis)
    if win is None:
        return ":enable='0'"
    lo, hi = win
    if lo > 0 and hi is not None:
        return f":enable='between(t,{lo:.3f},{hi:.3f})'"
    if lo > 0:
        return f":enable='gte(t,{lo:.3f})'"
    if hi is not None:
        return f":enable='lte(t,{hi:.3f})'"
    return ""


def _trim_window(win: tuple[float, float | None] | None, fps: int) -> str:
    """`trim` do stream do elemento à janela em que o `enable` o mostra (PTS absoluto, sem `setpts`).
    O `enable` continua decidindo o quadro exato; o trim só corta o custo dos filtros seguintes. Valores
    arredondados como em `_enable` (3 casas); folga de meio quadro no início e de 1 quadro no fim
    (`end` do trim é exclusivo). "" = sem trim."""
    if win is None:
        return ""
    lo, hi = float(f"{win[0]:.3f}"), None if win[1] is None else float(f"{win[1]:.3f}")
    parts = []
    if lo > 0:
        parts.append(f"start={max(0.0, lo - 0.5 / fps):.6f}")
    if hi is not None:
        parts.append(f"end={hi + 1 / fps:.6f}")
    return f"trim={':'.join(parts)}" if parts else ""


_LABEL = re.compile(r"\[([A-Za-z_]\w*)\]")
_INPUT_REF = re.compile(r"\[(\d+):v\]")


def frame_t_ms(r: Resolved, t_ms: int | None) -> int:
    """Instante efetivo de `frame` (ms, clampado à cena). Sem `t_ms`: meio da cena; imagem: 0."""
    if not isinstance(r, ResolvedVideoScene):
        return 0
    dur = r.scene.duration_ms
    return max(0, min(t_ms if t_ms is not None else dur // 2, dur - 1))


def build_frame_graphs(r: Resolved, ctx: Ctx, t_list: list[int | None]
                       ) -> tuple[list[list[str]], str, list[str]]:
    """N quadros num só `filter_complex`. Cada instante gera o grafo de `build_scene_graph(mode="frame")`
    com rótulos prefixados (`j{i}_`). `-i` idênticos entre instantes viram um só input; quando um input é
    usado por mais de um grafo, ele passa por `split` (uma decodificação só). Retorna (inputs, fc, rótulos
    finais, um por instante)."""
    uniq: list[list[str]] = []
    key_to_u: dict[tuple, int] = {}
    chains: list[str] = []
    labels: list[str] = []
    for j, t in enumerate(t_list):
        g_inputs, fc, _ = build_scene_graph(r, "frame", ctx, t)
        local = []
        for grp in g_inputs:
            key = tuple(grp)
            if key not in key_to_u:
                key_to_u[key] = len(uniq)
                uniq.append(list(grp))
            local.append(key_to_u[key])
        fc = re.sub(r"\[(\d+):v\]", lambda m: f"[@{local[int(m.group(1))]}]", fc)
        fc = _LABEL.sub(lambda m: f"[j{j}_{m.group(1)}]", fc)
        chains.append(fc)
        labels.append(f"j{j}_vout")
    # quantos grafos usam cada input único -> split quando > 1
    refs: dict[int, int] = {}
    for fc in chains:
        for u in re.findall(r"\[@(\d+)\]", fc):
            refs[int(u)] = refs.get(int(u), 0) + 1
    seen: dict[int, int] = {}

    def use(m: re.Match) -> str:
        u = int(m.group(1))
        if refs[u] == 1:
            return f"[{u}:v]"
        i = seen.get(u, 0)
        seen[u] = i + 1
        return f"[s{u}_{i}]"

    pre = []
    for u, n in sorted(refs.items()):
        if n > 1:
            pre.append(f"[{u}:v]split={n}" + "".join(f"[s{u}_{i}]" for i in range(n)))
    body = [re.sub(r"\[@(\d+)\]", use, fc) for fc in chains]
    return uniq, ";".join(pre + body), labels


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
        T0 = frame_t_ms(r, t_ms)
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
        start = getattr(el, "start", 0.0) or 0.0
        end = getattr(el, "end", None)
        evis = None
        if emo is not None and not motion.is_preset(emo) and emo.visible is not None:
            evis = (emo.visible.from_, emo.visible.to)
        tw = _trim_window(visible_window(start, end, evis), fps)
        if tw:  # só a janela visível passa por motion/animação/overlay
            chains.append(f"[{lab}]{tw}[{ec.prefix}w]")
            lab = f"{ec.prefix}w"
        mo = motion.element_motion(emo, lab, rect, env, f"{ec.prefix}m", out.extra.get("reveal_box"))
        chains.extend(mo.chains)
        lab, vrect = mo.label, mo.rect
        an = animation.apply(getattr(el, "animation", None), lab, vrect, start, end, env, f"{ec.prefix}a")
        chains.extend(an.chains)
        lab = an.label or lab
        c, lab = motion.scale_chain(mo, lab, f"{ec.prefix}s")
        chains.extend(c)
        en = _enable(start, end, mo.visible)
        x, y = an.x.strip("'") or str(vrect.x), an.y.strip("'") or str(vrect.y)
        if mo.scale is not None:
            if "overlay_w" not in x:
                x = f"{x}+({vrect.w}-overlay_w)/2"
            if "overlay_h" not in y:
                y = f"{y}+({vrect.h}-overlay_h)/2"
        if mo.dx:
            x = f"{x}+({mo.dx})"
        if mo.dy:
            y = f"{y}+({mo.dy})"
        if any(ch in x + y for ch in "+()") :
            x, y = f"'{x}'", f"'{y}'"
        chains.append(f"[{cur}][{lab}]overlay={x}:{y}{en}{':eof_action=pass' if tw else ''}[o{k}]")
        cur = f"o{k}"

    # ---------------- 3. filtros de cena
    c, cur = filters.apply(r.scene.filters if is_video else None, cur, env)
    chains.extend(c)

    # ---------------- 4. legenda
    if is_video and r.settings.subtitle.enabled and r.scene.narration and r.scene.narration.words:
        sub = r.settings.subtitle
        key, fb = italic_path(ctx.storage_root, sub.font.key, sub.italic)
        font_path = resolve_key(ctx.storage_root, key)
        it = sub.italic and not fb  # sem variante itálica: normal (report.subtitle.italic.effective=false)
        family = assmod.font_family(font_path)
        scale = assmod.calibrate_scale(font_path, ctx.work_dir, ctx.ffmpeg, italic=it, scratch=ctx.scratch_dir)
        box = subtitle_box(sub.placement, safe)
        text = assmod.build_ass(sub, r.scene.narration.words, (W, H), box, family, scale, italic=it)
        ass_path = os.path.join(ctx.scratch_dir, "scene.ass")
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write(text)
        chains.append(
            f"[{cur}]ass={_q(ass_path)}:fontsdir={_q(os.path.dirname(font_path))}[sub]"
        )
        cur = "sub"

    # ---------------- 5. intro/outro por último (cobre a legenda). Só render; `frame` ignora.
    if is_video:
        c, cur = transitions.apply_edges(r.settings.transitions, cur, env, scene_frames(dur_ms, fps))
        chains.extend(c)

    # ---------------- saída
    tail = []
    if mode == "frame":
        if ctx.out_scale < 1.0:
            tail.append(f"scale=trunc(iw*{ctx.out_scale:.6f}/2)*2:trunc(ih*{ctx.out_scale:.6f}/2)*2")
        tail.append("format=rgb24")
    else:
        tail.append("format=yuv420p")
        if is_video:  # rede de segurança: exatamente N quadros
            tail.append(f"setpts=N/{fps}/TB,tpad=stop_mode=clone:stop=-1,trim=end_frame={scene_frames(dur_ms, fps)}")
    chains.append(f"[{cur}]{','.join(tail)}[vout]")
    return inputs, ";".join(chains), ["-map", "[vout]"]
