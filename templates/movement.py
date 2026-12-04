"""Geometria durante o movimento, calculada do `resolved` (tracks + animation), sem renderizar pixels.

A cada quadro (30 fps) reconstrói a caixa e a opacidade de cada elemento, com as mesmas contas do studio, e procura:
- sobreposição entre texto/contador/ícone/html e outro elemento (ou a legenda) que não existe no quadro parado;
- saída da área segura no trajeto.

Severidade (pior trecho contínuo):
- erro (reprova o check): opacidade >= 0,6 e >= 10% da menor caixa por >= 0,2 s (sobreposição, legenda) ou >= 10% da
  própria caixa fora da área segura por >= 0,5 s (cruzar a margem para entrar é normal; ficar lá, não);
- alerta: >= 0,1 s, opacidade >= 0,35 e >= 5%: conferir na tira;
- abaixo disso (fade no começo, passada curta, toque de poucos px) é ignorado.

Não vê: movimento interno de html animado (a caixa é o `#__root` inteiro, inclusive área transparente), pixels
dentro de `zoom`/`ken_burns` (a caixa não muda), blur, unidades do `text_reveal` (conta a caixa final a partir de
`reveal_t`), movimento do fundo e transição entre cenas.
"""

import math

from studio.fx import easing
from studio.fx.motion import convert

FPS = 30
TEXTUAL = ("text_box", "text_reveal", "counter", "icon", "html")
TOL_PX = 8
WARN = (0.1, 0.35, 0.05)  # segundos, opacidade, fração de área
ERR = (0.2, 0.6, 0.10)
ERR_SAFE = (0.5, 0.6, 0.10)


def _clip(v: float) -> float:
    return min(1.0, max(0.0, v))


def kind_of(el: dict) -> str:
    return el.get("source_type") if el.get("source_type") in ("icon", "html") else el["type"]


def _ink(el: dict, r: dict) -> tuple[float, float, float, float]:
    """Caixa visível em repouso: texto sem fundo desconta o padding (invisível)."""
    pad = 0.0
    if el["type"] == "text_reveal":
        sh = el.get("shadow")
        pad = max(abs(el.get("rise_px", 20)), 2 * el.get("blur_from", 6),
                  2 * sh.get("blur", 0) + max(abs(sh.get("dx", 0)), abs(sh.get("dy", 0))) if sh else 0)
    elif el["type"] in ("text_box", "counter") and not el.get("background_color"):
        pad = el.get("padding", 24)
    pad = min(pad, (r["w"] - 2) / 2, (r["h"] - 2) / 2)
    return r["x"] + pad, r["y"] + pad, r["w"] - 2 * pad, r["h"] - 2 * pad


def track_value(tr: dict, prop: str, t: float, box: tuple[float, float], canvas: tuple[int, int]) -> float:
    keys = [(k["t"], convert(k["v"], prop, box, *canvas), k.get("ease", "linear")) for k in tr["keys"]]
    loop = tr.get("loop")
    if loop and loop.get("from", 0) <= t <= loop["to"]:
        t = loop.get("from", 0) + (t - loop.get("from", 0)) % loop["period"]
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0, e), (t1, v1, _) in zip(keys, keys[1:]):
        if t < t1:
            return v0 + (v1 - v0) * easing.py(e, (t - t0) / (t1 - t0))
    return keys[-1][1]


def _pop(p: float) -> float:
    return 0.6 + 0.45 * p / 0.7 if p < 0.7 else 1.05 - 0.05 * (p - 0.7) / 0.3


def _around(box, f: float):
    x, y, w, h = box
    return x + w * (1 - f) / 2, y + h * (1 - f) / 2, w * f, h * f


def pose(el: dict, rect: dict, safe: dict, canvas: tuple[int, int], t: float, D: float):
    """(caixa x, y, w, h; opacidade) no instante t; None = não aparece."""
    motion = el.get("motion") or {}
    start, end = el.get("start") or 0.0, el.get("end")
    vis = motion.get("visible")
    lo, hi = start, D if end is None else end
    if vis:
        lo, hi = max(lo, vis.get("from", 0)), min(hi, vis["to"])
    if t < lo or t > hi or (el["type"] == "text_reveal" and t < el.get("reveal_t", 0)):
        return None
    box, alpha = _ink(el, rect), 1.0
    dx = dy = 0.0
    anim = el.get("animation")
    if anim:
        stop = D if end is None else end
        d = min(anim.get("duration_ms", 400) / 1000, max(stop - start, 0) / 2)
        if d > 0:
            scale = 1.0
            for name, p, out in ((anim.get("in"), _clip((t - start) / d), False),
                                 (anim.get("out"), _clip((t - (stop - d)) / d), True)):
                q = 1 - p if out else p  # presença (0 fora, 1 em repouso)
                if name == "fade":
                    alpha *= q
                elif name == "zoom":
                    scale *= 0.8 + 0.2 * q
                elif name == "pop":
                    scale *= _pop(q)
                elif name == "slide_up":
                    dy += (safe["y"] + safe["h"] - rect["y"]) * (1 - q)
                elif name == "slide_down":
                    dy += (safe["y"] - rect["h"] - rect["y"]) * (1 - q)
                elif name == "slide_left":
                    dx += (safe["x"] + safe["w"] - rect["x"]) * (1 - q)
                elif name == "slide_right":
                    dx += (safe["x"] - rect["w"] - rect["x"]) * (1 - q)
            box = _around(box, scale)
    tracks = motion.get("tracks") or {}
    size = (rect["w"], rect["h"])
    val = {p: track_value(tr, p, t, size, canvas) for p, tr in tracks.items() if tr}
    if "scale" in val:
        box = _around(box, max(0.01, val["scale"]))
    if val.get("rotation"):
        x, y, w, h = box
        a = math.radians(val["rotation"])
        nw = w * abs(math.cos(a)) + h * abs(math.sin(a))
        nh = w * abs(math.sin(a)) + h * abs(math.cos(a))
        box = (x + (w - nw) / 2, y + (h - nh) / 2, nw, nh)
    x, y, w, h = box
    for prop in ("reveal_x", "reveal_y"):
        r = val.get(prop, 1.0)
        if r <= 0:
            return None
        if r < 1:
            w, h = (w * r, h) if prop == "reveal_x" else (w, h * r)
    alpha *= _clip(val.get("opacity", 1.0))
    return (x + dx + val.get("x", 0.0), y + dy + val.get("y", 0.0), w, h), alpha


def _overlap(a, b) -> tuple[float, float]:
    return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _worst(samples: list[tuple[float, float]], level) -> tuple[float, float, float] | None:
    """Maior trecho contínuo acima do nível: (início, fim, maior fração). `samples[i]` = (opacidade, fração)."""
    need, alpha, frac = level
    best, run = None, []
    for i, (a, f) in enumerate(samples + [(0.0, 0.0)]):
        if a >= alpha and f >= frac:
            run.append((i, f))
            continue
        if run and len(run) / FPS >= need - 1e-9 and (best is None or len(run) > best[3]):
            best = (run[0][0] / FPS, (run[-1][0] + 1) / FPS, max(v for _, v in run), len(run))
        run = []
    return best and best[:3]


def collisions(resolved: dict, report: dict, meta: list[dict]) -> tuple[dict[str, str], dict[str, str]]:
    """(erros, alertas) como {mensagem: detalhe com tempos}."""
    scene = resolved["scene"]
    if "duration_ms" not in scene:
        return {}, {}
    D = scene["duration_ms"] / 1000
    canvas = (resolved["output"]["width"], resolved["output"]["height"])
    safe = report["safe"]
    items = list(zip(meta, scene["visual_elements"], report["elements"]))
    n = int(D * FPS)
    poses = [[pose(el, r["rect"], safe, canvas, k / FPS, D) for k in range(n)] for _, el, r in items]
    errs: dict[str, str] = {}
    warns: dict[str, str] = {}

    def judge(msg: str, samples: list[tuple[float, float]], error=ERR) -> None:
        for level, into in ((error, errs), (WARN, warns)):
            found = _worst(samples, level)
            if found:
                into[msg] = f"t={found[0]:.2f}-{found[1]:.2f}s, até {found[2]:.0%}"
                return

    def cross(pa, pb) -> tuple[float, float]:
        if pa is None or pb is None:
            return 0.0, 0.0
        dx, dy = _overlap(pa[0], pb[0])
        if dx <= TOL_PX or dy <= TOL_PX:
            return 0.0, 0.0
        small = min(pa[0][2] * pa[0][3], pb[0][2] * pb[0][3])
        return min(pa[1], pb[1]), dx * dy / max(small, 1.0)

    def at_rest(a: dict, b: dict) -> bool:
        dx, dy = _overlap(tuple(a[k] for k in "xywh"), tuple(b[k] for k in "xywh"))
        return dx > 0 and dy > 0  # já é assunto da verificação do quadro parado

    sub = report.get("subtitle")
    words = (scene.get("narration") or {}).get("words") or []
    sub_pose = None
    if sub and words:
        sub_pose = [((tuple(sub["rect"][k] for k in "xywh"), 1.0)
                     if words[0]["start_ms"] <= k * 1000 / FPS <= words[-1]["end_ms"] else None) for k in range(n)]

    for i, (ma, ea, ra) in enumerate(items):
        textual = kind_of(ea) in TEXTUAL
        if not ma["brand"] and not ma["bleed"]:
            if ra["inside_safe"]:
                samples = []
                for p in poses[i]:
                    if p is None:
                        samples.append((0.0, 0.0))
                        continue
                    (x, y, w, h), alpha = p
                    out = max(safe["x"] - x, safe["y"] - y, x + w - safe["x"] - safe["w"], y + h - safe["y"] - safe["h"])
                    ix, iy = _overlap((x, y, w, h), tuple(safe[k] for k in "xywh"))
                    frac = 1 - max(ix, 0) * max(iy, 0) / max(w * h, 1.0)
                    samples.append((alpha, frac if out > TOL_PX else 0.0))
                judge(f"movimento: {ma['id']} sai da área segura no trajeto", samples, ERR_SAFE)
            if sub_pose and textual and not at_rest(ra["rect"], sub["rect"]):
                judge(f"movimento: {ma['id']} atravessa a legenda", [cross(p, s) for p, s in zip(poses[i], sub_pose)])
        for j in range(i + 1, len(items)):
            mb, eb, rb = items[j]
            if not (textual or kind_of(eb) in TEXTUAL) or (ma["brand"] and mb["brand"]):
                continue
            if {mb["id"], "*"} & set(ma["allow"]) or {ma["id"], "*"} & set(mb["allow"]) or at_rest(ra["rect"], rb["rect"]):
                continue
            judge(f"movimento: {ma['id']} x {mb['id']} se sobrepõem no trajeto",
                  [cross(p, q) for p, q in zip(poses[i], poses[j])])
    return errs, warns


def settle_times(resolved: dict, report: dict, meta: list[dict]) -> dict[str, float]:
    """Instante em que cada texto termina de entrar (volta ao repouso). Loops e saídas não contam."""
    scene = resolved["scene"]
    D = scene["duration_ms"] / 1000
    base = {"x": 0, "y": 0, "rotation": 0, "scale": 1, "opacity": 1, "reveal_x": 1, "reveal_y": 1}
    out: dict[str, float] = {}
    for m, el, r in zip(meta, scene["visual_elements"], report["elements"]):
        if m["brand"] or kind_of(el) not in TEXTUAL:
            continue
        motion, anim = el.get("motion") or {}, el.get("animation") or {}
        times = [el.get("start") or 0.0, (motion.get("visible") or {}).get("from", 0.0)]
        if anim.get("in"):
            times.append((el.get("start") or 0.0) + anim.get("duration_ms", 400) / 1000)
        size = (r["rect"]["w"], r["rect"]["h"])
        for prop, tr in (motion.get("tracks") or {}).items():
            if not tr or tr.get("loop") or prop not in base:
                continue
            vals = [convert(k["v"], prop, size, 1080, 1920) for k in tr["keys"]]
            if abs(vals[-1] - base[prop]) > 1e-6:
                continue
            changed = [tr["keys"][i + 1]["t"] for i in range(len(vals) - 1) if vals[i] != vals[i + 1]]
            times += changed[-1:]
        if el["type"] == "text_reveal":
            unit = el.get("unit", "word")
            units = len(el["text"].split()) if unit == "word" else len("".join(el["text"].split()))
            stagger = el.get("stagger_frames")
            dur = el.get("unit_duration_frames")
            stagger = (2.0 if unit == "word" else 1.0) if stagger is None else stagger
            dur = (3 if unit == "word" else 4) if dur is None else dur
            times.append(el.get("reveal_t", 0.0) + math.ceil(stagger * (units - 1) + dur) / FPS)
        if el["type"] == "counter":
            times.append(el["values"][-1]["t"])
        out[m["id"]] = min(D, max(times))
    return out
