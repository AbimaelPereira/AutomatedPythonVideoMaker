"""V1 `text_box`: golden de quadro, render-scene (ffprobe) e bbox dentro da safe area."""

import json
import os
import shutil
import subprocess

import pytest
from PIL import Image, ImageChops

from conftest import FIXTURES, GOLDEN, resolved_path
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg

CASES = ["text_box_basic", "text_box_bg_radius", "text_box_wrap", "text_box_image"]
SAFE = (20, 40, 360 - 20, 640 - 120)  # left, top, right, bottom (fixtures)


def content_bbox(path):
    """Caixa de tudo que difere do fundo liso (cena sem legenda)."""
    img = Image.open(path).convert("RGB")
    bgc = img.getpixel((0, 0))
    diff = ImageChops.difference(img, Image.new("RGB", img.size, bgc)).convert("L")
    return diff.point(lambda v: 255 if v else 0).getbbox()


def in_safe(box):
    return box is not None and box[0] >= SAFE[0] and box[1] >= SAFE[1] and box[2] <= SAFE[2] and box[3] <= SAFE[3]


@pytest.mark.parametrize("case", CASES)
def test_text_box_golden(case, tmp_path, run_studio, update_golden):
    out = tmp_path / f"{case}.png"
    code, res = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and res["ok"], res
    golden = os.path.join(GOLDEN, f"{case}.png")
    if update_golden:
        shutil.copy(out, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(str(out), golden) >= 35.0


@pytest.mark.parametrize("case", CASES)
def test_text_box_bbox_in_safe_area(case, tmp_path, run_studio):
    out = tmp_path / "f.png"
    code, _ = run_studio("frame", "--input", resolved_path(case), "--storage-root", FIXTURES, "--out", out)
    assert code == 0
    box = content_bbox(out)
    assert in_safe(box), (box, SAFE)


def test_text_box_oversize_shrinks(tmp_path, run_studio):
    r = json.load(open(resolved_path("text_box_wrap")))
    r["scene"]["visual_elements"][0]["font_size"] = 200
    p = tmp_path / "r.json"
    p.write_text(json.dumps(r))
    out = tmp_path / "f.png"
    code, res = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", out)
    assert code == 0, res
    assert in_safe(content_bbox(out))


def test_text_box_render_scene_props(tmp_path, run_studio):
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("text_box_wrap"), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0 and res["ok"], res
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-count_frames",
                        str(out)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"]
    assert [x["codec_type"] for x in s] == ["video"]
    assert s[0]["pix_fmt"] == "yuv420p" and s[0]["r_frame_rate"] == "30/1"
    assert int(s[0]["nb_read_frames"]) == 90
