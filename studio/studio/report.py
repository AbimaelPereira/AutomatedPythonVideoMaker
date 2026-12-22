"""`studio layout`: relatório de onde cada elemento ficou.

Chama os mesmos `build` dos elementos com `strict=False`: texto que não cabe vira `fits=false` em vez de erro.
Não roda o ffmpeg nem grava saída (só rasters no work_dir). `rect` = pose de repouso (sem motion/animação).
"""

from PIL import ImageFont

from . import ass as assmod
from .context import Ctx, ElementCtx, SceneEnv
from .elements import REGISTRY
from .graph import IMAGE_SCENE_DURATION_S, visible_window
from .layout import Rect, safe_rect, subtitle_box
from .paths import italic_path, resolve_key
from .quality import fps_for
from .schema import Resolved, ResolvedVideoScene
from .textraster import _wrap


def _rect(r: Rect) -> dict:
    return {"x": r.x, "y": r.y, "w": r.w, "h": r.h}


def _inside(r: Rect, safe: Rect) -> bool:
    return r.x >= safe.x and r.y >= safe.y and r.x + r.w <= safe.x + safe.w and r.y + r.h <= safe.y + safe.h


def _visibility(el, dur_ms: int, t_ms: int | None) -> tuple[dict, bool]:
    """({start_ms, end_ms}, visível em t_ms). Nunca visível: end_ms = start_ms."""
    start = getattr(el, "start", 0.0) or 0.0
    v = getattr(getattr(el, "motion", None), "visible", None)
    vis = None if v is None else (v.from_, v.to)
    win = visible_window(start, getattr(el, "end", None), vis)
    lo, hi = win if win is not None else (max(start, vis[0]), None)
    s = min(round(lo * 1000), dur_ms)
    if win is None:
        return {"start_ms": s, "end_ms": s}, False
    e = dur_ms if hi is None else max(s, min(round(hi * 1000), dur_ms))
    at = t_ms is not None and lo <= t_ms / 1000 and (hi is None or t_ms / 1000 <= hi)
    return {"start_ms": s, "end_ms": e}, at


def _subtitle(r: Resolved, ctx: Ctx, safe: Rect) -> dict | None:
    """Caixa ESTIMADA da legenda: faixa do `placement` x a frase (até `max_words`) que quebra em mais linhas,
    medida com PIL (o libass não é chamado). Legenda que não é desenhada (desligada ou sem palavras) -> None."""
    if not isinstance(r, ResolvedVideoScene):
        return None
    sub = r.settings.subtitle
    if not (sub.enabled and r.scene.narration and r.scene.narration.words):
        return None
    box = subtitle_box(sub.placement, safe)
    key, fb = italic_path(ctx.storage_root, sub.font.key, sub.italic)
    font = ImageFont.truetype(resolve_key(ctx.storage_root, key), sub.font_size)
    width = box.right - box.left
    phrases = assmod.group_phrases(r.scene.narration.words, sub.max_words)
    n = max((len(_wrap(" ".join(w.word for w in ph), font, width)) for ph in phrases), default=1)
    h = n * sum(font.getmetrics()) + 2 * sub.stroke_width
    y = box.y - {8: 0, 5: h // 2, 2: h}[box.an]
    return {"enabled": True, "rect": _rect(Rect(box.left, y, width, h)), "font_size": sub.font_size,
            "estimated": True, "italic": {"requested": sub.italic, "effective": sub.italic and not fb}}


def build_report(r: Resolved, ctx: Ctx, t_ms: int | None = None) -> dict:
    is_video = isinstance(r, ResolvedVideoScene)
    W, H = r.output.width, r.output.height
    dur_ms = r.scene.duration_ms if is_video else int(IMAGE_SCENE_DURATION_S * 1000)
    sa = r.settings.placement.safe_area
    safe = safe_rect(W, H, sa.top, sa.bottom, sa.side)
    env = SceneEnv(ctx, "frame", W, H, fps_for(r.output.quality), dur_ms, safe, is_video)

    elements = []
    for k, el in enumerate(r.scene.visual_elements):
        out = REGISTRY[el.type].build(el, ElementCtx(env, k, 0, strict=False))
        item = {"index": k, "type": el.type, "rect": _rect(out.rect)}
        x = out.extra
        if "fits" in x:  # elementos de texto
            item |= {
                "font_size": {"requested": el.font_size, "effective": x["font_size"],
                              "min": getattr(el, "min_font_size", None)},
                "lines": x["lines"], "max_lines": getattr(el, "max_lines", None),
                "max_height_px": x["max_height_px"], "fits": x["fits"], "violations": x["violations"],
            }
        if "italic" in x:  # elementos de texto com fonte
            item["italic"] = x["italic"]
        item["inside_safe"] = _inside(out.rect, safe)
        visible, at = _visibility(el, dur_ms, t_ms) if is_video else (None, True)
        item["visible"] = visible
        if t_ms is not None:
            item["visible_at_t"] = at
        elements.append(item)

    res = {"kind": "video" if is_video else "image", "canvas": {"w": W, "h": H}, "safe": _rect(safe),
           "duration_ms": dur_ms if is_video else None}
    if t_ms is not None:
        res["t_ms"] = t_ms
    res["elements"] = elements
    res["subtitle"] = _subtitle(r, ctx, safe)
    res["errors"] = sum(1 for e in elements if not (e.get("fits", True) and e["inside_safe"]))
    return res
