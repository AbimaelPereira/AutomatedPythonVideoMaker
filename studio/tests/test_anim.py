"""V3: animation de entrada/saída e motion de elemento (golden por PSNR, `frame` em t)."""

import os
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg

# janela do elemento 0.5-2.5 s, animação de 500 ms
IN_T = (500, 750, 1000)
OUT_T = (2000, 2250, 2499)
ANIMS = ["fade", "slide_up", "zoom", "pop"]


def frame(run_studio, case, t, out):
    code, res = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES,
                           "--out", out, "--t-ms", t, "--scale", "0.5")
    assert code == 0 and res["ok"] is True, res
    return str(out)


def check_golden(path, name, update):
    golden = os.path.join(GOLDEN, name + ".png")
    if update:
        shutil.copy(path, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(path, golden) >= 35.0


@pytest.mark.parametrize("anim", ANIMS)
@pytest.mark.parametrize("t", IN_T + OUT_T)
def test_animation_golden(anim, t, tmp_path, run_studio, update_golden):
    p = frame(run_studio, f"anim_{anim}", t, tmp_path / "f.png")
    check_golden(p, f"anim_{anim}_{t}", update_golden)


@pytest.mark.parametrize("anim", ANIMS)
def test_animation_intermediate(anim, tmp_path, run_studio):
    a = frame(run_studio, f"anim_{anim}", 500, tmp_path / "a.png")
    b = frame(run_studio, f"anim_{anim}", 750, tmp_path / "b.png")
    c = frame(run_studio, f"anim_{anim}", 1000, tmp_path / "c.png")
    assert psnr(a, b) < 40 and psnr(b, c) < 40  # estado intermediário distinto
    d = frame(run_studio, f"anim_{anim}", 2000, tmp_path / "d.png")
    assert psnr(c, d) > 45  # entrada termina igual ao estado parado


def test_fade_start_is_invisible(tmp_path, run_studio):
    a = frame(run_studio, "anim_fade", 500, tmp_path / "a.png")
    px = np.asarray(Image.open(a).convert("RGB"))
    assert (px == px[0, 0]).all()


@pytest.mark.parametrize("t", [0, 2900])
def test_element_motion_golden(t, tmp_path, run_studio, update_golden):
    p = frame(run_studio, "element_motion_zoom_in", t, tmp_path / "f.png")
    check_golden(p, f"element_motion_zoom_in_{t}", update_golden)


def test_element_motion_changes(tmp_path, run_studio):
    a = frame(run_studio, "element_motion_zoom_in", 0, tmp_path / "a.png")
    b = frame(run_studio, "element_motion_zoom_in", 2900, tmp_path / "b.png")
    assert psnr(a, b) < 40


def test_render_scene_with_animation(tmp_path, run_studio):
    out = tmp_path / "s.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("anim_slide_up"),
                           "--storage-root", FIXTURES, "--out", out)
    assert code == 0, res
