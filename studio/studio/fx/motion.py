"""Motion (zoom/pan). Fundo (V1) e elemento (V3).

Expressões usam `t` (scale `eval=frame` e `crop`), tempo absoluto da cena.
"""

import math
import re
from dataclasses import dataclass

from ..context import SceneEnv
from ..errors import InvalidInput, Unsupported
from . import easing

CATALOG = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down")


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


BG_PROPS = ("zoom", "x", "y", "rotation")
ALL_PROPS = ("x", "y", "scale", "zoom", "rotation", "opacity", "blur", "reveal_x", "reveal_y")
REVEAL_MAX = 1.2
_UNIT = re.compile(r"^(-?\d+(?:\.\d+)?)(px|%|vw|vh)$")


def is_preset(motion) -> bool:
    return hasattr(motion, "type")


def convert(v, prop: str, box: tuple[float, float], W: int, H: int) -> float:
    """Valor de keyframe -> número (px/graus/multiplicador/0..1/sigma). `box` = (w, h) do retângulo."""
    if not isinstance(v, str):
        return float(v)
    m = _UNIT.match(v)
    if not m:
        raise InvalidInput(f"motion: valor mal formado {v!r}")
    n, u = float(m.group(1)), m.group(2)
    if prop in ("x", "y"):
        if u == "px":
            return n
        if u == "%":
            return n * (box[0] if prop == "x" else box[1]) / 100
        return n * (W if u == "vw" else H) / 100
    if prop in ("scale", "zoom", "opacity") and u == "%":
        return n / 100
    if prop == "blur" and u == "px":
        return n
    raise InvalidInput(f"motion: unidade {u} inválida em {prop}")


def check(motion, D: float | None = None, background: bool = False) -> None:
    """`motion` = RMotion | None. Preset fora do catálogo / easing fora do catálogo / blur animado -> 5;
    estrutura inválida (props do fundo, `t` fora de [0, D], unidade) -> 2."""
    if motion is None:
        return
    if is_preset(motion):
        if motion.type not in CATALOG:
            raise Unsupported(f"motion.type={motion.type}")
        return
    if background and motion.visible is not None:
        raise InvalidInput("motion.visible não existe no fundo")
    for prop in ALL_PROPS:
        tr = getattr(motion.tracks, prop)
        if tr is None:
            continue
        if background and prop not in BG_PROPS:
            raise InvalidInput(f"motion do fundo não aceita {prop}")
        for k in tr.keys:
            if D is not None and k.t > D + 1e-6:
                raise InvalidInput(f"motion.{prop}: t={k.t} fora de [0, {D}]")
            v = convert(k.v, prop, (1, 1), 1, 1)
            if prop.startswith("reveal_") and not 0 <= v <= REVEAL_MAX:
                raise InvalidInput(f"motion.{prop}: valor {v} fora de [0, {REVEAL_MAX}]")
        if tr.loop is not None and tr.loop.to < tr.loop.from_:
            raise InvalidInput(f"motion.{prop}.loop: to < from")
        for k in tr.keys:
            if k.ease not in easing.CATALOG:
                raise Unsupported(f"easing={k.ease}")
        if prop == "blur" and len({str(k.v) for k in tr.keys}) > 1:
            raise Unsupported("blur animado")


def _n(x: float) -> str:
    return f"({x:.6f})" if x < 0 else f"{x:.6f}"


def track_expr(keys: list[tuple[float, float, str]], tvar: str = "t", loop=None) -> str:
    """Expressão ffmpeg de uma track `[(t, v, ease)]` (v numérico). Antes do 1º vale o 1º; depois do
    último, o último. `loop` (period, from, to): t' = from + mod(t - from, period) em [from, to]."""
    if len({v for _, v, _ in keys}) == 1:
        return _n(keys[0][1])
    tv = tvar
    if loop is not None:
        per, lf, lt_ = loop
        tv = (f"if(lt({tvar},{_n(lf)}),{tvar},if(lte({tvar},{_n(lt_)}),"
              f"{_n(lf)}+mod({tvar}-{_n(lf)},{_n(per)}),{tvar}))")
    out = _n(keys[-1][1])
    for i in range(len(keys) - 2, -1, -1):
        (t0, v0, e), (t1, v1, _) = keys[i], keys[i + 1]
        if v0 == v1:
            seg = _n(v0)
        else:
            p = f"min(1,max(0,({tv}-{_n(t0)})/{_n(t1 - t0)}))"
            seg = f"({_n(v0)}+{_n(v1 - v0)}*{easing.expr(e, p)})"
        out = f"if(lt({tv},{_n(t1)}),{seg},{out})"
    return out


def _prop_expr(motion, prop, box, W, H, tvar="t") -> str | None:
    tr = getattr(motion.tracks, prop)
    if tr is None:
        return None
    keys = [(k.t, convert(k.v, prop, box, W, H), k.ease) for k in tr.keys]
    lp = None if tr.loop is None else (tr.loop.period, tr.loop.from_, tr.loop.to)
    return track_expr(keys, tvar, lp)


def _settled_at(motion, prop: str, box: tuple[float, float], W: int, H: int, identity) -> float | None:
    """Instante (s) a partir do qual a track `prop` fica fixa num valor `v` com `identity(v)` (o `geq` vira
    identidade: opacidade 1; revelação cobrindo o raster todo). None se não vale (sem track, loop, chaves fora
    de ordem, valor final que não é identidade). Depois da última chave `track_expr` mantém o valor final."""
    tr = getattr(motion.tracks, prop)
    if tr is None or tr.loop is not None or not tr.keys:
        return None
    ts = [k.t for k in tr.keys]
    if ts != sorted(ts):
        return None
    last = tr.keys[-1]
    return last.t if identity(convert(last.v, prop, box, W, H)) else None


def _enable_until(t_end: float | None, fps: int) -> str:
    """`enable` do `geq` que vira identidade depois de `t_end` (+1 quadro de folga); "" = sempre ligado."""
    return "" if t_end is None else f":enable='lte(t,{t_end + 1 / fps:.6f})'"


def _is_const(e: str | None, val: float) -> bool:
    return e is None or e == _n(val)


def _bg_tracks(motion, label: str, W: int, H: int, out: str) -> tuple[list[str], str]:
    z = _prop_expr(motion, "zoom", (W, H), W, H)
    dx = _prop_expr(motion, "x", (W, H), W, H)
    dy = _prop_expr(motion, "y", (W, H), W, H)
    rot = _prop_expr(motion, "rotation", (W, H), W, H)
    chains: list[str] = []
    cur = label
    n = 0

    def nxt() -> str:
        nonlocal n
        n += 1
        return f"{out}{n}"

    if not _is_const(z, 1.0):
        zz = f"max(1,{z})"
        sw, sh = f"trunc({W}*{zz}/2)*2", f"trunc({H}*{zz}/2)*2"
        px = f"-({dx})" if not _is_const(dx, 0.0) else "0"
        py_ = f"-({dy})" if not _is_const(dy, 0.0) else "0"
        cx = f"trunc(max(0,min({sw}-{W},({sw}-{W})/2+({px})))/2)*2"
        cy = f"trunc(max(0,min({sh}-{H},({sh}-{H})/2+({py_})))/2)*2"
        o = nxt()
        chains.append(f"[{cur}]scale=w='{sw}':h='{sh}':eval=frame,crop={W}:{H}:'{cx}':'{cy}',setsar=1[{o}]")
        cur = o
    if not _is_const(rot, 0.0):
        a = f"(({rot})*PI/180)"
        m = max(H / W, W / H)
        k = f"(abs(cos({a}))+{m:.6f}*abs(sin({a})))"
        sw, sh = f"trunc({W}*{k}/2)*2", f"trunc({H}*{k}/2)*2"
        o = nxt()
        chains.append(
            f"[{cur}]rotate=a='{a}':ow={W}:oh={H}:c=black,scale=w='{sw}':h='{sh}':eval=frame,"
            f"crop={W}:{H}:'trunc(({sw}-{W})/4)*2':'trunc(({sh}-{H})/4)*2',setsar=1[{o}]"
        )
        cur = o
    return chains, cur


def apply_background(motion, label: str, env: SceneEnv, out: str = "mo") -> tuple[list[str], str]:
    """Motion do fundo. Retorna (chains, label_saida); sem motion devolve ([], label)."""
    if motion is None:
        return [], label
    if not is_preset(motion):
        return _bg_tracks(motion, label, env.W, env.H, out)
    return _chains(motion, label, env.W, env.H, env.D, out)


def apply_element(motion, label: str, rect, env: SceneEnv, out: str) -> tuple[list[str], str]:
    """Motion preset de elemento, aplicado no elemento já escalado (RGBA `rect.w x rect.h`), dentro do seu
    retângulo (mesmas expressões do fundo, progresso `t/D` da cena). Retorna (chains, label_saida)."""
    if motion is None:
        return [], label
    return _chains(motion, f"{label}", rect.w, rect.h, env.D, out, "ceil")


@dataclass
class MotionOut:
    chains: list[str]
    label: str
    rect: object  # retângulo (virtual) do rótulo de saída: canvas em escala 1, centrado no rect original
    scale: str | None = None  # expressão da track `scale` (aplicada depois da animação)
    dx: str = ""
    dy: str = ""
    visible: tuple[float, float] | None = None


def element_motion(motion, label: str, rect, env: SceneEnv, out: str, reveal_box=None) -> MotionOut:
    """Motion de elemento (preset ou tracks). Ordem: zoom -> reveal -> rotation -> blur -> opacity [-> animation
    -> scale, ver `scale_chain`] -> overlay (x/y/enable). Presets seguem o caminho antigo.
    `reveal_box` = (x, y, w, h) da caixa nominal dentro do raster (default: o raster todo); `reveal_x/y` = fração
    da caixa (borda de recorte a x + v*w da esquerda / y + v*h do topo; `geq` no alfa com `T`)."""
    from ..layout import Rect

    if motion is None:
        return MotionOut([], label, rect)
    if is_preset(motion):
        c, lab = apply_element(motion, label, rect, env, out)
        return MotionOut(c, lab, rect)
    W, H = env.W, env.H
    box = (rect.w, rect.h)
    ex = {p: _prop_expr(motion, p, box, W, H, "t") for p in ALL_PROPS}
    chains: list[str] = []
    cur = label
    n = 0

    def nxt() -> str:
        nonlocal n
        n += 1
        return f"{out}{n}"

    cw, ch = rect.w, rect.h
    z = ex["zoom"]
    if not _is_const(z, 1.0):
        zz = f"max(1,{z})"
        sw, sh = f"ceil({cw}*{zz}/2)*2", f"ceil({ch}*{zz}/2)*2"
        o = nxt()
        chains.append(
            f"[{cur}]scale=w='{sw}':h='{sh}':eval=frame,"
            f"crop={cw}:{ch}:'trunc(({sw}-{cw})/4)*2':'trunc(({sh}-{ch})/4)*2',setsar=1[{o}]"
        )
        cur = o
    rx, ry = (_prop_expr(motion, p, box, W, H, "T") for p in ("reveal_x", "reveal_y"))
    conds = []
    bx, by, bw, bh = reveal_box or (0, 0, cw, ch)
    if not _is_const(rx, 1.0):
        conds.append(f"gt({rx},0)*lt(X,{bx}+{bw}*({rx}))")
    if not _is_const(ry, 1.0):
        conds.append(f"gt({ry},0)*lt(Y,{by}+{bh}*({ry}))")
    if conds:
        # depois que as bordas cobrem o raster todo (bx + bw*v >= cw), o geq é identidade (salvo a última linha/coluna, ver CLAUDE.md): `enable` o desliga
        ends = []
        if not _is_const(rx, 1.0):
            ends.append(_settled_at(motion, "reveal_x", box, W, H, lambda v: v > 0 and bx + bw * v >= cw))
        if not _is_const(ry, 1.0):
            ends.append(_settled_at(motion, "reveal_y", box, W, H, lambda v: v > 0 and by + bh * v >= ch))
        en = _enable_until(None if any(e is None for e in ends) else max(ends), env.fps)
        o = nxt()
        chains.append(
            f"[{cur}]format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
            f"a='alpha(X,Y)*({'*'.join(conds)})'{en},format=rgba[{o}]"
        )
        cur = o
    rot = ex["rotation"]
    if not _is_const(rot, 0.0):
        d = int(math.ceil(math.hypot(cw, ch) / 2)) * 2
        o = nxt()
        chains.append(f"[{cur}]format=rgba,rotate=a='(({rot})*PI/180)':ow={d}:oh={d}:c=0x00000000[{o}]")
        cur, cw, ch = o, d, d
    bl = ex["blur"]
    if not _is_const(bl, 0.0):
        sigma = float(bl.strip("()"))
        if sigma > 0:
            # margem transparente de 3 sigma para a borda decair (o canvas cresce; `vrect` desloca o overlay em -m).
            # Blur com alfa pré-multiplicado: sem isso o preto transparente da margem escurece a borda.
            m = int(math.ceil(3 * sigma))
            o = nxt()
            chains.append(
                f"[{cur}]format=rgba,pad=iw+{2 * m}:ih+{2 * m}:{m}:{m}:color=0x00000000,format=gbrap,"
                f"premultiply=inplace=1,gblur=sigma={sigma:.4f},unpremultiply=inplace=1,format=rgba[{o}]"
            )
            cur, cw, ch = o, cw + 2 * m, ch + 2 * m
    tr = motion.tracks.opacity
    if tr is not None and not _is_const(ex["opacity"], 1.0):
        o = nxt()
        keys = [(k.t, convert(k.v, "opacity", box, W, H), k.ease) for k in tr.keys]
        vals = [v for _, v, _ in keys]
        if len(set(vals)) == 1:
            chains.append(f"[{cur}]format=rgba,colorchannelmixer=aa={max(0, min(1, vals[0])):.4f}[{o}]")
        elif tr.loop is None and len(keys) == 2 and keys[0][2] == "linear" and sorted(vals) == [0, 1]:
            (t0, v0, _), (t1, _, _) = keys
            kind = "in" if v0 == 0 else "out"
            chains.append(f"[{cur}]format=rgba,fade=t={kind}:st={t0:.4f}:d={t1 - t0:.4f}:alpha=1[{o}]")
        else:
            ge = _prop_expr(motion, "opacity", box, W, H, "T")
            en = _enable_until(_settled_at(motion, "opacity", box, W, H, lambda v: v == 1.0), env.fps)
            chains.append(
                f"[{cur}]format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
                f"a='alpha(X,Y)*min(1,max(0,{ge}))'{en},format=rgba[{o}]"
            )
        cur = o
    vis = None if motion.visible is None else (motion.visible.from_, motion.visible.to)
    vrect = Rect(rect.x + (rect.w - cw) // 2, rect.y + (rect.h - ch) // 2, cw, ch)
    sc = ex["scale"]
    return MotionOut(
        chains, cur, vrect, None if _is_const(sc, 1.0) else sc,
        "" if _is_const(ex["x"], 0.0) else ex["x"], "" if _is_const(ex["y"], 0.0) else ex["y"], vis,
    )


def scale_chain(mo: MotionOut, label: str, out: str) -> tuple[list[str], str]:
    """Track `scale` (transborda, em torno do centro): depois da animação (escalas uniformes comutam)."""
    if mo.scale is None:
        return [], label
    s = f"max(0.01,{mo.scale})"
    w, h = mo.rect.w, mo.rect.h
    return [f"[{label}]scale=w='max(2,trunc({w}*{s}/2)*2)':h='max(2,trunc({h}*{s}/2)*2)':eval=frame[{out}]"], out


def element_supported(motion) -> bool:
    return True
