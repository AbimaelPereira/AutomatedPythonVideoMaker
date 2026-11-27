"""Catálogo de misturas da emenda entre cenas (contrato studio-junctions 3.2/3.4).

Nomes = transições do filtro `xfade` do ffmpeg. Usado por `render-junction` e por `check_supported`.
"""

from ..errors import Unsupported

CATALOG = ("fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
           "slideup", "slidedown", "circleopen", "smoothleft")


def check(jtype: str) -> None:
    if jtype not in CATALOG:
        raise Unsupported(f"junction.type={jtype}")


def apply(jtype: str, frames: int, fps: int, a: str = "a", b: str = "b", out: str = "j") -> list[str]:
    """Chain xfade com offset 0 e duração T/fps; `[a]` e `[b]` já com T quadros cada."""
    return [f"[{a}][{b}]xfade=transition={jtype}:duration={frames / fps:.6f}:offset=0[{out}]"]
