"""Animação de entrada/saída de elemento (V3). Catálogo contrato 3.5."""

from dataclasses import dataclass, field

from ..context import SceneEnv
from ..errors import Unsupported

# slide_*: direção do movimento (slide_up: entra por baixo subindo; sai subindo). Fora/dentro = borda da safe area.
CATALOG: frozenset[str] = frozenset(
    {"none", "fade", "zoom", "pop", "slide_left", "slide_right", "slide_up", "slide_down"}
)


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


def _clip(num: str, d: float) -> str:
    return f"min(1,max(0,({num})/{d:.4f}))"


def _pop(p: str) -> str:
    """0.6 -> 1.05 (70%) -> 1."""
    return f"if(lt({p},0.7),0.6+0.45*({p})/0.7,1.05-0.05*(({p})-0.7)/0.3)"


def _scale_expr(name: str | None, p: str, out: bool) -> str | None:
    """Fator de escala em função do progresso `p` (0..1 do efeito; na saída p corre 0 -> 1 = sumindo)."""
    q = f"(1-({p}))" if out else p
    if name == "zoom":
        return f"(0.8+0.2*{q})"
    if name == "pop":
        return f"({_pop(q)})"
    return None


def _slide_pos(name: str, rect, safe) -> tuple[str, str, str] | None:
    """(eixo, posição fora, posição dentro) do slide; None se não for slide."""
    if name == "slide_up":
        return "y", str(safe.y + safe.h), str(rect.y)  # fora: abaixo da safe area
    if name == "slide_down":
        return "y", str(safe.y - rect.h), str(rect.y)
    if name == "slide_left":
        return "x", str(safe.x + safe.w), str(rect.x)
    if name == "slide_right":
        return "x", str(safe.x - rect.w), str(rect.x)
    return None


def apply(anim, label: str, rect, start_s: float, end_s: float | None, env: SceneEnv, out: str) -> AnimOut:
    """Aplica animação ao elemento `label` (RGBA no tamanho de `rect`). `start_s`/`end_s` = janela
    em s (end None = fim da cena). Sem animação (ou só `none`): `AnimOut([], label)`.

    Tudo em função de `t` absoluto da cena (mesmo grafo em `frame` e render). Entrada em
    [start, start+d], saída em [end-d, end]; d = duration_ms limitado à metade da janela."""
    if anim is None:
        return AnimOut([], label)
    nin = anim.in_ if anim.in_ not in (None, "none") else None
    nout = anim.out if anim.out not in (None, "none") else None
    if (nin is None and nout is None) or anim.duration_ms <= 0:
        return AnimOut([], label)
    end = env.D if end_s is None else end_s
    d = min(anim.duration_ms / 1000, max(end - start_s, 0.0) / 2)
    if d <= 0:
        return AnimOut([], label)
    pin = _clip(f"t-{start_s:.4f}", d)
    pout = _clip(f"t-({end:.4f}-{d:.4f})", d)

    chains: list[str] = []
    cur = label
    n = 0

    def nxt() -> str:
        nonlocal n
        n += 1
        return f"{out}{n}"

    # fade (alfa)
    fades = []
    if nin == "fade":
        fades.append(f"fade=t=in:st={start_s:.4f}:d={d:.4f}:alpha=1")
    if nout == "fade":
        fades.append(f"fade=t=out:st={end - d:.4f}:d={d:.4f}:alpha=1")
    if fades:
        o = nxt()
        chains.append(f"[{cur}]format=rgba,{','.join(fades)}[{o}]")
        cur = o

    # escala (zoom/pop) em torno do centro do retângulo
    fs = [e for e in (_scale_expr(nin, pin, False), _scale_expr(nout, pout, True)) if e]
    scaled = bool(fs)
    if scaled:
        f = "*".join(fs)
        o = nxt()
        chains.append(
            f"[{cur}]scale=w='max(2,trunc({rect.w}*{f}/2)*2)':h='max(2,trunc({rect.h}*{f}/2)*2)':eval=frame[{o}]"
        )
        cur = o

    # posição (slide) + centralização se escalado
    x, y = str(rect.x), str(rect.y)
    moved = False
    for name, p, is_out in ((nin, pin, False), (nout, pout, True)):
        sp = _slide_pos(name, rect, env.safe) if name else None
        if sp is None:
            continue
        axis, far, near = sp
        q = p if is_out else f"(1-{p})"  # fração do caminho até "fora"
        expr = f"({near}+({far}-{near})*{q})"
        if axis == "x":
            x = expr if x == str(rect.x) else f"({x}+{expr}-{rect.x})"
        else:
            y = expr if y == str(rect.y) else f"({y}+{expr}-{rect.y})"
        moved = True
    if scaled:
        x = f"{x}+({rect.w}-overlay_w)/2"
        y = f"{y}+({rect.h}-overlay_h)/2"
        moved = True
    return AnimOut(chains, cur, f"'{x}'" if moved else "", f"'{y}'" if moved else "")
