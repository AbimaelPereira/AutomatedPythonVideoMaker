"""Transições de câmera (contrato 2026-12-02-whip-text-reveal 2/3.4): whip x4, zoom_in_through, zoom_out, diagonal.

Composição por quadro: `plan` calcula (Python puro, sem ffmpeg) os parâmetros constantes de cada um dos T
quadros de saída; `chains` monta o grafo (um ramo por quadro: `trim` de 1 quadro de A e/ou B -> escala/rotação/
blur/alfa -> overlay -> `concat=n=T`). Modelo de tempo (dentro dos mesmos T quadros): saída de A em E=round(0.6T)
quadros (`in_*`), entrada de B em I=round(0.6T) quadros (`out_cubic`) terminando em T; sobreposição E+I-T (B por
cima de A, exceto `zoom_out`). `flash_frames` F: quadros brancos no centro da sobreposição (substituem a composição).
"""

import math
from dataclasses import dataclass

from ..errors import InvalidInput, Unsupported
from . import easing

CATALOG = ("whip_up", "whip_down", "whip_left", "whip_right", "zoom_in_through", "zoom_out", "diagonal")
MAX_FRAMES = 60
MAX_RADIUS = 80.0
_DIRS = {"whip_up": (0, -1), "whip_down": (0, 1), "whip_left": (-1, 0), "whip_right": (1, 0)}


@dataclass
class FrameSpec:
    i: int
    a: dict | None  # {dx, dy, scale, rot, blur, angle, alpha, prev_scale} ou None
    b: dict | None
    flash: bool = False


def _layer(dx=0.0, dy=0.0, scale=1.0, rot=0.0, blur=0.0, angle=None, alpha=1.0, prev_scale=None) -> dict:
    return {"dx": dx, "dy": dy, "scale": scale, "rot": rot, "blur": blur, "angle": angle, "alpha": alpha,
            "prev_scale": scale if prev_scale is None else prev_scale}


def split_frames(T: int) -> tuple[int, int]:
    e = int(0.6 * T + 0.5)
    return e, e


def validate(T: int, flash: int) -> None:
    if T < 4 or T < 2 * flash + 2:
        raise InvalidInput(f"transição custom com T={T} e flash_frames={flash}: exige T >= 4 e T >= 2F+2")
    if T > MAX_FRAMES:
        raise InvalidInput(f"transição custom com T={T} > {MAX_FRAMES}")


def plan(ttype: str, T: int, fps: int, W: int, H: int, flash: int = 0) -> list[FrameSpec]:
    """Parâmetros por quadro. `fps` não altera a curva (tudo em quadros); fica na assinatura do contrato."""
    if ttype not in CATALOG:
        raise Unsupported(f"transitions.type={ttype}")
    validate(T, flash)
    E, I = split_frames(T)
    fs = max(0, (T - I + E - flash) // 2)  # início do flash: centro da sobreposição
    frames: list[FrameSpec] = []

    def ea(k: int) -> float:  # progresso eased de A no quadro k (k=-1 -> 0)
        return easing.py("in_expo" if ttype == "zoom_in_through" else "in_cubic", (k + 1) / E)

    def ob(j: int) -> float:  # progresso eased de B no seu j-ésimo quadro (j=-1 -> 0)
        return easing.py("out_cubic", (j + 1) / I)

    def a_layer(k: int) -> dict:
        e, e0 = ea(k), ea(k - 1)
        if ttype in _DIRS:
            ux, uy = _DIRS[ttype]
            dx, dy = ux * W * e, uy * H * e
            sp = math.hypot(dx - ux * W * e0, dy - uy * H * e0)
            return _layer(dx, dy, blur=min(MAX_RADIUS, sp * 0.5), angle=0 if ux else 90)
        if ttype == "diagonal":
            dx, dy = 0.8 * W * e, -0.8 * H * e
            sp = math.hypot(dx - 0.8 * W * e0, dy + 0.8 * H * e0)
            return _layer(dx, dy, 1 + 0.1 * e, 4 * e, min(MAX_RADIUS, sp * 0.5), 45)
        if ttype == "zoom_in_through":
            s, s0 = 1 + e, 1 + e0
            return _layer(scale=s, blur=abs(s - s0), prev_scale=s0)
        n = min(3, E)  # zoom_out
        alpha = 1.0 if k < E - n else 1 - (k - (E - n) + 1) / n
        return _layer(scale=1 - 0.22 * e, alpha=max(0.0, alpha))

    def b_layer(j: int) -> dict:
        o, o0 = ob(j), ob(j - 1)
        last = j == I - 1
        if ttype in _DIRS:
            ux, uy = _DIRS[ttype]
            dx, dy = -ux * W * (1 - o), -uy * H * (1 - o)
            sp = math.hypot(dx - (-ux * W * (1 - o0)), dy - (-uy * H * (1 - o0)))
            return _layer(dx, dy, blur=0.0 if last else min(MAX_RADIUS, sp * 0.5), angle=0 if ux else 90)
        if ttype == "diagonal":
            dx, dy = -0.8 * W * (1 - o), 0.8 * H * (1 - o)
            sp = math.hypot(dx + 0.8 * W * (1 - o0), dy - 0.8 * H * (1 - o0))
            return _layer(dx, dy, 1 + 0.1 * (1 - o), -4 * (1 - o), 0.0 if last else min(MAX_RADIUS, sp * 0.5), 45)
        if ttype == "zoom_in_through":
            s, s0 = 1 + 0.25 * (1 - o), 1 + 0.25 * (1 - o0)
            return _layer(scale=s, blur=0.0 if last else abs(s - s0), alpha=min(1.0, (j + 1) / 3), prev_scale=s0)
        return _layer(scale=1 + 0.08 * (1 - o))  # zoom_out

    for i in range(T):
        if fs <= i < fs + flash:
            frames.append(FrameSpec(i, None, None, True))
            continue
        a = a_layer(i) if i < E else None
        j = i - (T - I)
        b = b_layer(j) if j >= 0 else None
        if ttype == "zoom_out" and b is None:
            b = b_layer(-1) | {"scale": 1.08}  # fundo = B parado antes de entrar
        if a is None and b is None:  # sem lacuna no modelo (E+I >= T); rede de segurança
            a = _layer()
        frames.append(FrameSpec(i, a, b, False))
    return frames


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def _scale_f(W: int, H: int, s: float, crop: bool) -> tuple[str, int, int]:
    cw, ch = _even(W * s), _even(H * s)
    if abs(s - 1) < 1e-9:
        return "", W, H
    f = f"scale=w={cw}:h={ch}:flags=bicubic"
    if crop:
        return f + f",crop={W}:{H}:{(cw - W) // 2}:{(ch - H) // 2}", W, H
    return f, cw, ch


def _layer_chains(src: str, L: dict, W: int, H: int, crop: bool, out: str) -> tuple[list[str], tuple[int, int]]:
    """Camada RGBA a partir de `[src]` (1 quadro). Devolve (chains, (largura, altura) da camada)."""
    cs: list[str] = []
    if L["angle"] is None and L["blur"] > 1e-6:  # blur radial: mix de 4 cópias entre a escala anterior e a atual
        names = [f"{out}r{k}" for k in range(4)]
        cs.append(f"[{src}]format=rgba,split=4" + "".join(f"[{n}]" for n in names))
        for k, n in enumerate(names):
            sc = max(1.0, L["scale"] + (L["prev_scale"] - L["scale"]) * k / 3)
            f, _, _ = _scale_f(W, H, sc, True)
            cs.append(f"[{n}]{f or 'null'}[{n}s]")
        cs.append("".join(f"[{n}s]" for n in names) + f"mix=inputs=4[{out}m]")
        f, lw, lh = f"[{out}m]format=rgba", W, H
    else:
        f = f"[{src}]format=rgba"
        if L["angle"] is not None and L["blur"] >= 1.0:
            f += f",dblur=angle={L['angle']}:radius={min(MAX_RADIUS, L['blur']):.3f}"
        sf, lw, lh = _scale_f(W, H, max(L["scale"], 1.0) if crop else L["scale"], crop)
        if sf:
            f += "," + sf
    if abs(L["rot"]) > 1e-9:
        f += f",rotate=a={math.radians(L['rot']):.6f}:ow={lw}:oh={lh}:c=0x00000000"
    if L["alpha"] < 1 - 1e-9:
        f += f",colorchannelmixer=aa={max(0.0, L['alpha']):.4f}"
    cs.append(f"{f}[{out}]")
    return cs, (lw, lh)


def chains(plan_: list[FrameSpec], a: str, b: str, out: str, W: int, H: int, fps: int, ttype: str) -> list[str]:
    """Grafo por quadro + `concat=n=T`. `[a]`/`[b]` = T quadros cada (consumidos uma vez)."""
    T = len(plan_)
    cs: list[str] = []
    def a_on(f):
        return f.a is not None and f.a["alpha"] > 0

    base_of: dict[int, str] = {}  # quadro -> lado da base (B; A se B ainda não entrou); zoom_out já usa B embaixo
    if ttype != "zoom_out":
        for f in plan_:
            if not f.flash and (f.b is not None or a_on(f)):
                base_of[f.i] = "b" if f.b is not None else "a"
    for side, lab in (("a", a), ("b", b)):
        names = [f"{lab}s{f.i}" for f in plan_ if (a_on(f) if side == "a" else f.b is not None)]
        names += [f"{lab}x{i}" for i, sd in base_of.items() if sd == side]
        if not names:
            cs.append(f"[{lab}]nullsink")
        elif len(names) == 1:
            cs.append(f"[{lab}]null[{names[0]}]")
        else:
            cs.append(f"[{lab}]split={len(names)}" + "".join(f"[{n}]" for n in names))
    zoom = ttype in ("zoom_in_through", "zoom_out")
    for f in plan_:
        i = f.i
        if f.flash:
            cs.append(f"color=c=white:s={W}x{H}:r={fps}:d={2 / fps:.6f},trim=end_frame=1,setpts=PTS-STARTPTS,"
                      f"format=yuv420p,setsar=1[f{i}]")
            continue
        order = (("b", b, f.b), ("a", a, f.a)) if ttype == "zoom_out" else (("a", a, f.a), ("b", b, f.b))
        layers = []  # da base para o topo: (label, w, h, spec, lado)
        for side, lab, L in order:
            if L is None or L["alpha"] <= 0:
                continue
            cs.append(f"[{lab}s{i}]trim=start_frame={i}:end_frame={i + 1},setpts=PTS-STARTPTS[t{side}{i}]")
            c, (lw, lh) = _layer_chains(f"t{side}{i}", L, W, H, zoom and L["scale"] >= 1, f"l{side}{i}")
            cs.extend(c)
            layers.append((f"l{side}{i}", lw, lh, L, side))
        if ttype == "zoom_out" and layers and layers[0][4] == "b":
            cur, rest = layers[0][0], layers[1:]
        elif i in base_of:
            sd = base_of[i]
            src = b if sd == "b" else a
            Ls = f.b if sd == "b" else f.a
            BL = _layer(scale=1.1 if ttype == "diagonal" else 1.0, blur=Ls["blur"] if Ls["angle"] is not None else 0.0,
                        angle=Ls["angle"])
            cs.append(f"[{src}x{i}]trim=start_frame={i}:end_frame={i + 1},setpts=PTS-STARTPTS[tk{i}]")
            c, _ = _layer_chains(f"tk{i}", BL, W, H, True, f"bk{i}")
            cs.extend(c)
            cur, rest = f"bk{i}", layers
        else:  # rede de segurança (nunca usada se A ou B existem)
            cs.append(f"color=c=black:s={W}x{H}:r={fps}:d={2 / fps:.6f},trim=end_frame=1,setpts=PTS-STARTPTS,"
                      f"format=yuv420p[bk{i}]")
            cur, rest = f"bk{i}", layers
        for n, (lab, lw, lh, L, _) in enumerate(rest):
            x, y = int(round((W - lw) / 2 + L["dx"])), int(round((H - lh) / 2 + L["dy"]))
            o = f"c{i}_{n}"
            cs.append(f"[{cur}][{lab}]overlay=x={x}:y={y}:format=auto:eof_action=pass[{o}]")
            cur = o
        cs.append(f"[{cur}]format=yuv420p,setsar=1,setpts=PTS-STARTPTS[f{i}]")
    cs.append("".join(f"[f{i}]" for i in range(T)) + f"concat=n={T}:v=1:a=0,setpts=N/{fps}/TB[{out}]")
    return cs


def apply(ttype: str, T: int, fps: int, W: int, H: int, flash: int = 0, a: str = "a", b: str = "b",
          out: str = "j") -> list[str]:
    return chains(plan(ttype, T, fps, W, H, flash), a, b, out, W, H, fps, ttype)
