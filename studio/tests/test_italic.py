"""Itálico: mapeamento da variante (paths), `Italic=-1` no .ass, fallback e render real (Lato vs Inter)."""

import copy
import json
import os
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops

from conftest import FIXTURES, resolved_path
from studio import ass as assmod
from studio.layout import SubtitleBox
from studio.paths import italic_candidates, italic_path
from studio.schema import parse_resolved

LATO = "assets/fonts/Lato"


def _touch(root, *keys):
    for k in keys:
        p = os.path.join(root, k)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").close()


def test_candidates_map_weight_to_italic():
    assert italic_candidates("a/Lato-Regular.ttf")[0] == "a/Lato-Italic.ttf"
    assert italic_candidates("a/Lato-Bold.ttf")[0] == "a/Lato-BoldItalic.ttf"
    assert italic_candidates("a/Lato-Italic.ttf") == ["a/Lato-Italic.ttf"]


def test_italic_path_variant_and_fallback(tmp_path):
    root = str(tmp_path)
    _touch(root, f"{LATO}/Lato-Regular.ttf", f"{LATO}/Lato-Italic.ttf", f"{LATO}/Lato-Bold.ttf",
           "assets/fonts/Inter/Inter-700.ttf")
    assert italic_path(root, f"{LATO}/Lato-Regular.ttf", True) == (f"{LATO}/Lato-Italic.ttf", False)
    assert italic_path(root, f"{LATO}/Lato-Regular.ttf", False) == (f"{LATO}/Lato-Regular.ttf", False)
    # sem Lato-BoldItalic no disco: cai na normal com fallback, sem erro
    assert italic_path(root, f"{LATO}/Lato-Bold.ttf", True) == (f"{LATO}/Lato-Bold.ttf", True)
    # Inter não tem itálico
    assert italic_path(root, "assets/fonts/Inter/Inter-700.ttf", True) == ("assets/fonts/Inter/Inter-700.ttf", True)
    # chave fora da raiz: não lança aqui; o resolve_key do chamador devolve 2
    assert italic_path(root, "../Lato-Regular.ttf", True)[1] is True


def test_schema_italic_default_and_forbidden():
    with open(resolved_path("text_box_basic")) as f:
        data = json.load(f)
    r = parse_resolved(data)
    assert r.settings.subtitle.italic is False
    el = copy.deepcopy(data)
    el["scene"]["visual_elements"][0]["italic"] = True
    assert parse_resolved(el).scene.visual_elements[0].italic is True
    bad = copy.deepcopy(data)
    bad["scene"]["visual_elements"][0]["itallic"] = True  # typo: extra=forbid
    with pytest.raises(Exception):
        parse_resolved(bad)


def _sub(italic: bool):
    return SimpleNamespace(
        font_size=40, stroke_width=2, shadow=None, color="#FFFFFF", stroke_color="#000000",
        highlight_color="#FFDD00", style="classic", max_words=3, italic=italic,
    )


WORDS = [SimpleNamespace(word=w, start_ms=i * 300, end_ms=i * 300 + 250) for i, w in enumerate(["oi", "mundo"])]
BOX = SubtitleBox(cx=180, left=0, right=360, y=600, an=2)


def _style_line(text: str) -> str:
    return next(ln for ln in text.splitlines() if ln.startswith("Style: Default,"))


def test_ass_italic_flag():
    on = assmod.build_ass(_sub(True), WORDS, (360, 640), BOX, "Lato", 1.0, italic=True)
    off = assmod.build_ass(_sub(False), WORDS, (360, 640), BOX, "Lato", 1.0)
    assert _style_line(on).split(",")[8] == "-1"  # Italic
    assert _style_line(off).split(",")[8] == "0"
    assert _style_line(off).startswith("Style: Default,Lato,")


def test_ass_shadow_italic_flag():
    sub = _sub(True)
    sub.shadow = SimpleNamespace(color="#000000AA", opacity=1.0, offset=(2, 2), blur=0)
    text = assmod.build_ass(sub, WORDS, (360, 640), BOX, "Lato", 1.0, italic=True)
    shadow = next(ln for ln in text.splitlines() if ln.startswith("Style: Shadow,"))
    assert shadow.split(",")[8] == "-1"


def test_calibrate_italic_separate_cache(tmp_path):
    # arquivo inválido -> fallback 1.0 (sem ffmpeg); chave de cache diferencia itálico
    f = tmp_path / "x.ttf"
    f.write_bytes(b"")
    a = assmod.calibrate_scale(str(f), str(tmp_path), italic=False)
    b = assmod.calibrate_scale(str(f), str(tmp_path), italic=True)
    assert a == 1.0 and b == 1.0


def _frame(run_studio, data, out, storage=FIXTURES):
    src = out.with_suffix(".json")
    src.write_text(json.dumps(data))
    code, res = run_studio("frame", "--input", src, "--storage-root", storage, "--out", out)
    assert code == 0 and res["ok"], res
    return Image.open(out).convert("RGB")


def _text_box_case(font_key: str, italic: bool):
    with open(resolved_path("text_box_basic")) as f:
        data = json.load(f)
    el = data["scene"]["visual_elements"][0]
    el["font"] = {"key": font_key}
    el["font_size"] = 60
    el["italic"] = italic
    return data


@pytest.mark.needs_ffmpeg
def test_render_text_box_italic_differs_and_fallback_equal(tmp_path, run_studio):
    normal = _frame(run_studio, _text_box_case(f"{LATO}/Lato-Regular.ttf", False), tmp_path / "lato_n.png")
    italic = _frame(run_studio, _text_box_case(f"{LATO}/Lato-Regular.ttf", True), tmp_path / "lato_i.png")
    assert ImageChops.difference(normal, italic).getbbox() is not None, "itálico não mudou o quadro"

    inter_n = _frame(run_studio, _text_box_case("assets/fonts/Inter/Inter-700.ttf", False), tmp_path / "inter_n.png")
    inter_i = _frame(run_studio, _text_box_case("assets/fonts/Inter/Inter-700.ttf", True), tmp_path / "inter_i.png")
    assert ImageChops.difference(inter_n, inter_i).getbbox() is None, "fallback deve renderizar igual à normal"


@pytest.mark.needs_ffmpeg
def test_render_subtitle_italic_differs(tmp_path, run_studio):
    def case(italic: bool):
        with open(resolved_path("text_box_basic")) as f:
            data = json.load(f)
        data["scene"]["visual_elements"] = []
        sub = data["settings"]["subtitle"]
        sub["enabled"] = True
        sub["font"] = {"key": f"{LATO}/Lato-Regular.ttf"}
        sub["italic"] = italic
        return data

    n = _frame(run_studio, case(False), tmp_path / "sub_n.png")
    i = _frame(run_studio, case(True), tmp_path / "sub_i.png")
    assert ImageChops.difference(n, i).getbbox() is not None
