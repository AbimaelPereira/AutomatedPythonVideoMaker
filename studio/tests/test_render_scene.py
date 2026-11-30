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


def mean_l(p):
    return float(np.asarray(Image.open(p).convert("L")).mean())


def edge_resolved(tmp_path, name, **edge):
    """Fixture de intro/outro com `edge` sobreposto (ou removido com None)."""
    d = json.load(open(resolved_path(name)))
    for k, v in edge.items():
        d["settings"]["transitions"][k] = v
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    return d, rp


def test_intro_black_outro_white_on_video(tmp_path, run_studio):
    d = json.load(open(resolved_path("video_segments_zoom")))
    d["settings"]["transitions"]["intro"] = {"type": "fade", "frames": 15, "color": "black"}
    d["settings"]["transitions"]["outro"] = {"type": "fadewhite", "frames": 15, "color": "white"}
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 0
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    assert ffprobe(str(out))["streams"][0]["nb_read_frames"] == str(n)
    first, last, mid = tmp_path / "f.png", tmp_path / "l.png", tmp_path / "m.png"
    extract(str(out), 0, first)
    extract(str(out), n - 1, last)
    extract(str(out), n // 2, mid)
    assert mean_l(first) < 5 and mean_l(last) > 200 and 30 < mean_l(mid) < 200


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
                      "--out", x, "--transition-frames", "999")[0] == 2  # N < 2T+1
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                      tmp_path, "--out", x)[0] == 3


# ---------------- intro/outro ----------------
EDGES = {"transition_intro_fade": [(0, "first"), (9, "mid"), (18, "end")],
         "transition_outro_fadewhite": [(41, "start"), (50, "mid"), (59, "last")]}


@pytest.mark.parametrize("name", EDGES)
def test_edge_golden(name, tmp_path, run_studio, update_golden):
    import shutil
    from conftest import GOLDEN
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path(name), "--storage-root", FIXTURES,
                           "--out", out)
    assert code == 0, res
    n = 60  # 2 s a 30 fps; janela de 18 quadros; N inalterado
    assert ffprobe(str(out))["streams"][0]["nb_read_frames"] == str(n)
    for i, tag in EDGES[name]:
        png = tmp_path / f"{tag}.png"
        extract(str(out), i, png)
        golden = os.path.join(GOLDEN, f"{name}_{tag}.png")
        if update_golden:
            shutil.copy(png, golden)
        assert os.path.isfile(golden), "rode `pytest --update-golden`"
        assert psnr(str(png), golden) >= 35.0


def test_intro_first_black_then_scene(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 0
    d["settings"]["transitions"]["intro"] = None
    rq = tmp_path / "q.json"
    rq.write_text(json.dumps(d))
    po = tmp_path / "p.mp4"
    assert run_studio("render-scene", "--input", rq, "--storage-root", FIXTURES, "--out", po)[0] == 0
    a, b, c = tmp_path / "a.png", tmp_path / "b.png", tmp_path / "c.png"
    extract(str(out), 0, a)
    assert mean_l(a) < 5                          # quadro 0 preto
    extract(str(out), 18, b)
    extract(str(po), 18, c)
    assert psnr(str(b), str(c)) >= 35.0           # quadro I = cena
    extract(str(out), 40, b)
    extract(str(po), 40, c)
    assert psnr(str(b), str(c)) >= 35.0           # miolo intacto


def test_outro_last_white(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_outro_fadewhite")
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 0
    a = tmp_path / "a.png"
    extract(str(out), 59, a)
    assert mean_l(a) > 200


def test_edges_frame_ignores(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    d["settings"]["transitions"]["intro"] = None
    rq = tmp_path / "q.json"
    rq.write_text(json.dumps(d))
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    for r, o in ((rp, a), (rq, b)):
        assert run_studio("frame", "--input", r, "--storage-root", FIXTURES, "--out", o, "--t-ms", "100")[0] == 0
    assert psnr(str(a), str(b)) >= 60.0


def test_edge_unknown_is_5(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    d["settings"]["transitions"]["intro"]["type"] = "zoomin"  # fora do ffmpeg 4.4
    rp.write_text(json.dumps(d))
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", tmp_path / "o.mp4")[0] == 5


def test_edges_too_short_is_2(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    d["settings"]["transitions"]["outro"] = {"type": "fade", "frames": 43, "color": "black"}  # 18 + 43 + 1 > 60
    rp.write_text(json.dumps(d))
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)[0] == 2
    assert not out.exists()


def test_old_format_rejected(tmp_path, run_studio):
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    d["settings"]["transitions"]["enabled"] = True
    rp.write_text(json.dumps(d))
    assert run_studio("validate", "--input", rp)[0] == 2
    d, rp = edge_resolved(tmp_path, "transition_intro_fade")
    d["settings"]["junction"] = {"type": "fade", "frames": 15}
    rp.write_text(json.dumps(d))
    assert run_studio("validate", "--input", rp)[0] == 2


# ---------------- keyframes de transição e intro/outro ----------------
def keyframes(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=flags",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return [i for i, ln in enumerate(r.stdout.splitlines()) if ln.startswith("K")]


def test_transition_keyframes(tmp_path, run_studio):
    d = json.load(open(resolved_path("video_segments_zoom")))
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    out = tmp_path / "o.mp4"
    assert run_studio("render-scene", "--input", resolved_path("video_segments_zoom"), "--storage-root",
                      FIXTURES, "--out", out, "--transition-frames", "15")[0] == 0
    kf = keyframes(out)
    assert {0, 15, n - 15} <= set(kf)


def test_transition_too_short(tmp_path, run_studio):
    d = json.load(open(resolved_path("color_classic")))
    n = round(d["scene"]["duration_ms"] * 30 / 1000)
    out = tmp_path / "o.mp4"
    code, res = run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                           FIXTURES, "--out", out, "--transition-frames", str((n - 1) // 2 + 1))
    assert code == 2 and res["error"] == "invalid_input" and not out.exists()
    # no limite (N == 2T+1) passa
    assert run_studio("render-scene", "--input", resolved_path("color_classic"), "--storage-root",
                      FIXTURES, "--out", out, "--transition-frames", str((n - 1) // 2))[0] == 0


# ---------------- regressão: N quadros exatos com intro/outro (bug B) ----------------
def _frames(path):
    return int(ffprobe(str(path))["streams"][0]["nb_read_frames"])


def _render_n(tmp_path, run_studio, d, name="o.mp4"):
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps(d))
    out = tmp_path / name
    code, res = run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", out)
    assert code == 0, res
    return out, round(d["scene"]["duration_ms"] * 30 / 1000)


def test_image_bg_outro_1475_is_44_frames(tmp_path, run_studio):
    d = json.load(open(resolved_path("text_box_basic")))
    d["settings"]["background"]["visual"] = {"type": "image", "key": "assets/images/bg.jpg", "width": 1024,
                                              "height": 572}
    d["scene"]["duration_ms"] = 1475
    d["settings"]["transitions"]["outro"] = {"type": "fade", "frames": 12, "color": "black"}
    out, n = _render_n(tmp_path, run_studio, d)
    assert n == 44 and _frames(out) == 44


def test_color_bg_intro_3752_is_113_frames(tmp_path, run_studio):
    d = json.load(open(resolved_path("text_box_basic")))
    d["settings"]["background"]["visual"] = {"type": "color", "color": "#223344"}
    d["scene"]["duration_ms"] = 3752
    d["settings"]["transitions"]["intro"] = {"type": "fade", "frames": 12, "color": "black"}
    out, n = _render_n(tmp_path, run_studio, d)
    assert n == 113 and _frames(out) == 113


@pytest.mark.parametrize("frac_ms", [1475, 1480, 1485, 1490])  # n*1000/30: frações .25/.5/.75/...
@pytest.mark.parametrize("edges", ["intro", "outro", "both"])
def test_edges_exact_frames(frac_ms, edges, tmp_path, run_studio):
    d = json.load(open(resolved_path("text_box_basic")))
    d["scene"]["duration_ms"] = frac_ms
    tr = d["settings"]["transitions"]
    if edges in ("intro", "both"):
        tr["intro"] = {"type": "fade", "frames": 12, "color": "black"}
    if edges in ("outro", "both"):
        tr["outro"] = {"type": "fade", "frames": 12, "color": "black"}
    out, n = _render_n(tmp_path, run_studio, d)
    assert _frames(out) == n
