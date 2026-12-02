"""Transições (contrato 2026-11-28-transitions): catálogo `xfade`, mistura entre cenas e intro/outro contra cor.

Nomes = transições do filtro `xfade` do ffmpeg 4.4 (+ `hblur`; `zoomin` não existe no 4.4) e as de câmera de `camera.py`.
`EDGE_CATALOG` = só xfade (intro/outro).
- `apply`: par de cenas (`render-transition`): últimos T quadros de A com os primeiros T de B.
- `apply_edges`: intro (cor -> primeiros I quadros da cena) e outro (últimos O quadros -> cor); N inalterado.
"""

import re

from ..context import SceneEnv
from ..errors import Unsupported

EDGE_CATALOG = ("fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
                "slideup", "slidedown", "circleopen", "smoothleft", "hblur")
CATALOG = ("fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
           "slideup", "slidedown", "circleopen", "smoothleft", "hblur",
           "whip_up", "whip_down", "whip_left", "whip_right", "zoom_in_through", "zoom_out", "diagonal")
XFADE = EDGE_CATALOG

COLOR_RE = re.compile(r"^(#[0-9a-fA-F]{6}|[a-zA-Z]+)$")


def check(ttype: str) -> None:
    if ttype not in CATALOG:
        raise Unsupported(f"transitions.type={ttype}")


def check_edge(ttype: str) -> None:
    """intro/outro: só os xfade."""
    if ttype not in EDGE_CATALOG:
        raise Unsupported(f"transitions.type={ttype} (intro/outro)")


def apply(ttype: str, frames: int, fps: int, a: str = "a", b: str = "b", out: str = "j",
          W: int = 0, H: int = 0, flash: int = 0) -> list[str]:
    """Par de cenas; `[a]` e `[b]` já com T quadros cada. xfade (offset 0, duração T/fps) ou `fx/camera`."""
    if ttype not in XFADE:
        from . import camera

        return camera.apply(ttype, frames, fps, W, H, flash, a, b, out)
    return [f"[{a}][{b}]xfade=transition={ttype}:duration={frames / fps:.6f}:offset=0[{out}]"]


def apply_edges(tr, label: str, env: SceneEnv, n: int, out: str = "te") -> tuple[list[str], str]:
    """`tr` = RTransitions; `n` = quadros da cena. Sem intro/outro: ([], label)."""
    if env.mode != "video" or not env.is_video:
        return [], label
    intro = tr.intro if tr.intro and tr.intro.frames > 0 else None
    outro = tr.outro if tr.outro and tr.outro.frames > 0 else None
    if not (intro or outro):
        return [], label
    W, H, fps = env.W, env.H, env.fps
    norm = f"fps={fps},settb=1/{fps},setsar=1,format=yuv420p"
    chains: list[str] = []
    cur = label

    def close(k: int) -> str:
        # fecha o ramo com contagem exata (o `fps` pós-trim do ffmpeg 4.4 pode perder o último quadro)
        return f",tpad=stop_mode=clone:stop=-1,trim=end_frame={k}"

    if intro:
        i = intro.frames
        chains += [
            f"[{cur}]split[{out}i0][{out}i1]",
            f"[{out}i0]trim=end_frame={i},setpts=PTS-STARTPTS,{norm}{close(i)}[{out}ih]",
            f"[{out}i1]trim=start_frame={i},setpts=PTS-STARTPTS,{norm}{close(n - i)}[{out}ir]",
            f"color=c={intro.color}:s={W}x{H}:r={fps}:d={(i + 2) / fps:.6f},trim=end_frame={i},"
            f"setpts=PTS-STARTPTS,{norm}{close(i)}[{out}ic]",
            f"[{out}ic][{out}ih]xfade=transition={intro.type}:duration={i / fps:.6f}:offset=0[{out}ix]",
            f"[{out}ix][{out}ir]concat=n=2:v=1:a=0,{norm}{close(n)}[{out}a]",
        ]
        cur = f"{out}a"
    if outro:
        o = outro.frames
        nn = n - o
        chains += [
            f"[{cur}]split[{out}o0][{out}o1]",
            f"[{out}o0]trim=end_frame={nn},setpts=PTS-STARTPTS,{norm}{close(nn)}[{out}or]",
            f"[{out}o1]trim=start_frame={nn},setpts=PTS-STARTPTS,{norm}{close(o)}[{out}ot]",
            f"color=c={outro.color}:s={W}x{H}:r={fps}:d={(o + 2) / fps:.6f},trim=end_frame={o},"
            f"setpts=PTS-STARTPTS,{norm}{close(o)}[{out}oc]",
            f"[{out}ot][{out}oc]xfade=transition={outro.type}:duration={o / fps:.6f}:offset=0[{out}ox]",
            f"[{out}or][{out}ox]concat=n=2:v=1:a=0,{norm}{close(n)}[{out}b]",
        ]
        cur = f"{out}b"
    return chains, cur
