"""`studio render-transition`: T quadros, assinatura igual à das cenas, catálogo, erros."""

import json
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, resolved_path
from studio.cli import main
from studio.concat import _video_signature
from studio.fx.transitions import CATALOG

pytestmark = pytest.mark.needs_ffmpeg

T = 12


@pytest.fixture(scope="module")
def scenes(tmp_path_factory):
    """Duas cenas distintas (cor 3 s e vídeo 3.5 s) com keyframes de transição."""
    d = tmp_path_factory.mktemp("tr")
    outs = []
    for name in ("color_classic", "video_segments_zoom"):
        o = d / f"{name}.mp4"
        assert main(["render-scene", "--input", resolved_path(name), "--storage-root", FIXTURES, "--out", str(o),
                     "--transition-frames", str(T)]) == 0
        outs.append(o)
    return d, outs


def spec(d, outs, jtype, frames=T):
    p = d / f"j_{jtype}_{frames}.json"
    p.write_text(json.dumps({"version": 1, "type": jtype, "frames": frames, "quality": "low",
                             "a": {"position": 1, "key": outs[0].name}, "b": {"position": 2, "key": outs[1].name}}))
    return p


def frame_rgb(mp4, idx, tmp):
    png = tmp / "x.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vf", f"select=eq(n\\,{idx})", "-frames:v",
                    "1", str(png)], check=True)
    return np.asarray(Image.open(png).convert("RGB")).astype(float)


@pytest.mark.parametrize("jtype", CATALOG)
def test_each_type(jtype, scenes, run_studio, tmp_path):
    d, outs = scenes
    out = tmp_path / "j.mp4"
    code, res = run_studio("render-transition", "--input", spec(d, outs, jtype), "--storage-root", d, "--out", out)
    assert code == 0 and res["ok"], res
    assert res["probe"]["frames"] == T
    assert _video_signature(str(out), "ffprobe") == _video_signature(str(outs[0]), "ffprobe")
    assert not (tmp_path / "j.mp4.tmp").exists()


def test_catalog_has_hblur_no_zoomin():
    assert "hblur" in CATALOG and "zoomin" not in CATALOG


def test_dissolve_endpoints(scenes, run_studio, tmp_path):
    """Primeiro quadro ~ cena A (quadro N_a-T), último ~ cena B (quadro T-1)."""
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, "dissolve"), "--storage-root", d,
                      "--out", out)[0] == 0
    n_a = 90
    first, last = frame_rgb(out, 0, tmp_path), frame_rgb(out, T - 1, tmp_path)
    a0, b_last = frame_rgb(outs[0], n_a - T, tmp_path), frame_rgb(outs[1], T - 1, tmp_path)
    assert np.abs(first - a0).mean() < np.abs(first - b_last).mean()
    assert np.abs(last - b_last).mean() < np.abs(last - a0).mean()


def test_errors(scenes, run_studio, tmp_path):
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, "wipe_diagonal"), "--storage-root", d,
                      "--out", out)[0] == 5
    assert run_studio("render-transition", "--input", spec(d, outs, "fade", frames=999), "--storage-root", d,
                      "--out", out)[0] == 2
    bad = spec(d, outs, "fade")
    bad.write_text(bad.read_text().replace(outs[1].name, "nao.mp4"))
    assert run_studio("render-transition", "--input", bad, "--storage-root", d, "--out", out)[0] == 3
    assert not out.exists()


def test_validate_transition_type(tmp_path, run_studio):
    d = json.load(open(resolved_path("color_classic")))
    d["settings"]["transitions"] = {"type": "xyz", "frames": 15, "out_frames": 0}
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    assert run_studio("validate", "--input", p)[0] == 0  # mistura inativa: tipo não é checado
    d["settings"]["transitions"]["out_frames"] = 15
    p.write_text(json.dumps(d))
    assert run_studio("validate", "--input", p)[0] == 5
    d["settings"]["transitions"] = {"type": "none", "frames": 0, "out_frames": 0,
                                    "intro": {"type": "zoomin", "frames": 10, "color": "black"}}
    p.write_text(json.dumps(d))
    assert run_studio("validate", "--input", p)[0] == 5


@pytest.mark.parametrize("dur_ms", [2020, 2050, 2090])  # fração de quadro > .5 (61, 61.5, 62.7)
def test_transition_fractional_scene_exact_T(dur_ms, tmp_path, run_studio):
    outs = []
    for i in (1, 2):
        d = json.load(open(resolved_path("color_classic")))
        d["scene"]["duration_ms"] = dur_ms
        rp = tmp_path / f"r{i}.json"
        rp.write_text(json.dumps(d))
        o = tmp_path / f"s{i}.mp4"
        assert run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", o)[0] == 0
        outs.append(o)
    out = tmp_path / "j.mp4"
    code, res = run_studio("render-transition", "--input", spec(tmp_path, outs, "fade"), "--storage-root", tmp_path,
                           "--out", out)
    assert code == 0 and res["probe"]["frames"] == T, res
