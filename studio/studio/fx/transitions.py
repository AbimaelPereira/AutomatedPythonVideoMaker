"""Transição de entrada/saída da cena inteira contra cor (contrato D6). `frame` ignora (só mode="video").

Cada tipo age nos primeiros e nos últimos `fd = min(duration, D/2)` segundos. Progresso:
`pe` = 1 -> 0 na entrada, `px` = 0 -> 1 na saída (0 fora da janela). Cada lado só age se
`tr.in_` / `tr.out` forem verdadeiros (lado com emenda ativa não tem transição de cor).
- fade / fade_white: cena emerge de / some para preto / branco.
- zoom_in: entrada cresce de 0.7x a 1x, saída cresce de 1x a 1.3x (sobre preto, com fade).
- zoom_out: entrada encolhe de 1.3x a 1x, saída de 1x a 0.7x (sobre preto, com fade).
- slide_left|right|up|down: cena entra pelo lado oposto à direção e sai pela direção (sobre preto).
- blur: cena entra e sai desfocada (gblur sigma 24, mistura linear pelo progresso).
"""

from ..context import SceneEnv
from ..errors import Unsupported

CATALOG = ("fade", "fade_white", "zoom_in", "zoom_out", "slide_left", "slide_right", "slide_up", "slide_down", "blur")

ZOOM = 0.3
BLUR_SIGMA = 24


def check(tr) -> None:
    """`tr` = RTransitions. Desabilitada ou duração 0 não valida o nome."""
    if tr.enabled and tr.type not in CATALOG:
        raise Unsupported(f"transitions.type={tr.type}")


def apply(tr, label: str, env: SceneEnv, out: str = "fd") -> tuple[list[str], str]:
    """Retorna (chains, label_saida); sem transição ativa: ([], label)."""
    if env.mode != "video" or not env.is_video or not tr.enabled or tr.duration <= 0:
        return [], label
    tin, tout = tr.in_, tr.out
    if not (tin or tout):
        return [], label
    W, H, D, fps = env.W, env.H, env.D, env.fps
    fd = min(tr.duration, D / 2)
    ty = tr.type
    pe = f"max(0,1-t/{fd:.4f})" if tin else "0"
    px = f"max(0,(t-{D - fd:.4f})/{fd:.4f})" if tout else "0"
    base = f"{out}_bg"

    def fade_chain(col: str = "") -> str:
        parts = ([f"fade=t=in:st=0:d={fd:.4f}{col}"] if tin else []) + \
                ([f"fade=t=out:st={D - fd:.4f}:d={fd:.4f}{col}"] if tout else [])
        return ",".join(parts)

    fades = fade_chain()

    def black() -> str:
        return f"color=c=black:s={W}x{H}:r={fps}:d={D:.4f},setsar=1[{base}]"

    if ty in ("fade", "fade_white"):
        col = ":c=white" if ty == "fade_white" else ""
        return [f"[{label}]{fade_chain(col)}[{out}]"], out

    if ty in ("zoom_in", "zoom_out"):
        z = f"(1-{ZOOM}*{pe}+{ZOOM}*{px})" if ty == "zoom_in" else f"(1+{ZOOM}*{pe}-{ZOOM}*{px})"
        return [
            black(),
            f"[{label}]scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame,{fades}[{out}_s]",
            f"[{base}][{out}_s]overlay=x='(main_w-overlay_w)/2':y='(main_h-overlay_h)/2':"
            f"eval=frame:shortest=1,format=yuv420p[{out}]",
        ], out

    if ty.startswith("slide_"):
        d = ty[6:]
        # left/up: entra por direita/baixo (+) e sai por esquerda/cima (-); right/down: inverso
        sgn = {"left": 1, "up": 1, "right": -1, "down": -1}[d]
        horiz = d in ("left", "right")
        off = f"({sgn}*{W if horiz else H}*({pe}-{px}))"
        x, y = (off, "0") if horiz else ("0", off)
        return [
            black(),
            f"[{base}][{label}]overlay=x='{x}':y='{y}':eval=frame:shortest=1,format=yuv420p[{out}]",
        ], out

    # blur
    ke = f"max(0,1-T/{fd:.4f})" if tin else "0"
    kx = f"max(0,(T-{D - fd:.4f})/{fd:.4f})" if tout else "0"
    k = f"min(1,max({ke},{kx}))"
    return [
        f"[{label}]split[{out}_a][{out}_b]",
        f"[{out}_b]gblur=sigma={BLUR_SIGMA}[{out}_g]",
        f"[{out}_a][{out}_g]blend=all_expr='A*(1-{k})+B*{k}'[{out}]",
    ], out
