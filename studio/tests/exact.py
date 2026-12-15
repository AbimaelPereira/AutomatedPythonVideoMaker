"""Igualdade exata de quadros: md5 por quadro do grafo (sem encode) e baseline em `exact_baseline.json`.

Regenerar o baseline (só com a saída aprovada): `python tests/exact.py` dentro de `studio/`.
"""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
BASELINE = os.path.join(HERE, "exact_baseline.json")  # gerado pelo código de HEAD (antes da otimização)
EDGE_BASELINE = os.path.join(HERE, "exact_baseline_edge.json")  # só as chaves que mudam na borda de 1 px (geq desligado)
RES_DIR = os.path.join(FIXTURES, "resolved")


def load(name: str) -> dict:
    with open(os.path.join(RES_DIR, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def _first_el(d: dict, **kw) -> dict:
    d = copy.deepcopy(d)
    d["scene"]["visual_elements"][0].update(kw)
    return d


def extra_cases() -> dict[str, dict]:
    """Variações de janela (start/end/visible/animação) sobre fixtures existentes."""
    out = {}
    base = load("motion_visible")
    out["win_start_end"] = _first_el(load("motion_zoom"), start=1.0, end=2.0)
    out["win_start_only"] = _first_el(load("motion_zoom"), start=1.2)
    out["win_end_only"] = _first_el(load("motion_opacity_geq"), end=2.0)
    out["win_visible_start_end"] = _first_el(base, start=0.5, end=2.5)
    out["win_fade_anim"] = _first_el(load("motion_zoom"), start=0.5, end=2.5,
                                     animation={"in": "fade", "out": "fade", "duration_ms": 300})
    out["win_pop_anim"] = _first_el(load("motion_rotation"), start=0.4, end=2.2,
                                    animation={"in": "pop", "out": "slide_up", "duration_ms": 400})
    mk = lambda tracks, **kw: _first_el(load("motion_zoom"), motion={"tracks": tracks}, **kw)  # noqa: E731
    k = lambda *ks: {"keys": [{"t": t, "v": v, "ease": e} for t, v, e in ks]}  # noqa: E731
    out["geq_reveal_x"] = mk({"reveal_x": k((0.5, 0, "out_cubic"), (1.5, 1, "out_cubic"))})
    out["geq_reveal_y"] = mk({"reveal_y": k((0.5, 0, "linear"), (1.5, 1.0, "in_out_sine"))})
    out["geq_reveal_xy"] = mk({"reveal_x": k((0.5, 0, "linear"), (1.0, 1, "linear")),
                               "reveal_y": k((0.8, 0, "linear"), (1.6, 1.1, "linear"))})
    out["geq_reveal_half"] = mk({"reveal_x": k((0.5, 0, "linear"), (1.5, 0.5, "linear"))})
    out["geq_opacity_one"] = mk({"opacity": k((0, 0.2, "in_out_sine"), (0.8, 0.6, "linear"), (1.5, 1, "out_cubic"))})
    out["geq_opacity_win"] = mk({"opacity": k((0.3, 0.1, "linear"), (1.2, 1, "in_out_sine")),
                                 "zoom": k((0, 1, "linear"), (3, 1.3, "linear"))}, start=0.2, end=2.4)
    jpg = {"key": "assets/images/bg.jpg", "width": 300, "height": 200, "placement": {"anchor": ["center", "center"], "width": "61%"}}
    out["geq_opacity_jpeg"] = mk({"opacity": k((0.2, 0, "in_out_sine"), (0.9, 1, "out_cubic"))}, **jpg)
    out["geq_opacity_jpeg_zoom"] = mk({"opacity": k((0.2, 0, "in_out_sine"), (0.9, 1, "out_cubic")),
                                       "zoom": k((0, 1, "linear"), (3, 1.3, "linear"))}, **jpg)
    out["geq_opacity_jpeg_rotblur"] = mk({"opacity": k((0.2, 0, "in_out_sine"), (0.9, 1, "out_cubic")),
                                          "zoom": k((0, 1.1, "linear"), (3, 1.4, "linear")),
                                          "rotation": k((0, 5, "linear"), (3, 12, "linear")),
                                          "blur": k((0, 3, "linear"))}, **jpg)
    out["geq_reveal_jpeg_zoom"] = mk({"reveal_x": k((0.2, 0, "linear"), (0.9, 1, "linear")),
                                      "zoom": k((0, 1, "linear"), (3, 1.3, "linear"))}, **jpg)
    out["win_text_box"] = _first_el(load("text_box_basic"), start=0.7, end=2.1)
    return out


def all_cases() -> dict[str, dict]:
    names = sorted(n[:-5] for n in os.listdir(RES_DIR) if n.endswith(".json"))
    cases = {n: load(n) for n in names}
    cases.update(extra_cases())
    return cases


FRAME_CASES = {
    # caso -> instantes (ms) antes / dentro / borda / depois da janela
    "motion_visible": [500, 1000, 1500, 2000, 2010, 2500],
    "win_start_end": [500, 999, 1000, 1500, 2000, 2001, 2700],
    "win_start_only": [100, 1200, 1210, 2000],
    "win_end_only": [100, 1990, 2000, 2034, 2500],
    "win_visible_start_end": [400, 500, 1000, 1500, 2500, 2600],
    "win_fade_anim": [400, 500, 600, 2400, 2500, 2600],
    "win_pop_anim": [300, 400, 700, 2100, 2200, 2300],
    "win_text_box": [600, 700, 1500, 2100, 2200],
    "motion_opacity_geq": [0, 1000, 2900],
    "geq_reveal_x": [400, 1000, 1500, 1540, 2500],
    "geq_reveal_xy": [900, 1600, 1700, 2900],
    "geq_opacity_one": [100, 1500, 1540, 2900],
    "geq_opacity_jpeg": [100, 500, 900, 1000, 1100, 2500],
    "geq_opacity_win": [100, 200, 1200, 1300, 2400, 2500],
    "motion_all": [100, 200, 1500, 2800, 2900],
    "highlight_wipe": [500, 1200, 2500],
    "text_reveal_word": [500, 1160, 2500],
    "progress_bar_percent": [300, 600, 2800],
    "counter_basic": [500, 1200, 2900],
    "el_video_opaque": [100, 1500, 2900],
    "text_box_basic": [100, 1500],
}


def md5_frames(*a, **k):
    try:
        return _md5_frames(*a, **k)
    except Exception as e:  # erro esperado (ex.: TextOverflow) também é parte do baseline
        return "ERR:" + type(e).__name__


def _md5_frames(resolved: dict, mode: str = "video", t_ms: int | None = None, fps: int | None = None) -> list[str]:
    """Lista de md5 por quadro do filtro (rawvideo), sem encode."""
    sys.path.insert(0, os.environ.get("STUDIO_SRC") or os.path.dirname(HERE))
    from studio import quality
    from studio.cli import parse_resolved
    from studio.context import Ctx
    from studio.graph import build_scene_graph
    from studio.quality import scene_frames

    old = dict(quality.QUALITY["low"])
    if fps:
        quality.QUALITY["low"]["fps"] = fps
    try:
        r = parse_resolved(copy.deepcopy(resolved))
        with tempfile.TemporaryDirectory() as wd:
            ctx = Ctx(FIXTURES, wd)
            inputs, fc, maps = build_scene_graph(r, mode, ctx, t_ms)
            args = [x for grp in inputs for x in grp]
            f_ = quality.fps_for(r.output.quality)
            tail = ["-frames:v", str(scene_frames(r.scene.duration_ms, f_)), "-r", str(f_)] if mode == "video" else ["-frames:v", "1"]
            cmd = ["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", fc, *maps, *tail, "-f", "framemd5", "-"]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if res.returncode != 0:
                raise RuntimeError(res.stderr[-800:])
        return [ln.split(",")[-1].strip() for ln in res.stdout.splitlines() if ln and not ln.startswith("#")]
    finally:
        quality.QUALITY["low"] = old


def raw_frames(resolved: dict, strip_enable: bool = False, mode: str = "video", t_ms: int | None = None):
    """Quadros (n, H, W, 3) rgb24 do grafo; `strip_enable` tira o `enable` dos `geq` (= geq sempre ligado, como o
    código antes da otimização)."""
    import re

    import numpy as np

    sys.path.insert(0, os.environ.get("STUDIO_SRC") or os.path.dirname(HERE))
    from studio import quality
    from studio.cli import parse_resolved
    from studio.context import Ctx
    from studio.graph import build_scene_graph
    from studio.quality import scene_frames

    r = parse_resolved(copy.deepcopy(resolved))
    with tempfile.TemporaryDirectory() as wd:
        inputs, fc, maps = build_scene_graph(r, mode, Ctx(FIXTURES, wd), t_ms)
        if strip_enable:
            fc = re.sub(r"(geq=[^\[]*?):enable='lte\(t,[\d.]+\)'", r"\1", fc)
        args = [x for grp in inputs for x in grp]
        f_ = quality.fps_for(r.output.quality)
        tail = ["-frames:v", str(scene_frames(r.scene.duration_ms, f_)), "-r", str(f_)] if mode == "video" else ["-frames:v", "1"]
        cmd = ["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", fc, *maps, *tail, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        res = subprocess.run(cmd, capture_output=True, timeout=300)
        if res.returncode != 0:
            raise RuntimeError(res.stderr[-800:].decode())
    o = r.output
    return np.frombuffer(res.stdout, np.uint8).reshape(-1, o.height, o.width, 3)


def digest(ms: list[str]) -> str:
    if isinstance(ms, str):
        return ms
    return f"{len(ms)}:" + hashlib.md5("".join(ms).encode()).hexdigest()


def compute(only: str | None = None) -> dict[str, str]:
    cases = all_cases()
    res: dict[str, str] = {}
    for name, d in cases.items():
        if only and only not in name:
            continue
        if "duration_ms" in d["scene"]:
            for fps in (30, 25):
                res[f"video/{name}/{fps}"] = digest(md5_frames(d, "video", None, fps))
        else:  # cena de imagem
            res[f"image/{name}"] = digest(md5_frames(d, "frame"))
    for name, ts in FRAME_CASES.items():
        if only and only not in name:
            continue
        for t in ts:
            for fps in (30, 25):
                res[f"frame/{name}/{t}/{fps}"] = digest(md5_frames(cases[name], "frame", t, fps))
    return res


if __name__ == "__main__":
    if sys.argv[1:] == ["edge"]:
        # chaves do baseline de HEAD que o código atual não reproduz (só a borda de 1 px; conferida em test_exact_render)
        base = json.load(open(BASELINE))
        cur = compute()
        edge = {k: v for k, v in cur.items() if base.get(k) != v}
        with open(EDGE_BASELINE, "w") as f:
            json.dump(edge, f, indent=0, sort_keys=True)
        print(len(edge), "entradas de borda")
    else:
        out = compute()  # rode com STUDIO_SRC apontando para um checkout de HEAD
        with open(BASELINE, "w") as f:
            json.dump(out, f, indent=0, sort_keys=True)
        print(len(out), "entradas")
