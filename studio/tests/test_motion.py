"""Motion por keyframes (resolved v4): easings, unidades, loop, validação (2/5), goldens, render, counter."""

import copy
import json
import os
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path
from studio.errors import InvalidInput
from studio.fx import easing, motion
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg


def ev(expr: str, dur: float, sr: int) -> np.ndarray:
    """Avalia uma expressão ffmpeg em `t` (aevalsrc -> f32le)."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc=exprs='{expr}':s={sr}:d={dur}:c=mono",
         "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def test_easing_catalog_is_21():
    assert len(easing.CATALOG) == 21 and set(easing.CATALOG) == set(easing._FF)


@pytest.mark.parametrize("name", easing.CATALOG)
def test_easing_py_matches_ffmpeg(name):
    got = ev(easing.expr(name, "t"), 1, 1000)
    want = np.array([easing.py(name, i / 1000) for i in range(len(got))])
    assert len(got) >= 999
    assert np.abs(got - want).max() < 0.004, name


def test_easing_endpoints():
    for n in easing.CATALOG:
        assert abs(easing.py(n, 0)) < 1e-9 and abs(easing.py(n, 1) - 1) < 1e-9, n


def test_units_convert():
    box = (200, 100)
    assert motion.convert(12, "x", box, 360, 640) == 12
    assert motion.convert("12px", "x", box, 360, 640) == 12
    assert motion.convert("30%", "x", box, 360, 640) == 60
    assert motion.convert("30%", "y", box, 360, 640) == 30
    assert motion.convert("5vw", "x", box, 360, 640) == 18
    assert motion.convert("5vh", "y", box, 360, 640) == 32
    assert motion.convert("150%", "scale", box, 360, 640) == 1.5
    assert motion.convert("50%", "opacity", box, 360, 640) == 0.5
    with pytest.raises(InvalidInput):
        motion.convert("5vw", "scale", box, 360, 640)
    with pytest.raises(InvalidInput):
        motion.convert("abc", "x", box, 360, 640)


def test_track_expr_keys_and_loop():
    keys = [(1.0, 0.0, "linear"), (2.0, 10.0, "linear")]
    t = np.arange(0, 4, 0.01)
    got = ev(motion.track_expr(keys, "t"), 4, 100)
    want = np.interp(t, [1, 2], [0, 10])
    assert np.abs(got[: len(t)] - want).max() < 1e-3  # antes: 1º valor; depois: último
    got = ev(motion.track_expr(keys, "t", (1.0, 1.0, 5.0)), 6, 100)
    tt = np.arange(0, 6, 0.01)
    tp = np.where((tt >= 1) & (tt <= 5), 1 + np.mod(tt - 1, 1.0), tt)
    assert np.abs(got[: len(tt)] - np.interp(tp, [1, 2], [0, 10])).max() < 1e-3


def test_ease_per_segment():
    keys = [(0.0, 0.0, "out_quad"), (1.0, 1.0, "in_cubic"), (2.0, 0.0, "linear")]
    got = ev(motion.track_expr(keys, "t"), 2, 1000)
    for i in (250, 750, 1250, 1750):
        t = i / 1000
        want = easing.py("out_quad", t) if t < 1 else 1 - easing.py("in_cubic", t - 1) * 0 - (t - 1) * 0
        if t >= 1:
            want = 1 + (0 - 1) * easing.py("in_cubic", t - 1)  # ease do trecho que começa em t=1
        assert abs(got[i] - want) < 0.004


# ---------------------------------------------------------------- validação


def load(name):
    return json.load(open(resolved_path(name)))


def validate(tmp_path, d):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    from studio.cli import main

    return main(["validate", "--input", str(p)])


def el_motion(d, m):
    d = copy.deepcopy(d)
    d["scene"]["visual_elements"][0]["motion"] = m
    return d


def test_fixtures_validate_ok(tmp_path):
    for c in ["motion_all", "motion_bg", "counter_basic", "motion_loop", "motion_visible", "element_motion_zoom_in"]:
        assert validate(tmp_path, load(c)) == 0, c


def test_v3_v4_v5_versions_accepted(tmp_path):
    d = load("color_classic")
    assert d["version"] == 3 and validate(tmp_path, d) == 0
    d["version"] = 4
    assert validate(tmp_path, d) == 0
    d["version"] = 5
    assert validate(tmp_path, d) == 0
    d["version"] = 6
    assert validate(tmp_path, d) == 2


def k(*keys):
    return {"keys": [{"t": t, "v": v, "ease": e} for t, v, e in keys]}


@pytest.mark.parametrize("m,code", [
    ({"tracks": {"x": k((1, 0, "linear"), (1, 5, "linear"))}}, 2),  # t não crescente
    ({"tracks": {"x": k((0, 0, "linear"), (9, 5, "linear"))}}, 2),  # t > D
    ({"tracks": {"x": k((0, "5em", "linear"))}}, 2),  # unidade mal formada
    ({"tracks": {"scale": k((0, "5vw", "linear"))}}, 2),  # unidade fora da prop
    ({"tracks": {"foo": k((0, 1, "linear"))}}, 2),  # prop desconhecida
    ({"tracks": {"x": {"keys": [{"t": 0, "v": 0}], "loop": {"period": 0, "from": 0, "to": 1}}}}, 2),
    ({"tracks": {"x": {"keys": [{"t": i * 0.1, "v": i} for i in range(25)]}}}, 2),  # > 24 keyframes
    ({"type": "zoom_in", "tracks": {}}, 2),  # preset + tracks
    ({"tracks": {"x": k((0, 0, "bounce_all"))}}, 5),  # easing fora do catálogo
    ({"tracks": {"blur": k((0, 1, "linear"), (1, 3, "linear"))}}, 5),  # blur animado
    ({"type": "shake"}, 5),
])
def test_motion_validation_codes(tmp_path, m, code):
    assert validate(tmp_path, el_motion(load("motion_scale_back"), m)) == code


def test_blur_constant_ok(tmp_path):
    m = {"tracks": {"blur": k((0, 2, "linear"), (1, 2, "linear"))}}
    assert validate(tmp_path, el_motion(load("motion_scale_back"), m)) == 0


def test_background_props_and_visible(tmp_path):
    d = load("motion_bg")
    d["scene"]["motion"] = {"tracks": {"opacity": k((0, 1, "linear"))}}
    assert validate(tmp_path, d) == 2
    d["scene"]["motion"] = {"tracks": {"zoom": k((0, 1, "linear"))}, "visible": {"from": 0, "to": 1}}
    assert validate(tmp_path, d) == 2
    d["scene"]["motion"] = {"tracks": {"zoom": k((0, 1, "linear"), (1, 1.2, "out_back"))}}
    assert validate(tmp_path, d) == 0


def test_counter_validation(tmp_path):
    d = load("counter_basic")
    d["scene"]["visual_elements"][0]["values"] = []
    assert validate(tmp_path, d) == 2
    d = load("counter_basic")
    d["scene"]["visual_elements"][0]["values"] = [{"t": 2, "text": "a"}, {"t": 1, "text": "b"}]
    assert validate(tmp_path, d) == 2
    d = load("counter_basic")
    d["scene"]["visual_elements"][0]["values"] = [{"t": 0, "text": "a"}, {"t": 99, "text": "b"}]
    assert validate(tmp_path, d) == 2
    d = load("counter_basic")
    d["scene"]["visual_elements"][0]["values"] = [{"t": i * 0.01, "text": str(i)} for i in range(62)]
    assert validate(tmp_path, d) == 2


def test_counter_in_image_scene_is_5(tmp_path):
    d = load("image_scene")
    d["scene"]["visual_elements"] = [{"type": "counter", "values": [{"t": 0, "text": "1"}]}]
    assert validate(tmp_path, d) == 5


def test_sfx_anchor_motion_counter_accepted(tmp_path):
    d = load("counter_basic")
    d["scene"]["sfx"].append({"key": "assets/sfx/hit.wav", "volume": 1, "start_ms": 1500, "anchor": "motion"})
    assert validate(tmp_path, d) == 0


# ---------------------------------------------------------------- quadros

GOLD = [
    ("motion_scale_back", 1500), ("motion_rotation", 1000), ("motion_opacity_geq", 1000),
    ("motion_opacity_fade", 1000), ("motion_x_pct", 1000), ("motion_zoom", 1500),
    ("motion_visible", 500), ("motion_visible", 1500), ("motion_loop", 250), ("motion_loop", 1250),
    ("motion_all", 1250), ("motion_bg", 2000), ("counter_basic", 500), ("counter_basic", 1750),
    ("counter_basic", 2500),
]


def frame(run_studio, case, t, out):
    code, res = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES,
                           "--out", out, "--t-ms", t)
    assert code == 0 and res["ok"] is True, res
    return str(out)


@pytest.mark.parametrize("case,t", GOLD)
def test_motion_golden(case, t, tmp_path, run_studio, update_golden):
    p = frame(run_studio, case, t, tmp_path / "f.png")
    golden = os.path.join(GOLDEN, f"{case}_{t}.png")
    if update_golden:
        shutil.copy(p, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(p, golden) >= 35.0


def px(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def test_visible_outside_window_is_absent(tmp_path, run_studio):
    a = px(frame(run_studio, "motion_visible", 500, tmp_path / "a.png"))
    assert (a == a[0, 0]).all()
    b = px(frame(run_studio, "motion_visible", 1500, tmp_path / "b.png"))
    assert not (b == b[0, 0]).all()
    c = px(frame(run_studio, "motion_visible", 2500, tmp_path / "c.png"))
    assert (c == c[0, 0]).all()


def test_loop_second_cycle_equals_first(tmp_path, run_studio):
    a = frame(run_studio, "motion_loop", 250, tmp_path / "a.png")
    b = frame(run_studio, "motion_loop", 1250, tmp_path / "b.png")
    assert psnr(a, b) > 40
    c = frame(run_studio, "motion_loop", 750, tmp_path / "c.png")
    assert psnr(a, c) < 40


def test_opacity_linear_fade_is_half(tmp_path, run_studio):
    bg = px(frame(run_studio, "motion_opacity_fade", 0, tmp_path / "a.png"))[0, 0]
    half = px(frame(run_studio, "motion_opacity_fade", 1000, tmp_path / "b.png"))
    full = px(frame(run_studio, "motion_opacity_fade", 2500, tmp_path / "c.png"))
    cy, cx = 320, 180
    assert abs(half[cy, cx] - bg).sum() > 0 and abs(half[cy, cx] - bg).sum() < abs(full[cy, cx] - bg).sum()
    mid = bg + (full[cy, cx] - bg) * 0.5
    assert np.abs(half[cy, cx] - mid).max() < 12


def test_geq_opacity_value(tmp_path, run_studio):
    bg = px(frame(run_studio, "motion_opacity_geq", 0, tmp_path / "a.png"))[0, 0]
    top = px(frame(run_studio, "motion_opacity_geq", 1500, tmp_path / "b.png"))[320, 180]
    zero = px(frame(run_studio, "motion_opacity_geq", 0, tmp_path / "c.png"))[320, 180]
    assert (zero == bg).all()
    assert abs(top - bg).sum() > 100  # opacidade 1 em t=1.5


def test_counter_same_box_and_font(tmp_path, run_studio):
    boxes = []
    for t in (500, 1750, 2500):
        a = px(frame(run_studio, "counter_basic", t, tmp_path / f"{t}.png"))
        bg = a[0, 0]
        ys, xs = np.where(np.abs(a - bg).sum(axis=2) > 10)
        boxes.append((ys.min(), ys.max(), xs.min(), xs.max()))
    assert boxes[0] == boxes[1] == boxes[2], boxes


def test_counter_text_changes(tmp_path, run_studio):
    a = frame(run_studio, "counter_basic", 500, tmp_path / "a.png")
    b = frame(run_studio, "counter_basic", 1750, tmp_path / "b.png")
    c = frame(run_studio, "counter_basic", 1200, tmp_path / "c.png")
    assert psnr(a, c) > 45 and psnr(a, b) < 40


def test_preset_goldens_untouched():
    # presets antigos seguem o caminho original: golden antigo existe e continua sendo o do test_anim/test_frame
    assert os.path.isfile(os.path.join(GOLDEN, "element_motion_zoom_in_0.png"))
    assert os.path.isfile(os.path.join(GOLDEN, "video_segments_zoom.png"))


# ---------------------------------------------------------------- render


@pytest.mark.parametrize("case", ["motion_all", "motion_bg", "counter_basic"])
def test_render_scene_duration(case, tmp_path, run_studio):
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path(case), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0, res
    assert res["probe"]["frames"] == round(3 * res["probe"]["fps"])
    assert (res["probe"]["width"], res["probe"]["height"]) == (360, 640)


# ---------------------------------------------------------------- blur com margem


@pytest.mark.parametrize("sigma", [6, 8])
def test_blur_opaque_edge_decays_and_keeps_center(sigma, tmp_path, run_studio):
    """Elemento opaco até a borda: o alfa decai para fora da caixa (sem degrau, < 10 a m = 3 sigma px),
    sem halo escuro, e o centro não se move."""
    root = tmp_path / "store"
    shutil.copytree(FIXTURES, root)
    Image.new("RGBA", (100, 100), (255, 255, 255, 255)).save(root / "assets/images/square.png")
    d = load("motion_scale_back")
    d["settings"]["background"]["visual"] = {"type": "color", "color": "#000000"}
    d["scene"]["visual_elements"][0].update(
        key="assets/images/square.png", width=100, height=100,
        placement={"anchor": ["center", "center"], "width": 100})

    def render(m, color, name):
        d["settings"]["background"]["visual"]["color"] = color
        d["scene"]["visual_elements"][0]["motion"] = m
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(d))
        code, res = run_studio("frame", "--input", p, "--storage-root", root, "--out", tmp_path / f"{name}.png",
                               "--t-ms", 1000)
        assert code == 0, res
        return px(tmp_path / f"{name}.png")

    blur = {"tracks": {"blur": k((0, sigma, "linear"))}}
    sharp = render(None, "#000000", "sharp")[:, :, 1]
    ys, xs = np.where(sharp > 128)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    assert (x1 - x0, y1 - y0) == (100, 100)
    soft = render(blur, "#000000", "soft")[:, :, 1]  # sobre preto, elemento branco: valor = alfa
    m = 3 * sigma
    cy, cx = (y0 + y1) // 2, (x0 + x1) // 2
    for line, a, b in ((soft[cy], x0, x1), (soft[:, cx], y0, y1)):
        assert line[a - m] < 10 and line[b - 1 + m] < 10
        assert 60 < line[a] < 200 and 60 < line[b - 1] < 200  # meio da transição na borda original
        assert np.abs(np.diff(line[a - m - 4:b + m + 4])).max() < 40  # sem degrau
    w = soft.astype(float)
    yy, xx = np.indices(w.shape)
    assert abs((w * xx).sum() / w.sum() - (x0 + x1 - 1) / 2) <= 1
    assert abs((w * yy).sum() / w.sum() - (y0 + y1 - 1) / 2) <= 1
    on_white = render(blur, "#FFFFFF", "white")  # branco sobre branco: sem contorno escuro
    assert on_white.min() >= 245


def test_blur_zero_adds_no_margin():
    from studio.context import SceneEnv
    from studio.layout import Rect
    from studio.schema import RMotionTracks

    env = SceneEnv(None, "video", 360, 640, 30, 3000, Rect(0, 0, 360, 640), True)
    rect = Rect(10, 20, 100, 50)
    zero = motion.element_motion(RMotionTracks(tracks={"blur": k((0, 0, "linear"))}), "e0", rect, env, "m")
    assert zero.chains == [] and zero.rect == rect
    some = motion.element_motion(RMotionTracks(tracks={"blur": k((0, 2.5, "linear"))}), "e0", rect, env, "m")
    assert some.rect == Rect(2, 12, 116, 66)


# ---------------------------------------------------------------- reveal_x / reveal_y (v5)


def reveal_case(prop, v):
    d = el_motion(load("motion_scale_back"), {"tracks": {prop: k((0, v, "linear"))}})
    d["version"] = 5
    return d


def test_reveal_validation(tmp_path):
    assert validate(tmp_path, reveal_case("reveal_x", 0.5)) == 0
    assert validate(tmp_path, reveal_case("reveal_x", 1.2)) == 0
    assert validate(tmp_path, reveal_case("reveal_x", 1.5)) == 2
    assert validate(tmp_path, reveal_case("reveal_y", -0.1)) == 2
    assert validate(tmp_path, reveal_case("reveal_y", "50%")) == 2
    d = load("motion_bg")
    d["scene"]["motion"] = {"tracks": {"reveal_x": k((0, 0.5, "linear"))}}
    assert validate(tmp_path, d) == 2


def _logo_bbox(a, b):
    ys, xs = np.where(np.abs(a - b).sum(axis=2) > 30)
    return xs.min(), xs.max() + 1, ys.min(), ys.max() + 1


def test_reveal_x_half(tmp_path, run_studio):
    def render(d, name):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(d))
        code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / f"{name}.png",
                               "--t-ms", 2500)
        assert code == 0, res
        return px(tmp_path / f"{name}.png")

    full = el_motion(load("motion_scale_back"), None)
    bg = copy.deepcopy(full)
    bg["scene"]["visual_elements"] = []
    a, b = render(full, "a"), render(bg, "b")
    x0, x1, y0, y1 = _logo_bbox(a, b)
    r = render(reveal_case("reveal_x", 0.5), "r")
    mid = x0 + (x1 - x0) // 2
    dl = np.abs(r[y0:y1, x0 + 2:mid - 2] - a[y0:y1, x0 + 2:mid - 2])
    assert (dl.max(axis=2) > 12).mean() < 0.01  # esquerda = elemento (ruído de arredondamento do geq)
    assert np.abs(r[y0:y1, mid + 2:x1] - b[y0:y1, mid + 2:x1]).max() < 12  # direita = fundo
    ry = render(reveal_case("reveal_y", 0.5), "ry")
    midy = y0 + (y1 - y0) // 2
    assert (np.abs(ry[y0 + 2:midy - 2, x0:x1] - a[y0 + 2:midy - 2, x0:x1]).max(axis=2) > 12).mean() < 0.01  # topo
    assert np.abs(ry[midy + 2:y1, x0:x1] - b[midy + 2:y1, x0:x1]).max() < 12  # base = fundo
    r1 = render(reveal_case("reveal_x", 1.0), "r1")  # >= 1: tudo
    assert (np.abs(r1 - a).max(axis=2) > 12).mean() < 0.001


def test_highlight_wipe_overshoot(tmp_path, run_studio):
    """Largura colorida = v * w: ~104% no 10º quadro da curva, 100% depois; 0 antes de começar."""
    def width(t):
        p = frame(run_studio, "highlight_wipe", t, tmp_path / f"h{t}.png")
        a = px(p)
        row = a[280]  # linha central da caixa (centro da área segura)
        return int((np.abs(row - np.array([255, 230, 0])).sum(axis=1) < 60).sum())

    w = 200 + 16  # placement.width + 2*padding
    assert width(900) == 0
    assert abs(width(1333) - 1.04 * w) <= 2
    assert abs(width(2500) - w) <= 2


def test_highlight_image_static(tmp_path, run_studio):
    a = px(frame(run_studio, "highlight_image", 0, tmp_path / "h.png"))
    yellow = np.abs(a - np.array([255, 230, 0])).sum(axis=2) < 60
    assert yellow.sum() > 5000


def test_highlight_wipe_render_overshoot_frames(tmp_path, run_studio):
    """No mp4 (30 fps): quadro 40 (1.333 s) ~104%, quadro 44 (curva já em 1.00) = 100%, quadro 29 = vazio."""
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("highlight_wipe"), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0, res

    def width(n):
        png = tmp_path / f"w{n}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vf", f"select=eq(n\\,{n})", "-frames:v", "1",
                        str(png)], check=True)
        row = px(png)[280]
        return int((np.abs(row - np.array([255, 230, 0])).sum(axis=1) < 90).sum())

    w = 216
    assert width(29) == 0
    assert abs(width(40) - 1.04 * w) <= 4
    assert abs(width(60) - w) <= 4


def test_reveal_x_zero_hides_whole_raster(tmp_path, run_studio):
    """reveal_x=0: alfa 0 em todo o raster (inclusive coluna 0 e margem de softness/rotação); 1 não muda."""
    d = load("highlight_wipe")
    el = d["scene"]["visual_elements"][0]
    el.update(softness=2.0, rotation=3.0)
    el["motion"] = {"tracks": {"reveal_x": k((0, 0.0, "linear"))}}
    p = tmp_path / "h0.json"
    p.write_text(json.dumps(d))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / "h0.png",
                           "--t-ms", 2500)
    assert code == 0, res
    a = px(tmp_path / "h0.png")
    assert (a == a[0, 0]).all()  # nenhum pixel do marca-texto
    el["motion"] = {"tracks": {"reveal_x": k((0, 1.0, "linear"))}}
    p.write_text(json.dumps(d))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / "h1.png",
                           "--t-ms", 2500)
    assert code == 0, res
    assert (np.abs(px(tmp_path / "h1.png") - np.array([255, 230, 0])).sum(axis=2) < 60).sum() > 1000


def test_highlight_text_box_measured(tmp_path, run_studio, update_golden):
    from PIL import ImageFont

    d = load("highlight_text")
    el = d["scene"]["visual_elements"][0]
    f = ImageFont.truetype(os.path.join(FIXTURES, el["font"]["key"]), el["font_size"])
    asc, desc = f.getmetrics()
    p = frame(run_studio, "highlight_text", 2500, tmp_path / "t.png")
    a = px(p)
    m = np.abs(a - np.array([255, 230, 0])).sum(axis=2) < 60
    ys, xs = np.where(m)
    pad = el["padding"]
    import math
    assert abs((xs.max() - xs.min() + 1) - (math.ceil(f.getlength(el["text"])) + 2 * pad)) <= 2
    assert abs((ys.max() - ys.min() + 1) - (asc + desc + 2 * pad)) <= 2
    golden = os.path.join(GOLDEN, "highlight_text_2500.png")
    if update_golden:
        shutil.copy(p, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(p, golden) >= 35.0


def test_highlight_text_without_font_is_2(tmp_path):
    d = load("highlight_text")
    del d["scene"]["visual_elements"][0]["font"]
    from studio.cli import main
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    assert main(["frame", "--input", str(p), "--storage-root", FIXTURES, "--out", str(tmp_path / "x.png"),
                 "--t-ms", "0"]) == 2
