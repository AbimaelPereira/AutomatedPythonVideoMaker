"""Motion (zoom/pan). Fundo: implementado (V1). Elemento: V3.

Expressões usam `t` (scale `eval=frame` e `crop`), tempo absoluto da cena.
"""

from ..context import SceneEnv
from ..errors import Unsupported

CATALOG = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down")


def check(motion) -> None:
    """`motion` = RMotion | None. Nome fora do catálogo -> 5."""
    if motion is not None and motion.type not in CATALOG:
        raise Unsupported(f"motion.type={motion.type}")


def apply_background(motion, label: str, env: SceneEnv, out: str = "mo") -> tuple[list[str], str]:
    """Motion do fundo. Retorna (chains, label_saida); sem motion devolve ([], label)."""
    if motion is None:
        return [], label
    W, H, D = env.W, env.H, env.D
    inten = 0.1 if motion.intensity is None else motion.intensity
    p = f"min(1,max(0,t/{D:.4f}))"
    i_ = f"{inten:.4f}"
    if motion.type in ("zoom_in", "zoom_out"):
        z = f"(1+{i_}*{p})" if motion.type == "zoom_in" else f"(1+{i_}*(1-{p}))"
        c = (
            f"[{label}]scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame,"
            f"crop={W}:{H}:'(in_w-{W})/2':'(in_h-{H})/2'[{out}]"
        )
    else:
        bw, bh = int(W * (1 + inten) / 2) * 2, int(H * (1 + inten) / 2) * 2
        xe, ye = f"(in_w-{W})/2", f"(in_h-{H})/2"
        if motion.type == "pan_left":
            xe = f"(in_w-{W})*{p}"
        elif motion.type == "pan_right":
            xe = f"(in_w-{W})*(1-{p})"
        elif motion.type == "pan_up":
            ye = f"(in_h-{H})*{p}"
        else:
            ye = f"(in_h-{H})*(1-{p})"
        c = f"[{label}]scale={bw}:{bh},crop={W}:{H}:'{xe}':'{ye}'[{out}]"
    return [c], out


def apply_element(motion, label: str, rect, env: SceneEnv, out: str) -> tuple[list[str], str]:
    """Motion de elemento, aplicado no elemento já escalado (RGBA `rect.w x rect.h`), dentro do seu
    retângulo. V3 implementa. Retorna (chains, label_saida); `([], label)` = sem efeito."""
    return [], label


def element_supported(motion) -> bool:
    """V3 troca por True quando `apply_element` estiver implementado."""
    return False
