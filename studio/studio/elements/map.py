"""Elemento `map`: globo 3D (países, estados, rotas) renderizado por `studio.geo` (numpy + OpenCV).

Sem `placement`, ocupa o quadro inteiro (fundo); com `placement`, entra na área segura como um vídeo.
`video`: um mp4 com a janela do elemento (o tempo do mapa começa no `start` do elemento).
`frame` e cena de imagem: um PNG só (no `t` pedido, ou no instante em que tudo já parou).
"""

import hashlib
import json
import os

from ..context import ElementCtx, ElementOut
from ..errors import Unsupported
from ..fx import easing
from ..geo.spec import MapSpec
from ..layout import Rect, place_element
from ..timing import sec
from .video import tail_chain, window_ms


def check(el) -> None:
    for k in el.map.camera:
        if k.ease not in easing.CATALOG:
            raise Unsupported(f"easing={k.ease}")
    for r in el.map.routes:
        if r.ease not in easing.CATALOG:
            raise Unsupported(f"easing={r.ease}")


def _rect(el, env) -> Rect:
    if el.placement is None:
        r = Rect(0, 0, env.W, env.H)
    else:
        r = place_element(el.placement, (env.W, env.H), env.safe)
    return Rect(r.x, r.y, max(2, r.w - r.w % 2), max(2, r.h - r.h % 2))


def build(el, ec: ElementCtx) -> ElementOut:
    env = ec.env
    rect = _rect(el, env)
    win = window_ms(el, env.dur_ms) / 1000 if env.is_video else 1.0
    spec = MapSpec.model_validate({**el.map.model_dump(mode="json"), "width": rect.w, "height": rect.h,
                                   "fps": env.fps, "duration": max(win, 1 / env.fps)})
    import cv2  # import tardio: `validate` não carrega OpenCV

    from ..geo.video import render_frame, render_video

    root, work = env.ctx.storage_root, env.ctx.work_dir
    tag = hashlib.sha1(json.dumps(spec.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()[:12]
    if env.mode == "frame" or not env.is_video:
        t = spec.settle_t() if not env.is_video else max(0.0, (env.t_ms or 0) / 1000 - (el.start or 0.0))
        path = os.path.join(work, f"map_{tag}_{int(t * 1000)}.png")
        if not os.path.exists(path):
            cv2.imwrite(path, render_frame(spec, root, t))
        inputs = [["-loop", "1", "-framerate", str(env.fps), "-t", sec(env.dur_ms), "-i", path]]
        chain = f"[{ec.first_input}:v]format=rgba[{ec.label}]"
        return ElementOut(inputs, [chain], rect)
    path = os.path.join(work, f"map_{tag}.mp4")
    if not os.path.exists(path):
        render_video(spec, root, path, ffmpeg=env.ctx.ffmpeg, crf=14, preset="ultrafast")
    head = f"fps={env.fps},format=rgba"
    return ElementOut([["-i", path]], [tail_chain(f"[{ec.first_input}:v]", el, env, ec.label, head)], rect)
