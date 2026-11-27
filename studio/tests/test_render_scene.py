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
    # Geometria/tempo são exatos (render sem encode == `frame`: PSNR > 130 dB); a diferença é só perda do
    # x264 (crf 23 veryfast) no clipe de alto detalhe com zoom: 34.1 dB medido, 37.7 dB em quality=high.
    assert psnr(str(mid), str(ref)) >= (33.0 if case == "video_segments_zoom" else 35.0)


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
                      "--out", x, "--junction-frames", "999")[0] == 2  # N < 2T+1
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                      tmp_path, "--out", x)[0] == 3


# ---------------- V5: transições ----------------
TRANSITIONS = ["fade", "fade_white", "zoom_in", "zoom_out", "slide_left", "slide_right", "slide_up",
               "slide_down", "blur"]


@pytest.mark.parametrize("tt", TRANSITIONS)
def test_transition_golden(tt, tmp_path, run_studio, update_golden):
    import shutil
    from conftest import GOLDEN
    name = f"transition_{tt}"
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path(name), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0, res
    n = 60  # 2 s a 30 fps; janela de 0.6 s = 18 quadros
    assert ffprobe(str(out))["streams"][0]["nb_read_frames"] == str(n)
    # meio da entrada (9) e último quadro (59); meio da cena (30) igual ao sem transição
    for idx, tag in ((9, "mid"), (n - 1, "last")):
        png = tmp_path / f"{tag}.png"
        extract(str(out), idx, png)
        golden = os.path.join(GOLDEN, f"{name}_{tag}.png")
        if update_golden:
            shutil.copy(png, golden)
        assert os.path.isfile(golden), "rode `pytest --update-golden`"
        assert psnr(str(png), golden) >= 35.0


@pytest.mark.parametrize("tt", TRANSITIONS)
def test_transition_center_equals_plain(tt, tmp_path, run_studio):
    d = json.load(open(resolved_path(f"transition_{tt}")))
    plain = json.loads(json.dumps(d))
    plain["settings"]["transitions"]["enabled"] = False
    outs = []
    for k, dd in (("t", d), ("p", plain)):
        rp = tmp_path / f"{k}.json"
        rp.write_text(json.dumps(dd))
        o = tmp_path / f"{k}.mp4"
        assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", o)[0] == 0
        png = tmp_path / f"{k}.png"
        extract(str(o), 30, png)
        outs.append(png)
    assert psnr(str(outs[0]), str(outs[1])) >= 35.0


@pytest.mark.parametrize("tt", TRANSITIONS)
def test_transition_frame_ignores(tt, tmp_path, run_studio):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    d = json.load(open(resolved_path(f"transition_{tt}")))
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    d["settings"]["transitions"]["enabled"] = False
    rq = tmp_path / "q.json"
    rq.write_text(json.dumps(d))
    for r, o in ((rp, a), (rq, b)):
        assert run_studio("frame", "--input", r, "--storage-root", FIXTURES, "--out", o, "--t-ms", "100")[0] == 0
    assert psnr(str(a), str(b)) >= 60.0


def test_transition_unknown_is_5(tmp_path, run_studio):
    d = json.load(open(resolved_path("transition_fade")))
    d["settings"]["transitions"]["type"] = "wipe_diagonal"
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    code, res = run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", tmp_path / "o.mp4")
    assert code == 5


# ---------------- junctions: keyframes e transição por lado ----------------
def keyframes(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=flags",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return [i for i, ln in enumerate(r.stdout.splitlines()) if ln.startswith("K")]


def test_junction_keyframes(tmp_path, run_studio):
    d = json.load(open(resolved_path("video_segments_zoom")))
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", resolved_path("video_segments_zoom"), "--storage-root",
                      FIXTURES, "--out", out, "--junction-frames", "15")[0] == 0
    kf = keyframes(out)
    assert {0, 15, n - 15} <= set(kf)


def test_junction_too_short(tmp_path, run_studio):
    d = json.load(open(resolved_path("color_classic")))
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                           FIXTURES, "--out", out, "--junction-frames", str((n - 1) // 2 + 1))
    assert code == 2 and res["error"] == "invalid_input" and not out.exists()
    # no limite (N == 2T+1) passa
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                      FIXTURES, "--out", out, "--junction-frames", str((n - 1) // 2))[0] == 0


@pytest.mark.parametrize("sides", [(False, True), (True, False), (False, False)])
def test_transition_per_side(sides, tmp_path, run_studio):
    d = json.load(open(resolved_path("video_segments_zoom")))
    d["settings"]["transitions"] = {"enabled": True, "type": "fade", "duration": 0.5, "in": sides[0],
                                    "out": sides[1]}
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 0
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    first, last = tmp_path / "f.png", tmp_path / "l.png"
    extract(str(out), 0, first)
    extract(str(out), n - 1, last)

    def mean(p):
        return float(np.asarray(Image.open(p).convert("L")).mean())

    assert (mean(first) < 5) == sides[0]
    assert (mean(last) < 30) == sides[1]
