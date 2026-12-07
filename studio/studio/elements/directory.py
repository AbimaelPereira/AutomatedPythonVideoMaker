"""Elemento `directory`: segmentos concatenados (mesma regra do fundo), no retângulo do placement."""

from ..context import ElementCtx, ElementOut
from ..layout import place_element
from ..segments import Seg, focus_tuple, segments_chain
from .video import tail_chain


def check(el) -> None:
    return None


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    first = el.segments[0]
    rect = place_element(el.placement, (first.width or env.W, first.height or env.H), env.safe)
    segs = [Seg(s.key, s.kind, s.start_ms, s.duration_ms, s.loop, focus_tuple(s.focus))
            for s in el.segments]
    inputs: list[list[str]] = []

    def add_input(args: list[str]) -> int:
        inputs.append(args)
        return ec.first_input + len(inputs) - 1

    chains = segments_chain(segs, env.ctx, env.fps, (rect.w, rect.h), add_input,
                            f"{ec.prefix}c", prefix=f"{ec.prefix}s")
    chains.append(tail_chain(f"[{ec.prefix}c]", el, env, ec.label, "format=rgba"))
    return ElementOut(inputs, chains, rect)
