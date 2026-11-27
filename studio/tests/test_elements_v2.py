"""Elementos `video` e `directory` (V2): goldens em t=500, congelamento e troca de segmento."""

import os
import shutil

import pytest

from conftest import FIXTURES, GOLDEN, resolved_path
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg


def frame(run_studio, tmp_path, case, t_ms, name=None):
    out = tmp_path / f"{name or case}_{t_ms}.png"
    code, res = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES,
                           "--out", out, "--t-ms", t_ms)
    assert code == 0 and res["ok"] is True, res
    return str(out)


@pytest.mark.parametrize("case", ["el_video_opaque", "el_video_alpha", "el_directory"])
def test_golden(case, tmp_path, run_studio, update_golden):
    out = frame(run_studio, tmp_path, case, 500)
    golden = os.path.join(GOLDEN, f"{case}.png")
    if update_golden:
        shutil.copy(out, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(out, golden) >= 35.0


def test_alpha_shows_background(tmp_path, run_studio):
    """Fora do disco o fundo (bg.jpg) aparece: o quadro difere do mesmo sem o elemento."""
    import numpy as np
    from PIL import Image

    px = np.asarray(Image.open(frame(run_studio, tmp_path, "el_video_alpha", 500)).convert("RGB"))
    bg = np.asarray(Image.open(os.path.join(FIXTURES, "assets/images/bg.jpg")).convert("RGB"))
    assert (px[2:6, 2:6] == bg[2:6, 2:6]).all() or abs(px[4, 4].astype(int) - bg[4, 4]).max() < 12
    assert psnr(frame(run_studio, tmp_path, "el_video_alpha", 500), os.path.join(FIXTURES, "assets/images/bg.jpg")) < 40


def test_short_video_freezes(tmp_path, run_studio):
    a = frame(run_studio, tmp_path, "el_video_short", 1500)
    b = frame(run_studio, tmp_path, "el_video_short", 2500)
    assert psnr(a, b) >= 45.0
    assert psnr(frame(run_studio, tmp_path, "el_video_short", 200), a) < 45.0


def test_directory_second_segment(tmp_path, run_studio):
    a = frame(run_studio, tmp_path, "el_directory", 500)
    b = frame(run_studio, tmp_path, "el_directory", 1500)
    assert psnr(a, b) < 35.0
    # 2º segmento = clip2.mp4 (mesmo quadro que o elemento video com clip2 em t=500 relativo)
    d = frame(run_studio, tmp_path, "el_directory", 1500, "dirb")
    assert psnr(b, d) >= 45.0


def test_render_scene_video_elements(tmp_path, run_studio):
    for case in ["el_video_opaque", "el_video_alpha", "el_directory", "el_video_short"]:
        out = tmp_path / f"{case}.mp4"
        code, res = run_studio("render-scene", "--input", resolved_path(case), "--storage-root",
                               FIXTURES, "--out", out)
        assert code == 0, res
