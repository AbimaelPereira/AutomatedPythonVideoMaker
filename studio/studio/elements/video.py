"""Elemento `video`: mp4 opaco ou .mov com alfa. Toca a partir do `start` do elemento, congela o último
quadro se o arquivo for mais curto que a janela e corta se for mais longo."""

from ..context import ElementCtx, ElementOut
from ..layout import place_element
from ..paths import resolve_key
from ..timing import sec


def check(el) -> None:
    return None


def window_ms(el, dur_ms: int) -> int:
    start = int(round((el.start or 0.0) * 1000))
    end = dur_ms if el.end is None else min(int(round(el.end * 1000)), dur_ms)
    return max(end - start, 1)


def tail_chain(src: str, el, env, label: str, head: str) -> str:
    """`head` (filtros até RGBA no tamanho final) + congela/corta na janela + desloca PTS ao `start`."""
    start = el.start or 0.0
    win = sec(window_ms(el, env.dur_ms))
    return (
        f"{src}{head},tpad=stop_mode=clone:stop=-1,trim=duration={win},"
        f"setpts=PTS-STARTPTS+{start:.3f}/TB[{label}]"
    )


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    path = resolve_key(env.ctx.storage_root, el.key)
    rect = place_element(el.placement, (el.width, el.height), env.safe)
    head = f"fps={env.fps},scale={rect.w}:{rect.h},format=rgba"
    chain = tail_chain(f"[{ec.first_input}:v]", el, env, ec.label, head)
    return ElementOut([["-i", path]], [chain], rect)
