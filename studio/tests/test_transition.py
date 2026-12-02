"""`studio render-transition`: T quadros, assinatura igual à das cenas, catálogo, erros."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path
from test_frame import psnr
from studio.cli import main
from studio.concat import _video_signature
from studio.fx.transitions import CATALOG, EDGE_CATALOG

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


def spec(d, outs, jtype, frames=T, flash=0):
    p = d / f"j_{jtype}_{frames}_{flash}.json"
    p.write_text(json.dumps({"version": 1, "type": jtype, "frames": frames, "flash_frames": flash, "quality": "low",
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


CUSTOM = [t for t in CATALOG if t not in EDGE_CATALOG]


@pytest.mark.parametrize("jtype", CUSTOM)
def test_custom_flash(jtype, scenes, run_studio, tmp_path):
    """T quadros, mesma assinatura, quadro do flash branco, último quadro ~ B."""
    d, outs = scenes
    out = tmp_path / "j.mp4"
    code, res = run_studio("render-transition", "--input", spec(d, outs, jtype, flash=1), "--storage-root", d,
                           "--out", out)
    assert code == 0 and res["probe"]["frames"] == T, res
    assert _video_signature(str(out), "ffprobe") == _video_signature(str(outs[0]), "ffprobe")
    assert frame_rgb(out, 5, tmp_path).mean() > 250
    last, b_last = frame_rgb(out, T - 1, tmp_path), frame_rgb(outs[1], T - 1, tmp_path)
    mse = ((last - b_last) ** 2).mean()
    assert 10 * np.log10(255**2 / max(mse, 1e-9)) >= 33  # reencode (crf 23, 2a geração) limita o PSNR a ~35


def test_custom_errors(scenes, run_studio, tmp_path):
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, "whip_left", frames=3), "--storage-root", d,
                      "--out", out)[0] == 2
    assert run_studio("render-transition", "--input", spec(d, outs, "whip_left", frames=5, flash=2),
                      "--storage-root", d, "--out", out)[0] == 2


@pytest.mark.parametrize("jtype,idx", [("whip_right", 4), ("zoom_in_through", 3), ("diagonal", 6)])
def test_custom_frame_golden(jtype, idx, scenes, run_studio, tmp_path, update_golden):
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, jtype, flash=1), "--storage-root", d,
                      "--out", out)[0] == 0
    png = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vf", f"select=eq(n\\,{idx})", "-frames:v", "1",
                    str(png)], check=True)
    golden = os.path.join(GOLDEN, f"transition_{jtype}_{idx}.png")
    if update_golden:
        shutil.copy(png, golden)
    assert os.path.isfile(golden), "rode `pytest --update-golden`"
    assert psnr(str(png), golden) >= 35.0


def _edges_ok(arr, thr=10):
    return min(arr[:, 0].mean(), arr[:, -1].mean(), arr[0].mean(), arr[-1].mean()) >= 0 and all(
        e.mean() >= thr for e in (arr[:, 0], arr[:, -1], arr[0], arr[-1]))


@pytest.mark.parametrize("jtype", ["whip_up", "whip_down", "whip_left", "whip_right", "diagonal"])
def test_no_black_bands(jtype, scenes, run_studio, tmp_path):
    """Nenhuma coluna/linha de borda preta (média < 10) em nenhum quadro (cenas de teste são claras/coloridas)."""
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, jtype, flash=1), "--storage-root", d,
                      "--out", out)[0] == 0
    for n in range(T):
        assert _edges_ok(frame_rgb(out, n, tmp_path)), f"{jtype} quadro {n}: faixa preta"


def test_zoom_out_last_frame_is_b(scenes, run_studio, tmp_path):
    d, outs = scenes
    out = tmp_path / "j.mp4"
    assert run_studio("render-transition", "--input", spec(d, outs, "zoom_out"), "--storage-root", d,
                      "--out", out)[0] == 0
    last, b = frame_rgb(out, T - 1, tmp_path), frame_rgb(outs[1], T - 1, tmp_path)
    mse = ((last - b) ** 2).mean()
    assert 10 * np.log10(255**2 / max(mse, 1e-9)) >= 35
