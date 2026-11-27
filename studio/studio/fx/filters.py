"""Filtros de cena (V4): aplicados sobre fundo + elementos, antes da transição e da legenda."""

from ..context import SceneEnv
from ..errors import Unsupported

# V4: nome -> trecho de filtro ffmpeg (grayscale, sepia, vignette, blur, contrast, warm, cold, grain)
CATALOG: dict[str, str] = {}


def check(names: list[str] | None) -> None:
    for n in names or []:
        if n not in CATALOG:
            raise Unsupported(f"scene.filters: {n}")


def apply(names: list[str] | None, label: str, env: SceneEnv, out: str = "flt") -> tuple[list[str], str]:
    """Aplica na ordem da lista. Lista vazia/None: ([], label). V4 implementa."""
    if not names:
        return [], label
    chain = ",".join(CATALOG[n] for n in names)
    return [f"[{label}]{chain}[{out}]"], out
