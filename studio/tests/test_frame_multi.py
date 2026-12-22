"""S2: `studio frame` com `--out`/`--t-ms` repetíveis (uma chamada, N saídas)."""

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, resolved_path

pytestmark = pytest.mark.needs_ffmpeg

CASE = "color_classic"
TS = [100, 1500, 2500]


def _px(path):
    return np.asarray(Image.open(path).convert("RGB"))


def test_multi_equals_single_calls(tmp_path, run_studio):
    outs = [tmp_path / f"m{i}.png" for i in range(len(TS))]
    args = ["frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES, "--work-dir", tmp_path / "wd"]
    for o, t in zip(outs, TS):
        args += ["--out", o, "--t-ms", t]
    code, res = run_studio(*args)
    assert code == 0 and res["ok"]
    assert [f["t_ms"] for f in res["frames"]] == TS
    assert res["out"] == str(outs[0]) and res["probe"] == res["frames"][0]["probe"]
    for o, t in zip(outs, TS):
        single = tmp_path / f"s{t}.png"
        c, _ = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES,
                          "--out", single, "--t-ms", t)
        assert c == 0
        assert np.array_equal(_px(o), _px(single)), t


def test_multi_with_scale(tmp_path, run_studio):
    code, res = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES, "--scale", "0.5",
                           "--out", tmp_path / "a.png", "--t-ms", "0", "--out", tmp_path / "b.png", "--t-ms", "900")
    assert code == 0
    c, _ = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES, "--scale", "0.5",
                      "--out", tmp_path / "ref.png", "--t-ms", "900")
    assert c == 0 and np.array_equal(_px(tmp_path / "b.png"), _px(tmp_path / "ref.png"))


def test_single_out_without_t_ms_is_mid_scene(tmp_path, run_studio):
    code, res = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES,
                           "--out", tmp_path / "m.png")
    assert code == 0 and len(res["frames"]) == 1
    assert res["frames"][0]["out"] == str(tmp_path / "m.png") and isinstance(res["frames"][0]["t_ms"], int)


@pytest.mark.parametrize("argv", [
    ["--out", "a.png", "--out", "b.png"],                       # 2 --out sem --t-ms
    ["--out", "a.png", "--t-ms", "1", "--t-ms", "2"],           # 1 --out, 2 --t-ms
    ["--out", "a.png", "--out", "b.png", "--t-ms", "1"],        # quantidades diferentes
])
def test_mismatched_counts_is_invalid_input(tmp_path, run_studio, argv):
    argv = [str(tmp_path / a) if a.endswith(".png") else a for a in argv]
    code, res = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES, *argv)
    assert code == 2 and res["ok"] is False and res["error"] == "invalid_input"
    assert not (tmp_path / "a.png").exists()


def test_still_probe_matches_ffprobe(tmp_path, run_studio):
    """`probe` do frame (sem ffprobe) = o que o ffprobe reporta para o mesmo PNG."""
    from studio.cli import _probe_dict
    code, res = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES,
                           "--out", tmp_path / "p.png", "--out", tmp_path / "q.png", "--t-ms", "0", "--t-ms", "900")
    assert code == 0
    for f in res["frames"]:
        assert f["probe"] == _probe_dict(f["out"], "ffprobe")
