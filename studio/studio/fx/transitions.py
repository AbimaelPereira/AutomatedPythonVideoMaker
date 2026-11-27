"""Transição de entrada/saída da cena inteira (contrato D6). `frame` ignora (só mode="video")."""

from ..context import SceneEnv
from ..errors import Unsupported

# V5 acrescenta: fade_white, zoom_in, zoom_out, slide_left|right|up|down, blur
CATALOG = ("fade",)


def check(tr) -> None:
    """`tr` = RTransitions. Desabilitada ou duração 0 não valida o nome."""
    if tr.enabled and tr.type not in CATALOG:
        raise Unsupported(f"transitions.type={tr.type}")


def apply(tr, label: str, env: SceneEnv, out: str = "fd") -> tuple[list[str], str]:
    """Retorna (chains, label_saida); sem transição ativa: ([], label)."""
    if env.mode != "video" or not env.is_video or not tr.enabled or tr.duration <= 0:
        return [], label
    D = env.D
    fd = min(tr.duration, D / 2)
    c = f"[{label}]fade=t=in:st=0:d={fd:.4f},fade=t=out:st={D - fd:.4f}:d={fd:.4f}[{out}]"
    return [c], out
