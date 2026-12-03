"""`progress_bar`: fração, largura preenchida, ponta redonda, porcentagem, APNG único, validação."""

import copy
import glob
import json
import os
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path
from studio.cli import main
from studio.elements import progress_bar
from studio.fx import easing
from studio.schema import parse_resolved
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg

# fps 30 (quality low), start_t = 0.5, duration 2.0: início (from), meio ("50%"), fim ("100%")
GOLD = [500, 1500, 2800]
BG, FILL, TRACK = (255, 255, 255), (14, 13, 15), (230, 230, 232)


def load():
    return json.load(open(resolved_path("progress_bar_percent")))


def element(d=None):
    return parse_resolved(d or load()).scene.visual_elements[0]


def bare(**kw):
    """Resolved sem porcentagem: canvas = trilho."""
    d = load()
    d["scene"]["visual_elements"][0].update(percent=None, **kw)
    return d


def frame(run_studio, data, t, out, tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(data))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", out, "--t-ms", t)
    assert code == 0 and res["ok"] is True, res
    return np.asarray(Image.open(out).convert("RGB")).astype(int)


def near(a, color, tol=12):
    return np.abs(a - np.array(color)).max(axis=-1) <= tol


def geom(a):
    """(x0, x1, y0, y1) do trilho + preenchimento (tudo que não é fundo)."""
    ys, xs = np.where(np.abs(a - np.array(BG)).sum(axis=2) > 12)
    return xs.min(), xs.max() + 1, ys.min(), ys.max() + 1


def test_frac():
    el = element()
    f = 1 / 30
    assert progress_bar.frac(el, el.start_t - f) == el.from_ == progress_bar.frac(el, el.start_t)
    assert progress_bar.frac(el, el.start_t + el.duration / 2) == pytest.approx(easing.py(el.ease, 0.5))
    assert progress_bar.frac(el, el.start_t + el.duration / 4) == pytest.approx(easing.py(el.ease, 0.25))
    assert progress_bar.frac(el, el.start_t + el.duration) == el.to == progress_bar.frac(el, 99)
    d = load()
    d["scene"]["visual_elements"][0].update({"from": 0.2, "to": 0.7, "ease": "out_back"})
    el = element(d)
    assert progress_bar.frac(el, 0) == 0.2 and progress_bar.frac(el, 2.5) == 0.7
    assert all(0 <= progress_bar.frac(el, i / 100) <= 1 for i in range(300))
    assert [progress_bar.label(p) for p in (0, 0.5, 0.996, 1)] == ["0%", "50%", "100%", "100%"]


@pytest.mark.parametrize("t", [500, 1000, 1200, 1500, 2000, 2800])
def test_filled_width(t, tmp_path, run_studio):
    d = bare()
    a = frame(run_studio, d, t, tmp_path / "f.png", tmp_path)
    x0, x1, y0, y1 = geom(a)
    row = a[(y0 + y1) // 2, x0:x1]
    p = progress_bar.frac(element(d), t / 1000)
    assert abs(int(near(row, FILL, 100).sum()) - p * (x1 - x0)) <= 2
    assert (x1 - x0, y1 - y0) == (288, 18)  # 90% de 320; altura = height


def test_round_tip_and_track(tmp_path, run_studio):
    a = frame(run_studio, bare(), 1500, tmp_path / "f.png", tmp_path)
    x0, x1, y0, y1 = geom(a)
    tip = x0 + (x1 - x0) // 2  # p = 0.5
    cy = (y0 + y1) // 2
    assert near(a[cy, tip - 3], FILL) and near(a[cy, tip + 3], TRACK)
    for y in (y0, y1 - 1):  # canto do preenchimento: trilho, não preenchimento
        assert near(a[y, tip - 1], TRACK, 25)
    assert near(a[y0, x0], BG)  # canto do trilho: fundo
    assert ((a[:, :, 0] > 40) & (a[:, :, 0] < 200))[y0:y1, tip - 10:tip + 1].any()  # antialias


@pytest.mark.parametrize("p", [0.0, 0.02])
def test_tiny_fill(p, tmp_path, run_studio):
    """p = 0 não desenha; 0 < p*W < height = cápsula cortada, dentro da ponta do trilho."""
    a = frame(run_studio, bare(**{"from": p, "to": p}), 1500, tmp_path / "f.png", tmp_path)
    x0, x1, y0, y1 = geom(a)
    ys, xs = np.where(near(a, FILL, 100))
    if p == 0:
        assert len(xs) == 0 and x1 - x0 == 288
    else:
        assert x0 <= xs.min() and abs((xs.max() + 1 - x0) - p * 288) <= 2
        assert near(a[y0, x0], BG)


def test_no_track(tmp_path, run_studio):
    a = frame(run_studio, bare(track_color=None), 1500, tmp_path / "f.png", tmp_path)
    x0, x1, _, _ = geom(a)
    assert abs((x1 - x0) - 144) <= 2


@pytest.mark.parametrize("position", ["right", "left", "above", "inside"])
def test_percent_positions(position, tmp_path, run_studio):
    d = load()
    d["scene"]["visual_elements"][0]["percent"].update(position=position, color="#FF0000")
    a = frame(run_studio, d, 2800, tmp_path / "f.png", tmp_path)
    red = (a[:, :, 0] > 180) & (a[:, :, 1] < 80) & (a[:, :, 2] < 80)
    ty, tx = np.where(red)
    by, bx = np.where(near(a, FILL))
    assert len(tx) > 50 and len(bx) > 500
    assert tx.min() >= 20 and tx.max() < 340  # dentro da área segura
    if position == "right":
        assert tx.min() > bx.max()
    elif position == "left":
        assert tx.max() < bx.min()
    elif position == "above":
        assert ty.max() < by.min()
    else:
        assert bx.min() < tx.min() and tx.max() < bx.max()


def test_inside_outside_fill_when_short(tmp_path, run_studio):
    d = load()
    el = d["scene"]["visual_elements"][0]
    el.update({"from": 0.05, "to": 0.05})
    el["percent"].update(position="inside", color="#FF0000")
    a = frame(run_studio, d, 1500, tmp_path / "f.png", tmp_path)
    _, tx = np.where((a[:, :, 0] > 180) & (a[:, :, 1] < 80) & (a[:, :, 2] < 80))
    _, bx = np.where(near(a, FILL))
    assert tx.min() > bx.max()


@pytest.mark.parametrize("t", GOLD)
def test_golden(t, tmp_path, run_studio, update_golden):
    frame(run_studio, load(), t, tmp_path / "f.png", tmp_path)
    golden = os.path.join(GOLDEN, f"progress_bar_percent_{t}.png")
    if update_golden:
        shutil.copy(tmp_path / "f.png", golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(str(tmp_path / "f.png"), golden) >= 35.0


def test_single_apng_and_render_timing(tmp_path):
    """No mp4: parado em `from` até start_t (quadro 15), quadro 45 = ease(0.5), quadro 75 em diante = `to`."""
    out, wd = tmp_path / "o.mp4", tmp_path / "work"
    wd.mkdir()
    p = tmp_path / "r.json"
    p.write_text(json.dumps(bare(**{"from": 0.25})))
    assert main(["render-scene", "--work-dir", str(wd), "--keep-work", "--input", str(p),
                 "--storage-root", FIXTURES, "--out", str(out)]) == 0
    assert len(glob.glob(str(wd / "**" / "progress_bar*.png"), recursive=True)) == 1
    el = element(bare(**{"from": 0.25}))
    for n in (0, 14, 15, 30, 45, 60, 75, 89):
        png = tmp_path / f"f{n}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vf", f"select=eq(n\\,{n})", "-frames:v", "1",
                        str(png)], check=True)
        a = np.asarray(Image.open(png).convert("RGB")).astype(int)
        x0, x1, y0, y1 = geom(a)
        filled = int(near(a[(y0 + y1) // 2, x0:x1], FILL, 100).sum())
        assert abs(filled - progress_bar.frac(el, n / 30) * 288) <= 2, n


def test_validation(tmp_path):
    p = tmp_path / "r.json"

    def code(**kw):
        d = load()
        d["scene"]["visual_elements"][0].update(kw)
        p.write_text(json.dumps(d))
        return main(["validate", "--input", str(p)])

    assert code() == 0
    assert code(percent=None, track_color=None) == 0
    assert code(**{"from": 0.8, "to": 0.2}) == 2
    assert code(to=1.5) == 2
    assert code(duration=0.01) == 2
    assert code(height=1) == 2
    assert code(radius=None) == 2
    assert code(start_t=9) == 2
    assert code(ease="nope") == 5
    d = load()
    img = json.load(open(resolved_path("image_scene")))
    el = copy.deepcopy(d["scene"]["visual_elements"][0])
    for key in ("start", "end", "animation", "motion"):
        el.pop(key)
    img["scene"]["visual_elements"] = [el]
    p.write_text(json.dumps(img))
    assert main(["validate", "--input", str(p)]) == 2  # não existe em cena de imagem


@pytest.mark.parametrize("kw", [{"from": 0, "to": 0.0001}, {"from": 0, "to": 1, "color": "#00000000"}])
def test_identical_pixels_become_static_png(kw, tmp_path):
    data = bare(**kw)
    data["scene"]["visual_elements"] *= 2  # o 2º elemento usa o cache do 1º
    p = tmp_path / "r.json"
    p.write_text(json.dumps(data))
    assert main(["render-scene", "--input", str(p), "--storage-root", FIXTURES, "--out", str(tmp_path / "o.mp4")]) == 0
