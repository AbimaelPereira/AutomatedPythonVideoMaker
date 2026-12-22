"""S1: `--work-dir` persistente sem colisão entre chamadas (scratch por chamada, escrita atômica)."""

import json
import os
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, resolved_path
from studio.atomic import write_atomic

pytestmark = pytest.mark.needs_ffmpeg

CASE = "color_classic"


def _frame_cmd(wd, out, t="100"):
    return [sys.executable, "-m", "studio.cli", "frame", "--input", resolved_path(CASE),
            "--storage-root", FIXTURES, "--out", str(out), "--t-ms", t, "--work-dir", str(wd)]


def test_keep_work_keeps_scratch(tmp_path, run_studio):
    wd = tmp_path / "wd"
    code, _ = run_studio("frame", "--input", resolved_path(CASE), "--storage-root", FIXTURES,
                         "--out", tmp_path / "o.png", "--work-dir", wd, "--keep-work")
    scratch = [p for p in wd.iterdir() if p.name.startswith("call-")]
    assert code == 0 and len(scratch) == 1 and (scratch[0] / "scene.ass").is_file()


def test_parallel_calls_same_work_dir(tmp_path):
    """Três `frame` em paralelo com o mesmo work-dir: todos ok, quadros iguais ao de chamada isolada,
    sem `.tmp` sobrando e sem scratch de chamada sobrando."""
    wd = tmp_path / "wd"
    ref = tmp_path / "ref.png"
    assert subprocess.run(_frame_cmd(tmp_path / "wd_ref", ref), capture_output=True).returncode == 0
    procs = [subprocess.Popen(_frame_cmd(wd, tmp_path / f"p{i}.png"), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) for i in range(3)]
    for p in procs:
        p.communicate()
        assert p.returncode == 0
    ref_px = np.asarray(Image.open(ref).convert("RGB"))
    for i in range(3):
        assert np.array_equal(np.asarray(Image.open(tmp_path / f"p{i}.png").convert("RGB")), ref_px)
    json.loads((wd / "font_scale.json").read_text())  # JSON íntegro
    assert not [p for p in wd.rglob("*.tmp*")]
    assert not [p for p in wd.iterdir() if p.name.startswith("call-")]


def test_write_atomic_replaces_and_cleans_on_failure(tmp_path):
    target = tmp_path / "c.json"
    target.write_text("antigo")
    write_atomic(str(target), lambda t: open(t, "w").write("novo"))
    assert target.read_text() == "novo"

    def boom(t):
        open(t, "w").write("parcial")
        raise RuntimeError("falha")

    with pytest.raises(RuntimeError):
        write_atomic(str(target), boom)
    assert target.read_text() == "novo"  # destino intacto
    assert sorted(os.listdir(tmp_path)) == ["c.json"]  # sem .tmp.<pid> sobrando


def test_cache_hit_renews_mtime(tmp_path, run_studio):
    """Hit no work-dir renova o mtime (o prune da API por idade não pode apagar cache em uso)."""
    wd = tmp_path / "wd"
    def args(out):
        return ["frame", "--input", resolved_path("text_box_image"), "--storage-root", FIXTURES, "--out",
                str(tmp_path / out), "--work-dir", str(wd)]

    assert run_studio(*args("a.png"))[0] == 0
    caches = [p for p in wd.iterdir() if p.is_file()]
    assert caches, "esperava caches no work-dir"
    old = 1_000_000_000  # 2001: bem antigo
    for p in caches:
        os.utime(p, (old, old))
    assert run_studio(*args("b.png"))[0] == 0
    for p in caches:
        assert p.stat().st_mtime > old + 1000, p.name
