"""Filtros de cena (V4): aplicados sobre fundo + elementos, antes da transição e da legenda."""

from ..context import SceneEnv
from ..errors import Unsupported


CATALOG: dict[str, str] = {
    "grayscale": "hue=s=0",
    "sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
    "vignette": "vignette=angle=PI/4",
    "blur": "gblur=sigma=6",
    "contrast": "eq=contrast=1.25:saturation=1.1",
    "warm": "colorbalance=rs=.12:gs=.02:bs=-.12:rm=.1:bm=-.1",
    "cold": "colorbalance=rs=-.12:bs=.12:rm=-.1:bm=.1",
    # seed fixa + allf=t: ruído determinístico (golden estável)
    "grain": "noise=alls=18:allf=t:all_seed=7",
}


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
