"""`studio layout` + erro `text_overflow` (contrato 2026-12-03-text-limits-layout-report). Marca `default`."""

from pathlib import Path
import json

import pytest
from PIL import Image, ImageChops

from conftest import FIXTURES, resolved_path

pytestmark = pytest.mark.needs_ffmpeg

SAFE = {"x": 20, "y": 40, "w": 320, "h": 480}


def load(name="layout_report"):
    with open(resolved_path(name)) as f:
        return json.load(f)


def write(tmp_path, data):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(data))
    return p


def layout(run_studio, path, *extra):
    return run_studio("layout", "--input", path, "--storage-root", FIXTURES, *extra)


def frame(run_studio, path, out, t=1500):
    return run_studio("frame", "--input", path, "--storage-root", FIXTURES, "--out", out, "--t-ms", t)


def test_report(run_studio):
    code, res = layout(run_studio, resolved_path("layout_report"))
    assert code == 0 and res["ok"] is True, res
    assert res["kind"] == "video" and res["canvas"] == {"w": 360, "h": 640} and res["safe"] == SAFE
    assert res["duration_ms"] == 3000 and "t_ms" not in res
    ok, long, counter, img = res["elements"]
    assert [e["index"] for e in res["elements"]] == [0, 1, 2, 3]
    assert ok["fits"] and ok["violations"] == [] and ok["lines"] == 1 and ok["inside_safe"]
    assert ok["font_size"] == {"requested": 40, "effective": 40, "min": 20}
    assert ok["max_lines"] == 2 and ok["max_height_px"] == 144  # 30% de 480
    assert not long["fits"] and long["violations"] == ["max_lines", "min_font_size"]
    assert long["font_size"] == {"requested": 40, "effective": 30, "min": 30} and long["lines"] > 1
    assert counter["fits"] and counter["lines"] == 1 and counter["max_lines"] is None
    assert counter["visible"] == {"start_ms": 1000, "end_ms": 2500}
    assert set(img) == {"index", "type", "rect", "inside_safe", "visible"}
    assert img["rect"] == {"x": 270, "y": 376, "w": 150, "h": 90} and not img["inside_safe"]
    assert img["visible"] == {"start_ms": 0, "end_ms": 3000}
    sub = res["subtitle"]
    assert sub["enabled"] and sub["estimated"] and sub["font_size"] == 30
    assert sub["rect"]["y"] + sub["rect"]["h"] == SAFE["y"] + SAFE["h"] and sub["rect"]["w"] == 288
    assert res["errors"] == 2
    assert all("visible_at_t" not in e for e in res["elements"])


@pytest.mark.parametrize("t,expected", [(500, False), (1000, True), (2500, True), (2600, False)])
def test_visible_at_t(t, expected, run_studio):
    code, res = layout(run_studio, resolved_path("layout_report"), "--t-ms", t)
    assert code == 0 and res["t_ms"] == t
    assert res["elements"][2]["visible_at_t"] is expected
    assert res["elements"][0]["visible_at_t"] is True


def test_never_visible(tmp_path, run_studio):
    d = load()
    d["scene"]["visual_elements"][2]["motion"]["visible"] = {"from": 2.8, "to": 3.0}
    code, res = layout(run_studio, write(tmp_path, d), "--t-ms", 2800)
    assert code == 0, res
    e = res["elements"][2]
    assert e["visible"] == {"start_ms": 2800, "end_ms": 2800} and e["visible_at_t"] is False


def test_rect_matches_frame(tmp_path, run_studio):
    """O rect do relatório é onde o `frame` desenha (caixa com fundo opaco)."""
    d = load()
    d["settings"]["subtitle"]["enabled"] = False
    el = d["scene"]["visual_elements"][1]
    el.update(max_lines=6, min_font_size=10, background_color="#FF0000", radius=0)
    d["scene"]["visual_elements"] = [el]
    p = write(tmp_path, d)
    code, res = layout(run_studio, p)
    assert code == 0 and res["subtitle"] is None and res["errors"] == 0, res
    out = tmp_path / "f.png"
    assert frame(run_studio, p, out)[0] == 0
    img = Image.open(out).convert("RGB")
    diff = ImageChops.difference(img, Image.new("RGB", img.size, img.getpixel((0, 0)))).convert("L")
    box = diff.point(lambda v: 255 if v > 40 else 0).getbbox()
    r = res["elements"][0]["rect"]
    assert all(abs(a - b) <= 2 for a, b in zip(box, (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]))), (box, r)


@pytest.mark.parametrize("command", ["frame", "render-scene"])
def test_overflow_aborts_render(command, tmp_path, run_studio):
    out = tmp_path / "o.out"
    code, res = run_studio(command, "--input", resolved_path("layout_report"), "--storage-root", FIXTURES, "--out", out)
    assert code == 2 and res["ok"] is False and res["error"] == "text_overflow" and res["code"] == 2, res
    assert res["message"].startswith("elemento 1 (text_box): não coube com min_font_size=30 (max_lines=1: ")
    assert not out.exists()


def test_validate_does_not_run_layout(run_studio):
    assert run_studio("validate", "--input", resolved_path("layout_report"))[0] == 0


def test_counter_overflow(tmp_path, run_studio):
    d = load()
    el = d["scene"]["visual_elements"][2]
    el["values"][1]["text"] = "R$ 1.299.999.999,90"
    el.update(font_size=60, min_font_size=50)
    d["scene"]["visual_elements"] = [el]
    p = write(tmp_path, d)
    code, res = layout(run_studio, p)
    assert code == 0 and res["errors"] == 1, res
    e = res["elements"][0]
    assert not e["fits"] and e["violations"] == ["min_font_size"] and e["lines"] == 1
    assert e["font_size"] == {"requested": 60, "effective": 50, "min": 50}
    code, res = frame(run_studio, p, tmp_path / "f.png")
    assert code == 2 and res["error"] == "text_overflow" and "elemento 0 (counter)" in res["message"], res
    el.pop("min_font_size")  # sem o campo: reduz até caber, sem erro
    code, res = layout(run_studio, write(tmp_path, d))
    assert res["elements"][0]["fits"] and res["elements"][0]["font_size"]["effective"] < 50, res


def test_highlight(run_studio):
    code, res = layout(run_studio, resolved_path("highlight_text"))
    e = res["elements"][0]
    assert code == 0 and e["fits"] and e["lines"] == 1, res
    assert e["font_size"] == {"requested": 28, "effective": 28, "min": None}
    code, res = layout(run_studio, resolved_path("highlight_wipe"))
    assert code == 0 and "fits" not in res["elements"][0], res


@pytest.mark.parametrize("case", ["text_reveal_word", "progress_bar_percent", "el_directory", "el_video_alpha"])
def test_every_element_type_reports(case, run_studio):
    code, res = layout(run_studio, resolved_path(case))
    assert code == 0 and res["elements"][0]["rect"]["w"] > 0, res


def test_image_scene(run_studio):
    code, res = layout(run_studio, resolved_path("text_box_image"), "--t-ms", 0)
    assert code == 0 and res["kind"] == "image" and res["duration_ms"] is None and res["subtitle"] is None, res
    assert res["elements"][0]["visible"] is None and res["elements"][0]["visible_at_t"] is True


def test_does_not_run_ffmpeg(tmp_path, run_studio):
    code, res = layout(run_studio, resolved_path("layout_report"), "--ffmpeg", tmp_path / "nao-existe")
    assert code == 0, res


def test_other_errors_unchanged(tmp_path, run_studio):
    d = load()
    d["scene"]["visual_elements"][3]["key"] = "assets/images/nada.png"
    assert layout(run_studio, write(tmp_path, d))[0] == 3
    d = load()
    d["scene"]["filters"] = ["nope"]
    assert layout(run_studio, write(tmp_path, d))[0] == 5


@pytest.mark.parametrize("index,patch", [
    (0, {"max_lines": 0}), (0, {"max_lines": 21}), (0, {"min_font_size": 5}), (0, {"max_height": 0}),
    (0, {"max_height": "x"}), (0, {"min_font_size": 41}), (2, {"min_font_size": 49}), (2, {"max_lines": 1}),
    (2, {"max_height": 100}), (3, {"min_font_size": 10}),
])
def test_validation_is_2(index, patch, tmp_path, run_studio):
    d = load()
    d["scene"]["visual_elements"][index].update(patch)
    code, res = run_studio("validate", "--input", write(tmp_path, d))
    assert code == 2 and res["error"] == "invalid_input", res


def test_limites_quebram_dentro_da_largura_fixa():
    from studio.textraster import Limits, _layout

    font = str(Path(__file__).parent / "fixtures/assets/fonts/Inter/Inter-700.ttf")
    text = "uma frase comprida o bastante para quebrar em mais de uma linha"
    lay = _layout(text, font, 40, 900, 900, 10, 0, 300, Limits(max_lines=10, min_font_size=40))
    assert lay.fits and lay.size == 40 and len(lay.lines) > 2
