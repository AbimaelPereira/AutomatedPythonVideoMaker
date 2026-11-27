"""`studio frame` contra goldens (PSNR >= 35 dB) e propriedades do quadro."""

import os
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path

pytestmark = pytest.mark.needs_ffmpeg

CASES = ["color_classic", "image_karaoke_element", "video_segments_zoom", "image_scene"]


def psnr(a: str, b: str) -> float:
    x = np.asarray(Image.open(a).convert("RGB"), dtype=np.float64)
    y = np.asarray(Image.open(b).convert("RGB"), dtype=np.float64)
    assert x.shape == y.shape, f"tamanhos diferem: {x.shape} vs {y.shape}"
    mse = float(np.mean((x - y) ** 2))
    return 99.0 if mse == 0 else 10 * np.log10(255.0**2 / mse)


@pytest.mark.parametrize("case", CASES)
def test_frame_golden(case, tmp_path, run_studio, update_golden):
    out = tmp_path / f"{case}.png"
    code, res = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0 and res["ok"] is True, res
    assert res["probe"]["codec"] == "png"
    assert (res["probe"]["width"], res["probe"]["height"]) == (360, 640)
    golden = os.path.join(GOLDEN, f"{case}.png")
    if update_golden:
        os.makedirs(GOLDEN, exist_ok=True)
        shutil.copy(out, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(str(out), golden) >= 35.0


def test_frame_scale_and_t(tmp_path, run_studio):
    out = tmp_path / "half.png"
    code, res = run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root",
                           FIXTURES, "--out", out, "--scale", "0.5", "--t-ms", "0")
    assert code == 0
    assert (res["probe"]["width"], res["probe"]["height"]) == (180, 320)
    # t=0: ainda sem fala -> quadro é só a cor de fundo
    px = np.asarray(Image.open(out).convert("RGB"))
    assert (px == px[0, 0]).all()


def test_subtitle_visible_only_in_speech(tmp_path, run_studio):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root", FIXTURES,
               "--out", a, "--t-ms", "100")
    run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root", FIXTURES,
               "--out", b, "--t-ms", "1500")
    assert psnr(str(a), str(b)) < 35.0  # legenda muda o quadro


def test_work_dir_kept(tmp_path, run_studio):
    wd = tmp_path / "wd"
    code, _ = run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root",
                         FIXTURES, "--out", tmp_path / "o.png", "--work-dir", wd)
    assert code == 0 and (wd / "scene.ass").is_file() and (wd / "font_scale.json").is_file()
