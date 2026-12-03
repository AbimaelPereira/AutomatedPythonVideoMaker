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


def _wrap_case(**limits):
    with open(resolved_path("text_box_wrap")) as f:
        r = json.load(f)
    r["scene"]["visual_elements"][0].update(limits)
    return r


def _run(run_studio, tmp_path, command, r, *extra):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(r))
    return run_studio(command, "--input", p, "--storage-root", FIXTURES, *extra)


@pytest.mark.parametrize("limits", [{"max_lines": 2}, {"max_height": 90}, {"max_height": "15%"},
                                    {"max_lines": 3, "min_font_size": 12, "max_height": "50%"}])
def test_limits_shrink_until_fit(limits, tmp_path, run_studio):
    code, res = _run(run_studio, tmp_path, "layout", _wrap_case(**limits))
    assert code == 0, res
    e = res["elements"][0]
    assert e["fits"] and e["font_size"]["effective"] < 44, e
    assert e["lines"] <= limits.get("max_lines", 99)
    assert e["max_height_px"] is None or e["rect"]["h"] <= e["max_height_px"]
    out = tmp_path / "f.png"
    code, res = _run(run_studio, tmp_path, "frame", _wrap_case(**limits), "--out", out)
    assert code == 0 and in_safe(content_bbox(out)), res


def test_max_height_overflow(tmp_path, run_studio):
    r = _wrap_case(max_height=40, min_font_size=30)
    code, res = _run(run_studio, tmp_path, "layout", r)
    e = res["elements"][0]
    assert e["violations"] == ["max_height", "min_font_size"] and e["rect"]["h"] == 40, res
    code, res = _run(run_studio, tmp_path, "frame", r, "--out", tmp_path / "f.png")
    assert code == 2 and res["error"] == "text_overflow" and "max_height=40px: " in res["message"], res


def test_safe_height_without_limits_only_clips(tmp_path, run_studio):
    r = _wrap_case(text="palavra\n" * 100)
    code, res = _run(run_studio, tmp_path, "layout", r)
    e = res["elements"][0]
    assert code == 0 and e["fits"] and e["font_size"]["effective"] == 6 and e["rect"]["h"] == 480, res
    assert _run(run_studio, tmp_path, "frame", r, "--out", tmp_path / "f.png")[0] == 0
    # com qualquer limite informado, a mesma sobra vira erro
    r = _wrap_case(text="palavra\n" * 100, min_font_size=6)
    code, res = _run(run_studio, tmp_path, "layout", r)
    assert res["elements"][0]["violations"] == ["min_font_size"], res
    assert _run(run_studio, tmp_path, "frame", r, "--out", tmp_path / "g.png")[0] == 2
