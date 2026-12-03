"""`text_reveal` (letra/palavra): goldens antes/meio/fim, fim = text_box equivalente, APNG único, erros."""

import copy
import glob
import json
import os
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path
from studio.cli import main
from studio.elements import text_reveal
from studio.schema import parse_resolved
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg

# fps 30 (quality low): reveal_t = 1.0 s = quadro 30; 960 ms = um quadro antes
GOLD = [("text_reveal_letter", 960), ("text_reveal_letter", 1280), ("text_reveal_letter", 2500),
        ("text_reveal_word", 960), ("text_reveal_word", 1160), ("text_reveal_word", 2500)]


def load(name):
    return json.load(open(resolved_path(name)))


def frame(run_studio, data, t, out, tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(data))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", out, "--t-ms", t)
    assert code == 0 and res["ok"] is True, res
    return str(out)


@pytest.mark.parametrize("case,t", GOLD)
def test_text_reveal_golden(case, t, tmp_path, run_studio, update_golden):
    p = frame(run_studio, load(case), t, tmp_path / "f.png", tmp_path)
    golden = os.path.join(GOLDEN, f"{case}_{t}.png")
    if update_golden:
        shutil.copy(p, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(p, golden) >= 35.0


@pytest.mark.parametrize("case", ["text_reveal_letter", "text_reveal_word"])
def test_empty_before_and_full_after_equals_text_box(case, tmp_path, run_studio):
    d = load(case)
    before = np.asarray(Image.open(frame(run_studio, d, 960, tmp_path / "a.png", tmp_path)).convert("RGB")).astype(int)
    assert (before == before[0, 0]).all()  # um quadro antes de reveal_t: nada
    mid = np.asarray(Image.open(frame(run_studio, d, 1160, tmp_path / "m.png", tmp_path)).convert("RGB")).astype(int)
    assert not (mid == mid[0, 0]).all()
    el = d["scene"]["visual_elements"][0]
    tb = copy.deepcopy(d)
    tb["scene"]["visual_elements"] = [{
        "type": "text_box", "text": el["text"], "font": el["font"], "font_size": el["font_size"],
        "color": el["color"], "background_color": None, "padding": text_reveal.margin(parse_resolved(d).scene.visual_elements[0]),
        "radius": 0, "align": el["align"], "stroke_color": None, "stroke_width": 0, "placement": el["placement"],
    }]
    if el["shadow"]:  # sombra não existe no text_box: compara sem ela
        d = copy.deepcopy(d)
        d["scene"]["visual_elements"][0]["shadow"] = None
        tb_ref = tb
    else:
        tb_ref = tb
    # padding do text_reveal depende da sombra: usa o mesmo valor nos dois lados
    tb_ref["scene"]["visual_elements"][0]["padding"] = text_reveal.margin(parse_resolved(d).scene.visual_elements[0])
    end = frame(run_studio, d, 2500, tmp_path / "e.png", tmp_path)
    ref = frame(run_studio, tb_ref, 2500, tmp_path / "r.png", tmp_path)
    assert psnr(end, ref) >= 35.0


def test_single_apng_in_work_dir(tmp_path):
    out = tmp_path / "o.mp4"
    wd = tmp_path / "work"
    wd.mkdir()
    code = main(["render-scene", "--work-dir", str(wd), "--keep-work", "--input", resolved_path("text_reveal_letter"),
                 "--storage-root", FIXTURES, "--out", str(out)])
    assert code == 0
    assert len(glob.glob(str(wd / "**" / "*.apng"), recursive=True)) == 1
    assert len(glob.glob(str(wd / "**" / "text_reveal*.png"), recursive=True)) == 0


def test_units_and_window():
    from PIL import ImageFont

    f = ImageFont.truetype(os.path.join(FIXTURES, "assets/fonts/Inter/Inter-700.ttf"), 40)
    lines = ["O segredo", "do dinheiro"]
    letters = text_reveal.units(lines, f, "letter", "center", 300, 0, 48)
    words = text_reveal.units(lines, f, "word", "center", 300, 0, 48)
    assert len(letters) == 8 + 10 and [w[0] for w in words] == ["O", "segredo", "do", "dinheiro"]
    assert words[2][2] == 1 and words[0][1] < words[1][1]


def test_validation(tmp_path):
    d = load("text_reveal_letter")
    p = tmp_path / "r.json"

    def code(dd):
        p.write_text(json.dumps(dd))
        return main(["validate", "--input", str(p)])

    assert code(d) == 0
    bad = copy.deepcopy(d)
    bad["scene"]["visual_elements"][0]["ease"] = "nope"
    assert code(bad) == 5
    bad = copy.deepcopy(d)
    bad["scene"]["visual_elements"][0]["reveal_t"] = 9
    assert code(bad) == 2
    bad = copy.deepcopy(d)
    bad["scene"]["visual_elements"][0]["unit"] = "line"
    assert code(bad) == 2


def test_too_many_units(tmp_path, run_studio):
    d = load("text_reveal_letter")
    d["scene"]["visual_elements"][0]["text"] = "abc " * 200
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / "x.png")
    assert code == 2, res


def test_render_scene_timing(tmp_path):
    """No mp4: quadro 29 vazio, quadro 30 (= reveal_t) = 1º quadro da janela, último = texto completo."""
    import subprocess

    out = tmp_path / "o.mp4"
    assert main(["render-scene", "--input", resolved_path("text_reveal_letter"), "--storage-root", FIXTURES,
                 "--out", str(out)]) == 0

    def fr(n):
        png = tmp_path / f"f{n}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vf", f"select=eq(n\\,{n})", "-frames:v", "1",
                        str(png)], check=True)
        return np.asarray(Image.open(png).convert("RGB")).astype(int)

    a, b, c, first = fr(29), fr(33), fr(89), fr(30)
    def ink(x):  # pixels que diferem do fundo (mp4 tem ruído de compressão)
        return int((np.abs(x - x[0, 0]).sum(axis=2) > 60).sum())

    assert ink(a) == 0
    assert ink(first) > 0
    assert ink(c) > ink(b) > 0


def test_limits(tmp_path, run_studio):
    d = load("text_reveal_letter")
    el = d["scene"]["visual_elements"][0]
    p = tmp_path / "r.json"
    el.update(max_lines=1, min_font_size=10)
    p.write_text(json.dumps(d))
    code, res = run_studio("layout", "--input", p, "--storage-root", FIXTURES)
    assert code == 0, res
    e = res["elements"][0]
    assert e["fits"] and e["lines"] == 1 and 10 <= e["font_size"]["effective"] < 44, e
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / "a.png")
    assert code == 0, res
    el.update(min_font_size=44)
    p.write_text(json.dumps(d))
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", tmp_path / "b.png")
    assert code == 2 and res["error"] == "text_overflow" and "elemento 0 (text_reveal)" in res["message"], res
    code, res = run_studio("layout", "--input", p, "--storage-root", FIXTURES)
    assert code == 0 and res["elements"][0]["violations"] == ["max_lines", "min_font_size"], res
