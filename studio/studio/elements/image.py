"""Elemento `image`: PNG/JPG em loop pela duração da cena, escalado ao retângulo do placement."""

from ..context import ElementCtx, ElementOut
from ..layout import place_element
from ..paths import resolve_key
from ..timing import sec


def check(el) -> None:
    return None


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    path = resolve_key(env.ctx.storage_root, el.key)
    rect = place_element(el.placement, (el.width, el.height), env.safe)
    inputs = [["-loop", "1", "-framerate", str(env.fps), "-t", sec(env.dur_ms), "-i", path]]
    chain = f"[{ec.first_input}:v]format=rgba,scale={rect.w}:{rect.h}[{ec.label}]"
    return ElementOut(inputs, [chain], rect)
