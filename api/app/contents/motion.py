"""Motion por keyframes: validação do pedido e resolução para tracks canônicas.

Trabalha com dicts (o pedido já normalizado/serializado), sem depender de `schemas.py` (que importa daqui).
Pipeline de `resolve`: validar -> expandir preset (ação vence por propriedade) -> resolver âncoras (`on_missing`)
-> `until`/`duration` -> `after` (ordem de declaração) -> stagger -> tempos absolutos -> tracks (`hold`, `loop`)
-> mescla por propriedade -> clamp em `[0, D]` -> limite de 24 keyframes.
"""

import difflib
import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.contents.catalogs import (
    BACKGROUND_MOTION_PROPS, EASINGS, MOTION_BASE, MOTION_MAX_KEYS, MOTION_PROPS, REVEAL_MAX, REVEAL_PROPS,
    SCENE_MOTION_TYPES,
)
from app.contents.motion_presets import PRESETS

DEFAULT_EASE = "out_cubic"
DEFAULT_DURATION = 0.5
ON_MISSING = ("strict", "proportional", "start", "skip")
RETURN_GAP = 0.001  # `hold: false`: keyframe de retorno à base logo após a ação
ANCHOR_KEYS = ("word", "word_index", "phrase", "sentence", "after", "at_end_of")
_UNIT = re.compile(r"^[+-]?\d+(\.\d+)?(px|%|vw|vh)$")
_TIME_PCT = re.compile(r"^(\d+(\.\d+)?)%$")
_TIME_SEC = re.compile(r"^(\d+(\.\d+)?)s$")


class MotionError(ValueError):
    """Erro de validação/resolução de motion (mensagem com o caminho JSON)."""


# ---------- easing (versão Python; espelha o catálogo do studio) ----------


def easing(name: str, p: float) -> float:
    p = min(1.0, max(0.0, p))
    if name == "linear":
        return p
    if name == "out_bounce":
        return _bounce(p)
    if name == "out_elastic":
        if p in (0.0, 1.0):
            return p
        return 2 ** (-10 * p) * math.sin((p * 10 - 0.75) * (2 * math.pi / 3)) + 1
    if name.startswith("in_out_"):
        direction, kind = "in_out", name[len("in_out_"):]
    else:
        direction, kind = name.split("_", 1)
    if name == "in_out_back":
        c2 = _C1 * 1.525
        if p < 0.5:
            return ((2 * p) ** 2 * ((c2 + 1) * 2 * p - c2)) / 2
        return ((2 * p - 2) ** 2 * ((c2 + 1) * (2 * p - 2) + c2) + 2) / 2
    fi = _IN[kind]
    if direction == "in":
        return fi(p)
    if direction == "out":
        return 1 - fi(1 - p)
    return fi(2 * p) / 2 if p < 0.5 else 1 - fi(2 * (1 - p)) / 2


def _bounce(p: float) -> float:
    n, d = 7.5625, 2.75
    if p < 1 / d:
        return n * p * p
    if p < 2 / d:
        p -= 1.5 / d
        return n * p * p + 0.75
    if p < 2.5 / d:
        p -= 2.25 / d
        return n * p * p + 0.9375
    p -= 2.625 / d
    return n * p * p + 0.984375


_C1 = 1.70158
_IN = {
    "sine": lambda p: 1 - math.cos(p * math.pi / 2),
    "quad": lambda p: p ** 2,
    "cubic": lambda p: p ** 3,
    "quart": lambda p: p ** 4,
    "expo": lambda p: 0.0 if p == 0 else 2 ** (10 * p - 10),
    "back": lambda p: (_C1 + 1) * p ** 3 - _C1 * p ** 2,
}


# ---------- valores e tempos ----------


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def check_value(prop: str, v: Any, path: str) -> None:
    if prop in REVEAL_PROPS:
        if not _num(v) or not 0 <= v <= REVEAL_MAX:
            raise MotionError(f"{path}: `{prop}` aceita número de 0 a {REVEAL_MAX} (sem unidade), recebeu {v!r}")
        return
    if _num(v):
        if prop == "opacity" and not 0 <= v <= 1:
            raise MotionError(f"{path}: opacity numérica fica em 0..1 (use `\"N%\"` para porcentagem)")
        return
    if not isinstance(v, str) or not _UNIT.match(v):
        raise MotionError(f"{path}: valor inválido {v!r} (número ou \"Npx\"|\"N%\"|\"Nvw\"|\"Nvh\")")
    if prop not in ("x", "y") and not v.endswith("%"):
        raise MotionError(f"{path}: `{prop}` aceita número ou \"N%\" (px/vw/vh só em x e y)")


def parse_t(t: Any, path: str) -> tuple[str, float]:
    """Tempo do keyframe relativo à ação: `0..1` fração, `"40%"` fração, `"0.2s"` ou número > 1 = segundos."""
    if _num(t):
        if t < 0:
            raise MotionError(f"{path}: tempo negativo")
        return ("frac", float(t)) if t <= 1 else ("sec", float(t))
    if isinstance(t, str):
        if m := _TIME_PCT.match(t):
            if float(m[1]) > 100:
                raise MotionError(f"{path}: porcentagem de tempo acima de 100%")
            return "frac", float(m[1]) / 100
        if m := _TIME_SEC.match(t):
            return "sec", float(m[1])
    raise MotionError(f"{path}: tempo inválido {t!r} (0..1, \"40%\", \"0.2s\" ou segundos)")


def check_ease(e: Any, path: str) -> None:
    if e not in EASINGS:
        hint = difflib.get_close_matches(str(e), EASINGS, n=1)
        raise MotionError(f"{path}: easing `{e}` fora do catálogo" + (f" (talvez `{hint[0]}`)" if hint else ""))


Key = tuple[tuple[str, float], Any, str | None]  # ((frac|sec, x), v, ease)


def expand_track(prop: str, raw: Any, path: str) -> list[Key]:
    """Uma das 5 formas de track -> lista de `((tipo, t), v, ease|None)`."""
    if prop not in MOTION_PROPS:
        hint = difflib.get_close_matches(str(prop), MOTION_PROPS, n=1)
        raise MotionError(f"{path}: propriedade `{prop}` desconhecida (use {', '.join(MOTION_PROPS)})"
                          + (f"; talvez `{hint[0]}`" if hint else ""))
    if not isinstance(raw, list):
        check_value(prop, raw, path)
        return [(("frac", 0.0), raw, None)]
    if not raw:
        raise MotionError(f"{path}: track vazia")
    lists = [isinstance(x, list) for x in raw]
    if all(lists):
        keys: list[Key] = []
        for i, k in enumerate(raw):
            p = f"{path}[{i}]"
            if len(k) not in (2, 3):
                raise MotionError(f"{p}: keyframe é [t, v] ou [t, v, ease]")
            check_value(prop, k[1], f"{p}[1]")
            ease = k[2] if len(k) == 3 else None
            if ease is not None:
                check_ease(ease, f"{p}[2]")
            keys.append((parse_t(k[0], f"{p}[0]"), k[1], ease))
        kinds = {k[0][0] for k in keys}
        if len(kinds) == 1 and any(b[0][1] <= a[0][1] for a, b in zip(keys, keys[1:])):
            raise MotionError(f"{path}: tempos dos keyframes fora de ordem (devem crescer)")
        return keys
    if any(lists):
        raise MotionError(f"{path}: misture valores e [t, v] não; use uma forma só")
    for i, v in enumerate(raw):
        check_value(prop, v, f"{path}[{i}]")
    if len(raw) == 1:
        return [(("frac", 0.0), raw[0], None)]
    n = len(raw) - 1
    return [(("frac", i / n), v, None) for i, v in enumerate(raw)]


# ---------- ação: validação estática ----------


def normalize_sfx(raw: Any) -> dict | None:
    """`sfx` da ação -> `{source, volume, offset}` ou None (`false`/ausente). `volume` None = fallback no prepare."""
    if raw is None or raw is False:
        return None
    if isinstance(raw, str):
        return {"source": raw, "volume": None, "offset": 0.0}
    return {"source": raw["source"], "volume": raw.get("volume"), "offset": raw.get("offset", 0.0)}


def validate_anchor(a: dict, path: str) -> None:
    given = [k for k in ANCHOR_KEYS if a.get(k) is not None]
    if len(given) != 1:
        raise MotionError(f"{path}: informe exatamente um de {', '.join(ANCHOR_KEYS)}")
    if a.get("nth") is not None and "word" not in given:
        raise MotionError(f"{path}: `nth` só vale com `word`")


def _expanded_action(action: dict, path: str) -> dict[str, list[tuple[Key, ...]]]:
    """Tracks efetivas da ação (preset + tracks, ação vence por prop) como listas de `Key`."""
    out: dict[str, list[Key]] = {}
    preset = action.get("preset")
    if preset is not None:
        if preset not in PRESETS:
            hint = difflib.get_close_matches(str(preset), PRESETS, n=2)
            raise MotionError(f"{path}.preset: preset `{preset}` desconhecido"
                              + (f" (talvez {', '.join('`' + h + '`' for h in hint)})" if hint else ""))
        for prop, (vals, ease) in PRESETS[preset]["tracks"].items():
            keys = expand_track(prop, list(vals), f"{path}.preset")
            out[prop] = [(t, v, f"~{ease}" if ease else None) for t, v, _ in keys]  # "~": ease do preset (cede à ação)
    for prop, raw in (action.get("tracks") or {}).items():
        out[prop] = expand_track(prop, raw, f"{path}.tracks.{prop}")
    return out


def validate_action(action: dict, path: str, background: bool = False) -> None:
    if action.get("preset") is None and not action.get("tracks"):
        raise MotionError(f"{path}: informe `preset` ou `tracks`")
    if action.get("until") is not None and action.get("duration") is not None:
        raise MotionError(f"{path}: `until` e `duration` juntos")
    if action.get("ease") is not None:
        check_ease(action["ease"], f"{path}.ease")
    for k in ("at", "until"):
        if isinstance(action.get(k), dict):
            validate_anchor(action[k], f"{path}.{k}")
    tracks = _expanded_action(action, path)
    for prop, keys in tracks.items():
        if background and prop not in BACKGROUND_MOTION_PROPS:
            raise MotionError(f"{path}: `{prop}` não é permitido no fundo (use {', '.join(BACKGROUND_MOTION_PROPS)})")
        if len(keys) > MOTION_MAX_KEYS:
            raise MotionError(f"{path}.tracks.{prop}: mais de {MOTION_MAX_KEYS} keyframes")
        if prop == "blur" and len({str(k[1]) for k in keys}) > 1:
            raise MotionError(f"{path}.tracks.blur: blur só pode ser constante")
    if action.get("loop") and action.get("hold") is False:
        pass  # `hold` não se aplica a loop
    if action.get("loop") and (action.get("duration") or 0) < 0:
        raise MotionError(f"{path}.duration: inválida")


def validate_motion(m: dict, path: str, *, background: bool) -> None:
    """Validação estática do pedido (`motion` na forma de ações)."""
    if background and m.get("visible") is not None:
        raise MotionError(f"{path}.visible: não é permitido no fundo da cena")
    if m.get("default_ease") is not None:
        check_ease(m["default_ease"], f"{path}.default_ease")
    seen: set[str] = set()
    for i, a in enumerate(m.get("actions") or []):
        p = f"{path}.actions[{i}]"
        validate_action(a, p, background)
        for k in ("at", "until"):
            spec = a.get(k)
            ref = (spec.get("after") or spec.get("at_end_of")) if isinstance(spec, dict) else None
            if ref is not None and ref not in seen:
                raise MotionError(f"{p}.{k}: `after` `{ref}` não é uma ação anterior com nome")
        if a.get("name") is not None:
            if a["name"] in seen:
                raise MotionError(f"{p}.name: nome repetido `{a['name']}`")
            seen.add(a["name"])
    for k in ("from", "to"):
        v = (m.get("visible") or {}).get(k)
        if isinstance(v, dict):
            validate_anchor(v, f"{path}.visible.{k}")


# ---------- âncoras de fala ----------


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if c.isalnum())


def _sentences(words: list[dict]) -> list[list[int]]:
    out: list[list[int]] = [[]]
    for i, w in enumerate(words):
        out[-1].append(i)
        if w["word"].rstrip("\"')]»” ").endswith((".", "!", "?", "…")):
            out.append([])
    return [s for s in out if s]


def find_anchor(a: dict, words: list[dict], align: str) -> float | None:
    """Segundos (sem `offset`) de uma âncora de fala; None se não achou. `after` não passa por aqui."""
    align = a.get("align") or align
    span: tuple[int, int] | None = None  # índices (primeira, última palavra)
    if a.get("word_index") is not None:
        i = int(a["word_index"])
        span = (i, i) if 0 <= i < len(words) else None
    elif a.get("word") is not None:
        target, nth, seen = _norm(a["word"]), int(a.get("nth") or 1), 0
        for i, w in enumerate(words):
            if _norm(w["word"]) == target and target:
                seen += 1
                if seen == nth:
                    span = (i, i)
                    break
    elif a.get("phrase") is not None:
        toks = [t for t in (_norm(x) for x in a["phrase"].split()) if t]
        idx = [(i, _norm(w["word"])) for i, w in enumerate(words) if _norm(w["word"])]
        for j in range(len(idx) - len(toks) + 1):
            if toks and [n for _, n in idx[j:j + len(toks)]] == toks:
                span = (idx[j][0], idx[j + len(toks) - 1][0])
                break
    elif a.get("sentence") is not None:
        ss = _sentences(words)
        n = int(a["sentence"])
        if 1 <= n <= len(ss):
            span = (ss[n - 1][0], ss[n - 1][-1])
    if span is None:
        return None
    s, e = words[span[0]]["start_ms"] / 1000, words[span[1]]["end_ms"] / 1000
    return s if align == "start" else e if align == "end" else (s + e) / 2


@dataclass
class _Ctx:
    words: list[dict]
    D: float
    on_missing: str
    path: str
    missing_total: int = 0
    missing_seen: int = 0
    ends: dict[str, float] = field(default_factory=dict)


class _Skip(Exception):
    pass


def _anchor(spec: Any, ctx: _Ctx, role: str, path: str) -> float | None:
    """Tempo absoluto (s, sem stagger) de `at`/`until`/`visible`; None = ausente. Levanta `_Skip` em on_missing=skip."""
    if spec is None:
        return None
    if _num(spec):
        return float(spec)
    off = float(spec.get("offset") or 0)
    ref = spec.get("after") if spec.get("after") is not None else spec.get("at_end_of")
    if ref is not None:
        if ref not in ctx.ends:
            raise MotionError(f"{path}: `after` `{ref}` não existe ou foi descartada (sem fim)")
        return ctx.ends[ref] + off
    t = find_anchor(spec, ctx.words, "end" if role in ("until", "visible_end") else "start")
    if t is not None:
        return t + off
    if ctx.on_missing == "strict":
        raise MotionError(f"{path}: âncora não encontrada na narração: {spec}")
    if ctx.on_missing == "skip":
        raise _Skip
    if role != "at":
        return None  # until/visible não achado: usa duração/limites padrão
    if ctx.on_missing == "start":
        return off
    k = ctx.missing_seen  # proportional: espalha as âncoras não achadas ao longo da cena
    ctx.missing_seen += 1
    return ctx.D * (k + 1) / (ctx.missing_total + 1) + off


def anchor_time(spec: Any, words: list[dict], D: float, on_missing: str, path: str) -> float | None:
    """Tempo (s) de uma âncora isolada (ex.: `count_start` do counter). None = descartada/ausente."""
    ctx = _Ctx(words, D, on_missing, path, missing_total=1)
    try:
        return _anchor(spec, ctx, "at", path)
    except _Skip:
        return None


def _is_unresolved(spec: Any, words: list[dict]) -> bool:
    return (isinstance(spec, dict) and spec.get("after") is None and spec.get("at_end_of") is None
            and find_anchor(spec, words, "start") is None)


# ---------- resolução ----------


@dataclass
class Resolved:
    motion: dict | None
    sfx: list[dict]  # {"action": idx, "sfx": {source, volume (None = fallback), offset}, "start": s absolutos (com stagger)}


def _r(x: float) -> float:
    return round(x, 4)


def resolve(m: dict | None, *, words: list[dict], D: float, path: str = "motion", background: bool = False,
            stagger: float = 0.0) -> Resolved:
    """`motion` na forma de ações -> `RMotion` de tracks (dict) + eventos de sfx. `stagger` = deslocamento do elemento."""
    if not m:
        return Resolved(None, [])
    actions = m.get("actions") or []
    d_ease = m.get("default_ease") or DEFAULT_EASE
    d_dur = m.get("default_duration")
    d_dur = DEFAULT_DURATION if d_dur is None else float(d_dur)
    ctx = _Ctx(words, D, m.get("on_missing") or "proportional", path)
    ctx.missing_total = sum(1 for a in actions if _is_unresolved(a.get("at"), words))

    segs: dict[str, list[tuple[float, list[dict], dict | None]]] = {p: [] for p in MOTION_PROPS}
    sfx: list[dict] = []
    for i, a in enumerate(actions):
        p = f"{path}.actions[{i}]"
        validate_action(a, p, background)
        try:
            start = _anchor(a.get("at"), ctx, "at", f"{p}.at") or 0.0
            tracks = _expanded_action(a, p)
            until = _anchor(a.get("until"), ctx, "until", f"{p}.until") if a.get("until") is not None else None
        except _Skip:
            continue
        has_preset = bool(a.get("preset"))
        preset_dur = PRESETS[a["preset"]]["duration"] if has_preset else d_dur
        if a.get("duration") is not None:
            dur = float(a["duration"])
        elif until is not None:
            dur = until - start
            if dur <= 0:
                raise MotionError(f"{p}.until: termina antes do início da ação")
        elif has_preset and preset_dur is None:
            dur = max(D - start, RETURN_GAP)  # ken_burns: até o fim da cena
        elif has_preset and m.get("default_duration") is None:
            dur = float(preset_dur)
        else:
            dur = d_dur
        if dur < 0:
            raise MotionError(f"{p}.duration: negativa")
        if a.get("name"):
            ctx.ends[a["name"]] = start + dur
        s_abs = start + stagger
        loop = bool(a.get("loop"))
        if loop and dur <= 0:
            raise MotionError(f"{p}.loop: exige duração > 0")
        for prop, keys in tracks.items():
            out: list[dict] = []
            for (kind, x), v, ease in keys:
                t = start + (x * dur if kind == "frac" else x) + stagger
                if ease and ease.startswith("~"):
                    ease = a.get("ease") or ease[1:]
                out.append({"t": t, "v": v, "ease": ease or a.get("ease") or d_ease})
            if any(b["t"] < c["t"] for c, b in zip(out, out[1:])):
                raise MotionError(f"{p}.tracks.{prop}: tempos dos keyframes fora de ordem")
            if len(out) == 1 and dur > 0:
                out.append({"t": start + dur + stagger, "v": out[0]["v"], "ease": "linear"})
            if a.get("hold") is False and not loop:
                end_t = max(out[-1]["t"], start + dur + stagger)
                if out[-1]["t"] < end_t:
                    out.append({"t": end_t, "v": out[-1]["v"], "ease": "linear"})
                if out[-1]["v"] != MOTION_BASE[prop]:
                    out.append({"t": end_t + RETURN_GAP, "v": MOTION_BASE[prop], "ease": "linear"})
            lp = {"period": dur, "from": s_abs, "to": D} if loop else None
            segs[prop].append((out[0]["t"], out, lp))
        raw_sfx = normalize_sfx(a.get("sfx"))
        if raw_sfx is not None:
            sfx.append({"action": i, "sfx": raw_sfx, "start": s_abs})

    tracks_out: dict[str, dict] = {}
    for prop, items in segs.items():
        if not items:
            continue
        merged: list[dict] = []
        loop = None
        for first, keys, lp in sorted(items, key=lambda x: x[0]):  # empate: a declarada depois vence
            last = keys[-1]["t"]
            # ação anterior que invade o início deste loop (terminar exatamente nele é permitido)
            if lp is not None and any(k["t"] > lp["from"] for k in merged):
                raise MotionError(f"{path}.tracks.{prop}: ação sobrepõe o loop")
            if loop is not None:
                if first <= loop["from"] <= last:
                    raise MotionError(f"{path}.tracks.{prop}: ação sobrepõe o loop")
                if first > loop["first"]:
                    loop["to"] = min(loop["to"], first)  # o loop termina onde a ação posterior começa
            # a ação posterior vence só entre o seu 1º e o seu último keyframe
            merged = [k for k in merged if k["t"] < first] + keys + [k for k in merged if k["t"] > last]
            if lp is not None:
                if loop is not None:
                    raise MotionError(f"{path}.tracks.{prop}: duas ações com loop na mesma propriedade")
                loop = {**lp, "first": first}
        clamped: list[dict] = []
        for k in merged:
            t = _r(min(D, max(0.0, k["t"])))
            if clamped and t <= clamped[-1]["t"]:
                clamped[-1] = {**k, "t": clamped[-1]["t"]}
            else:
                clamped.append({**k, "t": t})
        if len(clamped) > MOTION_MAX_KEYS:
            raise MotionError(f"{path}.tracks.{prop}: {len(clamped)} keyframes (máximo {MOTION_MAX_KEYS})")
        if prop == "blur" and len({str(k["v"]) for k in clamped}) > 1:
            raise MotionError(f"{path}.tracks.blur: blur só pode ser constante")
        tr: dict[str, Any] = {"keys": clamped}
        if loop is not None:
            lf, lt = _r(min(D, max(0.0, loop["from"]))), _r(min(D, max(0.0, loop["to"])))
            if lt > lf:
                tr["loop"] = {"period": _r(loop["period"]), "from": lf, "to": lt}
        tracks_out[prop] = tr

    visible = None
    vis = m.get("visible")
    if vis is not None and not background:
        vctx = _Ctx(words, D, ctx.on_missing, path, missing_total=1)
        vctx.ends = ctx.ends
        try:
            f = _anchor(vis.get("from"), vctx, "visible", f"{path}.visible.from")
            t = _anchor(vis.get("to"), vctx, "visible_end", f"{path}.visible.to")
            f = 0.0 if f is None else f
            t = D if t is None else t
            f, t = _r(min(D, max(0.0, f))), _r(min(D, max(0.0, t)))
            if t <= f:
                raise MotionError(f"{path}.visible: `to` deve ser maior que `from`")
            visible = {"from": f, "to": t}
        except _Skip:
            visible = None
    if not tracks_out and visible is None:
        return Resolved(None, sfx)
    res: dict[str, Any] = {"tracks": tracks_out}
    if visible is not None:
        res["visible"] = visible
    return Resolved(res, sfx)


def sfx_entry(source_key: str, volume: float, start: float, offset: float, duration_ms: int, anchor: str) -> dict:
    """Entrada de `scene.sfx` (RSfx): `start_ms = round((início + offset) * 1000)` com clamp em `[0, duration_ms]`."""
    ms = int(round((start + offset) * 1000))
    return {"key": source_key, "volume": volume, "start_ms": max(0, min(duration_ms, ms)), "anchor": anchor}


def preset_motion(m: dict, default_intensity: float | None) -> dict:
    """`{type, intensity}` do pedido -> resolved (intensidade default só quando `default_intensity` é dado)."""
    inten = m.get("intensity")
    return {"type": m["type"], "intensity": default_intensity if inten is None else inten}


__all__ = ["MotionError", "resolve", "easing", "validate_motion", "SCENE_MOTION_TYPES"]
