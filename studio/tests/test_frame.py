"""`studio frame` contra goldens (PSNR >= 35 dB) e propriedades do quadro."""

import os
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES, GOLDEN, resolved_path

pytestmark = pytest.mark.needs_ffmpeg

CASES = ["color_classic", "image_karaoke_element", "video_segments_zoom", "image_scene"]
FILTERS = ["grayscale", "sepia", "vignette", "blur", "contrast", "warm", "cold", "grain"]
CASES += [f"filter_{n}" for n in FILTERS] + ["filters_combo", "shadow_classic", "shadow_karaoke"]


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
    """Cache (font_scale.json) fica no work-dir; scratch da chamada (scene.ass) é apagado no fim."""
    wd = tmp_path / "wd"
    code, _ = run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root",
                         FIXTURES, "--out", tmp_path / "o.png", "--work-dir", wd)
    assert code == 0 and (wd / "font_scale.json").is_file()
    assert not (wd / "scene.ass").exists()
    assert not [p for p in wd.iterdir() if p.name.startswith("call-")]


def test_filters_change_frame(tmp_path, run_studio):
    base = tmp_path / "base.png"
    run_studio("frame", "--input", resolved_path("color_classic"), "--storage-root", FIXTURES, "--out", base)
    g = tmp_path / "g.png"
    code, _ = run_studio("frame", "--input", resolved_path("filter_grayscale"), "--storage-root",
                         FIXTURES, "--out", g)
    assert code == 0
    px = np.asarray(Image.open(g).convert("RGB")).astype(int)
    assert np.abs(px[..., 0] - px[..., 1]).max() <= 3  # sem croma (a legenda é branca)


def test_grain_deterministic(tmp_path, run_studio):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    for o in (a, b):
        run_studio("frame", "--input", resolved_path("filter_grain"), "--storage-root", FIXTURES, "--out", o)
    assert psnr(str(a), str(b)) == 99.0


def test_shadow_null_keeps_v1(tmp_path, run_studio):
    import json
    d = json.load(open(resolved_path("color_classic")))
    d["settings"]["subtitle"]["shadow"] = None
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    out = tmp_path / "o.png"
    code, _ = run_studio("frame", "--input", p, "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and psnr(str(out), os.path.join(GOLDEN, "color_classic.png")) >= 35.0


def test_shadow_layer_is_separate_event():
    import json
    from studio import ass
    from studio.schema import RSubtitle, Word
    d = json.load(open(resolved_path("shadow_karaoke")))["settings"]["subtitle"]
    sub = RSubtitle(**d)
    words = [Word(word=w, start_ms=i * 300, end_ms=i * 300 + 250) for i, w in enumerate(["a", "b", "c"])]
    from studio.layout import subtitle_box, Rect
    box = subtitle_box(sub.placement, Rect(20, 40, 320, 480))
    text = ass.build_ass(sub, words, (360, 640), box, "Inter", 1.0)
    ev = [l for l in text.splitlines() if l.startswith("Dialogue")]
    assert len(ev) == 6 and sum(",Shadow," in l for l in ev) == 3
    assert all("\\1c" not in l for l in ev if ",Shadow," in l)
    assert all(l.startswith("Dialogue: 0") for l in ev if ",Shadow," in l)
    assert all(l.startswith("Dialogue: 1") for l in ev if ",Default," in l)
    sub0 = sub.model_copy(update={"shadow": None})
    t0 = ass.build_ass(sub0, words, (360, 640), box, "Inter", 1.0)
    assert "Shadow," not in t0.split("[Events]")[1] and "Dialogue: 0" in t0
