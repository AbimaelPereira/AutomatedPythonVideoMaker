"""Motion (zoom/pan). Fundo (V1) e elemento (V3).

Expressões usam `t` (scale `eval=frame` e `crop`), tempo absoluto da cena.
"""

from ..context import SceneEnv
from ..errors import Unsupported

CATALOG = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down")


def check(motion) -> None:
    """`motion` = RMotion | None. Nome fora do catálogo -> 5."""
    if motion is not None and motion.type not in CATALOG:
        raise Unsupported(f"motion.type={motion.type}")


def _chains(motion, label: str, W: int, H: int, D: float, out: str, rnd: str = "trunc") -> tuple[list[str], str]:
    inten = 0.1 if motion.intensity is None else motion.intensity
    p = f"min(1,max(0,t/{D:.4f}))"
    i_ = f"{inten:.4f}"
    if motion.type in ("zoom_in", "zoom_out"):
        z = f"(1+{i_}*{p})" if motion.type == "zoom_in" else f"(1+{i_}*(1-{p}))"
        # Offset central pelo tamanho da expressão (in_w fica fixo no crop). No fundo (yuv420p) o crop
        # arredonda x/y para par, mas no `frame` (saída rgb) o negociador de formatos pode cortar em rgb24
        # (sem arredondar): 1px de diferença entre `frame` e render. O offset já sai par, então os dois
        # modos cortam no mesmo lugar. (format=yuv420p entre scale e crop zera o offset: não usar.)
        if rnd == "trunc":
            cx = f"trunc(({rnd}({W}*{z}/2)*2-{W})/4)*2"
            cy = f"trunc(({rnd}({H}*{z}/2)*2-{H})/4)*2"
            fmt = ""
        else:
            cx, cy, fmt = f"({rnd}({W}*{z}/2)*2-{W})/2", f"({rnd}({H}*{z}/2)*2-{H})/2", ""
        c = (
            f"[{label}]scale=w='{rnd}({W}*{z}/2)*2':h='{rnd}({H}*{z}/2)*2':eval=frame,{fmt}"
            f"crop={W}:{H}:'{cx}':'{cy}',setsar=1[{out}]"
        )
    else:
        bw, bh = int(W * (1 + inten) / 2) * 2, int(H * (1 + inten) / 2) * 2
        bw, bh = max(bw, W), max(bh, H)
        xe, ye = f"(in_w-{W})/2", f"(in_h-{H})/2"  # scale estático: in_w = bw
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


def apply_background(motion, label: str, env: SceneEnv, out: str = "mo") -> tuple[list[str], str]:
    """Motion do fundo. Retorna (chains, label_saida); sem motion devolve ([], label)."""
    if motion is None:
        return [], label
    return _chains(motion, label, env.W, env.H, env.D, out)


def apply_element(motion, label: str, rect, env: SceneEnv, out: str) -> tuple[list[str], str]:
    """Motion de elemento, aplicado no elemento já escalado (RGBA `rect.w x rect.h`), dentro do seu
    retângulo (mesmas expressões do fundo, progresso `t/D` da cena). Retorna (chains, label_saida)."""
    if motion is None:
        return [], label
    return _chains(motion, f"{label}", rect.w, rect.h, env.D, out, "ceil")


def element_supported(motion) -> bool:
    return True
