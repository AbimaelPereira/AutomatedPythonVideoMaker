"""`studio render-scene`: encode da cena, contagem de quadros, fade, erros."""

import json
import math
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, resolved_path
from test_frame import psnr

pytestmark = pytest.mark.needs_ffmpeg

CASES = ["color_classic", "video_segments_zoom"]


def ffprobe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                        "-count_frames", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def extract(mp4, idx, out):
    """Quadro de índice `idx` (decodificação exata, sem seek)."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mp4, "-vf", f"select=eq(n\\,{idx})", "-frames:v", "1",
                    str(out)], check=True)


@pytest.mark.parametrize("case", CASES)
def test_render_scene_props(case, tmp_path, run_studio):
    rp = resolved_path(case)
    dur = json.load(open(rp))["scene"]["duration_ms"]
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and res["ok"], res
    assert not os.path.exists(str(out) + ".tmp")
    streams = ffprobe(str(out))["streams"]
    assert [s["codec_type"] for s in streams] == ["video"]  # sem áudio
    v = streams[0]
    n = round(dur * 30 / 1000)
    assert v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p"
    assert v["r_frame_rate"] == "30/1"
    assert int(v["nb_frames"]) == n == int(v["nb_read_frames"])
    assert (v["width"], v["height"]) == (360, 640)
    assert res["probe"]["frames"] == n
    # quadro do meio ≈ `frame`
    ref = tmp_path / "ref.png"
    assert run_studio("frame", "--input", rp, "--storage-root", FIXTURES, "--out", ref)[0] == 0
    mid = tmp_path / "mid.png"
    extract(str(out), math.ceil(dur / 2 * 30 / 1000), mid)  # `frame` pega o 1o quadro com pts >= t
    assert psnr(str(mid), str(ref)) >= 35.0


def test_keyframe_at_zero(tmp_path, run_studio):
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root", FIXTURES,
                      "--out", out)[0] == 0
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=flags",
                        "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True)
    assert r.stdout.splitlines()[0].startswith("K")


def test_fade_black_at_edges(tmp_path, run_studio):
    d = json.load(open(resolved_path("video_segments_zoom")))
    d["settings"]["transitions"] = {"enabled": True, "type": "fade", "duration": 0.5}
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 0
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    first, last, mid = tmp_path / "f.png", tmp_path / "l.png", tmp_path / "m.png"
    extract(str(out), 0, first)
    extract(str(out), n - 1, last)
    extract(str(out), n // 2, mid)

    def mean(p):
        return float(np.asarray(Image.open(p).convert("L")).mean())

    assert mean(first) < 5 and mean(last) < mean(mid) / 4 and mean(mid) > 60


def test_failure_leaves_no_tmp(tmp_path, run_studio):
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                           FIXTURES, "--out", out, "--ffmpeg", "false")
    assert code == 4 and res["error"] == "ffmpeg_failed"
    assert not os.path.exists(str(out) + ".tmp") and not out.exists()


def test_errors(tmp_path, run_studio):
    bad = tmp_path / "b.json"
    bad.write_text("{}")
    x = tmp_path / "x.mp4"
    assert run_studio("render-scene", "--input", bad, "--storage-root", FIXTURES, "--out", x)[0] == 2
    assert run_studio("render-scene", "--input", resolved_path("image_scene"), "--storage-root", FIXTURES,
                      "--out", x)[0] == 2
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root", FIXTURES,
                      "--out", x, "--overlap-frames", "3")[0] == 5
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                      tmp_path, "--out", x)[0] == 3
