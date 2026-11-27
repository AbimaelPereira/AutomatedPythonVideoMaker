"""Animação de entrada/saída de elemento (V3). Catálogo contrato 3.5."""

from dataclasses import dataclass, field

from ..context import SceneEnv
from ..errors import Unsupported

# V3 preenche com: fade, zoom, pop, slide_left, slide_right, slide_up, slide_down, none
CATALOG: frozenset[str] = frozenset({"none"})


def check(anim) -> None:
    """`anim` = RElAnimation | None (campos `in_`, `out`, `duration_ms`). Nome fora do catálogo -> 5."""
    if anim is None:
        return
    for name in (anim.in_, anim.out):
        if name is not None and name not in CATALOG:
            raise Unsupported(f"animation={name}")


@dataclass
class AnimOut:
    chains: list[str] = field(default_factory=list)  # trechos entre o elemento e o overlay
    label: str = ""  # rótulo RGBA do elemento animado
    x: str = ""  # expressão x do overlay (vazio = rect.x)
    y: str = ""  # expressão y do overlay (vazio = rect.y)


def apply(anim, label: str, rect, start_s: float, end_s: float | None, env: SceneEnv, out: str) -> AnimOut:
    """Aplica animação ao elemento `label` (RGBA no tamanho de `rect`). `start_s`/`end_s` = janela
    em s (end None = fim da cena). Sem animação (ou só `none`): `AnimOut([], label)`. V3 implementa."""
    return AnimOut([], label)
