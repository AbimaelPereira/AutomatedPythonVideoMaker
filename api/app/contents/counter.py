"""Elemento `counter`: valores formatados (pt-BR por default) de um número animado from -> to (contrato 3.1c/3.5)."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.contents.motion import easing

MAX_STEPS = 60
STEP_FPS = 30
DEFAULT_FORMAT = {"prefix": "", "suffix": "", "decimals": 0, "decimal": ",", "thousands": "."}


def format_value(v: float, fmt: dict | None = None) -> str:
    """`prefix` + número com milhar/decimal + `suffix`. Sinal `-` (antes do prefixo) só se o valor formatado != 0."""
    f = {**DEFAULT_FORMAT, **{k: x for k, x in (fmt or {}).items() if x is not None}}
    q = Decimal(1).scaleb(-int(f["decimals"]))
    d = Decimal(repr(float(v))).quantize(q, rounding=ROUND_HALF_UP)
    neg = d < 0
    d = abs(d)
    whole, _, frac = f"{d:f}".partition(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    text = f["thousands"].join(groups)
    if f["decimals"] > 0:
        text += f["decimal"] + frac.ljust(int(f["decimals"]), "0")
    return ("-" if neg else "") + f["prefix"] + text + f["suffix"]


def default_steps(duration: float) -> int:
    return max(1, min(MAX_STEPS, round(duration * STEP_FPS)))


def values(c: dict, t0: float, D: float) -> list[dict]:
    """`[{t, text}]` com `t` estritamente crescente em `[0, D]` (textos repetidos em sequência são fundidos)."""
    dur = float(c.get("duration") if c.get("duration") is not None else 0.5)
    ease = c.get("ease") or "out_cubic"
    a, b = float(c["from"]), float(c["to"])
    steps = int(c["steps"]) if c.get("steps") is not None else default_steps(dur)
    fmt = c.get("format")
    if dur <= 0:
        return [{"t": round(min(D, max(0.0, t0)), 4), "text": format_value(b, fmt)}]
    out: list[dict] = []
    for k in range(steps + 1):
        t = round(min(D, max(0.0, t0 + dur * k / steps)), 4)
        text = format_value(a + (b - a) * easing(ease, k / steps), fmt)
        if out and t <= out[-1]["t"]:
            out[-1] = {"t": out[-1]["t"], "text": text}  # clamp em D: vale o último
        elif out and out[-1]["text"] == text:
            continue
        else:
            out.append({"t": t, "text": text})
    return out


def sfx_times(c: dict, vals: list[dict]) -> list[float]:
    """Instantes do SFX do counter: `start` = início da contagem; `each` = cada troca (exige `steps`)."""
    s = c.get("sfx")
    if not s or s is False:
        return []
    if isinstance(s, dict) and s.get("on") == "each" and c.get("steps") is not None:
        return [v["t"] for v in vals[1:]]
    return [vals[0]["t"]]


def sfx_spec(c: dict) -> dict[str, Any] | None:
    s = c.get("sfx")
    if not s:
        return None
    if isinstance(s, str):
        return {"source": s, "volume": 1.0}
    return {"source": s["source"], "volume": s.get("volume", 1.0)}
