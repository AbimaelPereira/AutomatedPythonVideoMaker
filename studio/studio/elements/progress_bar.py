"""Elemento `progress_bar`: barra que enche da esquerda para a direita, ponta redonda e porcentagem opcional.

Pillow gera UM APNG por elemento com a janela de enchimento: o quadro k mostra `frac(el, start_t + k/fps)`,
k = 0..ceil(duration*fps) (o 0 é `from`, o último é exatamente `to`). Antes da janela o 1º quadro é clonado
(barra parada em `from`); depois o último. Barra desenhada em 4x e reduzida com LANCZOS.
"""

import hashlib
import json
import math
import os
from types import SimpleNamespace

from PIL import Image, ImageChops, ImageDraw, ImageFont

from ..ass import parse_color
from ..atomic import touch, write_atomic
from ..context import ElementCtx, ElementOut, hold_static
from ..errors import InvalidInput, Unsupported
from ..fx import easing
from ..layout import parse_size, place_element
from ..paths import resolve_key
from ..timing import sec

SS = 4  # supersampling do desenho da barra
DEFAULT_WIDTH = "100%"  # da área segura (inclui a área do texto)


def check(el) -> None:
    if el.ease not in easing.CATALOG:
        raise Unsupported(f"easing={el.ease}")


def frac(el, t: float) -> float:
    """Fração preenchida (0..1) no instante `t` (s absolutos da cena)."""
    x = (t - el.start_t) / el.duration
    if x <= 1e-9:
        v = el.from_
    elif x >= 1 - 1e-9:
        v = el.to
    else:
        v = el.from_ + (el.to - el.from_) * easing.py(el.ease, x)
    return max(0.0, min(1.0, v))  # eases com overshoot (back/elastic) não saem do trilho


def label(p: float) -> str:
    return f"{int(p * 100 + 0.5)}%"


def _text_metrics(el, font_path: str | None):
    """(font, largura de "100%", altura da linha); sem porcentagem: (None, 0, 0)."""
    if el.percent is None:
        return None, 0, 0
    font = ImageFont.truetype(font_path, el.percent.font_size)
    asc, desc = font.getmetrics()
    return font, int(math.ceil(font.getlength("100%"))), asc + desc


def geometry(el, font_path: str | None, track_w: int):
    """(W, H do canvas, x, y do trilho no canvas)."""
    _, tw, lh = _text_metrics(el, font_path)
    h = el.height
    if el.percent is None:
        return track_w, h, 0, 0
    pos, gap = el.percent.position, el.percent.gap
    if pos == "above":
        w = max(track_w, tw)
        return w, lh + gap + h, (w - track_w) // 2, lh + gap
    H = max(h, lh)
    if pos == "inside":
        return track_w, H, 0, (H - h) // 2
    return track_w + gap + tw, H, (tw + gap if pos == "left" else 0), (H - h) // 2


def _mask(w: int, h: int, x0: float, x1: float, radius: float) -> Image.Image:
    """Máscara L (em 4x) de um retângulo arredondado [x0, x1) x [0, h)."""
    m = Image.new("L", (w, h), 0)
    a, b = int(round(x0)), int(round(x1)) - 1
    if b >= a:
        r = int(min(radius, h / 2, (b - a + 1) / 2))
        ImageDraw.Draw(m).rounded_rectangle((a, 0, b, h - 1), radius=r, fill=255)
    return m


def _solid(color: str, mask: Image.Image) -> Image.Image:
    r, g, b, a = parse_color(color)
    img = Image.new("RGBA", mask.size, (r, g, b, 0))
    img.putalpha(mask if a == 255 else mask.point(lambda v: int(v * a / 255 + 0.5)))
    return img


def bar(el, track_w: int, p: float, track_mask: Image.Image) -> Image.Image:
    """Trilho + preenchimento (RGBA `track_w x height`) na fração `p`."""
    h = el.height
    W4, H4 = track_w * SS, h * SS
    img = Image.new("RGBA", (W4, H4), (0, 0, 0, 0))
    if el.track_color is not None:
        img = _solid(el.track_color, track_mask)
    fw = p * track_w
    if fw > 0:
        # menor que a altura: cápsula de largura `height` cortada à esquerda; o recorte pelo trilho evita
        # que o preenchimento vaze da ponta redonda esquerda
        x0 = fw - h if fw < h else 0
        fill = ImageChops.darker(_mask(W4, H4, x0 * SS, fw * SS, el.radius * SS), track_mask)
        img.alpha_composite(_solid(el.color, fill))
    return img.resize((track_w, h), Image.LANCZOS)


def build_apng(el, font_path: str | None, work_dir: str, fps: int, track_w: int | None = None,
               max_w: int = 1080) -> tuple[str, int, int, int]:
    """Grava o APNG e devolve (caminho, W, H, quadros). `track_w` = comprimento do trilho; encurtado para o
    canvas (trilho + texto) caber em `max_w`. Quadros desenhados todos iguais viram um PNG estático."""
    font, tw, lh = _text_metrics(el, font_path)
    track_w = max_w if track_w is None else min(track_w, max_w)
    if el.percent is not None and el.percent.position in ("right", "left"):
        track_w = min(track_w, max_w - tw - el.percent.gap)
    if track_w < 2:
        raise InvalidInput("progress_bar sem largura para o trilho")
    W, H, tx, ty = geometry(el, font_path, track_w)
    spec = [el.model_dump(by_alias=True, include={"from_", "to", "duration", "ease", "height", "radius", "color",
                                                  "track_color", "percent"}),
            font_path, None if font_path is None else os.path.getmtime(font_path), fps, track_w]
    key = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(work_dir, f"progress_bar_{key}.png")
    nf = int(math.ceil(el.duration * fps - 1e-9)) + 1
    r = min(el.radius, el.height / 2)
    track_mask = _mask(track_w * SS, el.height * SS, 0, track_w * SS, r * SS)
    # relativo a start_t (o cache vale para qualquer start_t)
    ps = [frac(el, el.start_t + f / fps) for f in range(nf)]
    if all(p == ps[0] for p in ps):
        ps, nf = ps[:1], 1
    if os.path.isfile(path):
        touch(path)
        with Image.open(path) as im:
            return path, W, H, nf if getattr(im, "n_frames", 1) > 1 else 1
    if font is not None:
        top, bottom = font.getbbox("0")[1::2]

    def draw(p: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        canvas.paste(bar(el, track_w, p, track_mask), (tx, ty))
        if font is None:
            return canvas
        pc, text = el.percent, label(p)
        w = font.getlength(text)
        cy = ty + el.height / 2
        if pc.position == "right":
            x = tx + track_w + pc.gap
        elif pc.position == "left":
            x = tx - pc.gap - w
        elif pc.position == "above":
            x = tx + (track_w - w) / 2
            cy = None
        else:  # inside: à direita dentro do preenchimento; se não couber, logo depois dele
            fw = p * track_w
            x = fw - pc.gap - w if fw >= w + 2 * pc.gap else min(fw + pc.gap, track_w - w)
            x = tx + max(0, x)
        y = 0 if cy is None else cy - (top + bottom) / 2  # centro dos dígitos no centro da barra
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((x, y), text, font=font, fill=parse_color(pc.color))
        canvas.alpha_composite(layer)
        return canvas

    frames = [draw(p) for p in ps]
    # frações diferentes podem desenhar os mesmos pixels (to ~ from, cor transparente): o Pillow gravaria um PNG
    # sem animação, que o demuxer apng recusa
    first = frames[0].tobytes()
    if all(f.tobytes() == first for f in frames[1:]):
        frames, nf = frames[:1], 1
    # durações em ms com arredondamento acumulado (sem deriva); Pillow funde quadros idênticos somando durações
    durs = [round((i + 1) * 1000 / fps) - round(i * 1000 / fps) for i in range(nf)]
    if nf == 1:
        write_atomic(path, lambda p: frames[0].save(p, format="PNG"))
    else:
        write_atomic(path, lambda p: frames[0].save(p, format="PNG", save_all=True, append_images=frames[1:],
                                                     duration=durs, loop=0))
    return path, W, H, nf


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    font_path = None if el.percent is None else resolve_key(env.ctx.storage_root, el.percent.font.key)
    pl = el.placement
    width = pl.width if pl is not None and pl.width is not None else DEFAULT_WIDTH
    path, w, h, nf = build_apng(el, font_path, env.ctx.work_dir, env.fps, parse_size(width, env.safe.w), env.safe.w)
    anchor = pl.anchor if pl is not None else None
    rect = place_element(SimpleNamespace(anchor=anchor, width=None), (w, h), env.safe)
    scale = f",scale={rect.w}:{rect.h}" if (rect.w, rect.h) != (w, h) else ""
    if nf == 1:
        inputs = [["-i", path]]
        chain = f"[{ec.first_input}:v]format=rgba{scale},{hold_static(env.fps, sec(env.dur_ms))}[{ec.label}]"
    else:
        n0 = int(round(el.start_t * env.fps))
        pre = f"tpad=start={n0}:start_mode=clone," if n0 > 0 else ""
        inputs = [["-f", "apng", "-i", path]]
        chain = (f"[{ec.first_input}:v]fps={env.fps},format=rgba{scale},{pre}"
                 f"tpad=stop_mode=clone:stop=-1,trim=duration={sec(env.dur_ms)},setpts=PTS-STARTPTS[{ec.label}]")
    return ElementOut(inputs, [chain], rect)
