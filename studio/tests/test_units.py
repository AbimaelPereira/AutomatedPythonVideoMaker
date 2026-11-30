"""Unidades puras: layout, frases/ASS, cores, chaves."""

import os

import pytest

from conftest import FIXTURES
from studio import ass, layout, paths
from studio.errors import InvalidInput, MissingFile
from studio.schema import SubtitlePlacement, VisualPlacement, Word


def W(s, a, b):
    return Word(word=s, start_ms=a, end_ms=b)


def test_safe_rect_and_place():
    safe = layout.safe_rect(1080, 1920, 100, 850, 40)
    assert safe == layout.Rect(40, 100, 1000, 970)
    r = layout.place_element(VisualPlacement(anchor=("right", "bottom"), width="50%"), (400, 200), safe)
    assert (r.w, r.h) == (500, 250) and r.x == 40 + 1000 - 500 and r.y == 100 + 970 - 250
    # teto: altura estoura a safe area -> reduz mantendo proporção
    r = layout.place_element(VisualPlacement(width="100%"), (100, 400), safe)
    assert r.h <= 970 and abs(r.w / r.h - 0.25) < 0.01
    # sem placement: nativo, centrado
    r = layout.place_element(None, (200, 100), safe)
    assert (r.w, r.h) == (200, 100) and r.x == 40 + 400


def test_subtitle_box():
    safe = layout.safe_rect(1000, 1000, 100, 100, 50)
    b = layout.subtitle_box(SubtitlePlacement(anchor=("left", "bottom"), region="30%"), safe)
    assert (b.left, b.right, b.an, b.y) == (50, 320, 2, 900)
    b = layout.subtitle_box(None, safe)
    assert (b.left, b.right, b.an) == (50, 950, 2)
    b = layout.subtitle_box(SubtitlePlacement(anchor=("center", "top")), safe)
    assert (b.an, b.y) == (8, 100)


def test_colors():
    assert ass.ass_color("#FF8000") == "&H000080FF"
    assert ass.ass_color("#FF800080") == "&H7F0080FF"
    assert ass.ass_inline_color("#abc") == "&HCCBBAA&"
    with pytest.raises(InvalidInput):
        ass.parse_color("red")


def test_phrases_and_events():
    words = [W("Um", 0, 100), W("dois", 100, 200), W("fim.", 200, 300), W("Outra", 400, 500),
             W("frase", 500, 600)]
    ph = ass.group_phrases(words, 3)
    assert [[w.word for w in p] for p in ph] == [["Um", "dois", "fim."], ["Outra", "frase"]]
    ph = ass.group_phrases(words, 2)
    assert [len(p) for p in ph] == [2, 1, 2]
    ev = ass.build_events(words, "classic", 3, "#FFFFFF", "#FFFF00")
    assert ev == [(0, 400, "Um dois fim."), (400, 600, "Outra frase")]
    ev = ass.build_events(words, "karaoke", 3, "#FFFFFF", "#FFFF00")
    assert len(ev) == 5 and ev[0][:2] == (0, 100) and ev[2][:2] == (200, 400)
    assert "\\1c&H00FFFF&" in ev[1][2]


def test_font_family_is_legacy_name():
    fam = ass.font_family(os.path.join(FIXTURES, "assets/fonts/Inter/Inter-700.ttf"))
    assert fam.startswith("Inter")  # nameID 1 (ex.: "Inter" ou "Inter Bold"), nunca vazio


def test_paths(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "f.txt").write_text("x")
    assert paths.resolve_key(str(tmp_path), "a/f.txt").endswith("a/f.txt")
    with pytest.raises(InvalidInput):
        paths.resolve_key(str(tmp_path), "a/../../x")
    with pytest.raises(InvalidInput):
        paths.resolve_key(str(tmp_path), "/etc/passwd")
    with pytest.raises(MissingFile):
        paths.resolve_key(str(tmp_path), "a/nao.txt")
    assert paths.collect_keys({"a": {"key": "k1"}, "b": [{"audio_key": "k2"}], "tracks": ["k3"]}) == ["k1", "k2", "k3"]


def test_apply_edges_closes_every_branch():
    from types import SimpleNamespace as NS

    from studio.fx.transitions import apply_edges

    env = NS(mode="video", is_video=True, W=360, H=640, fps=30)
    tr = NS(intro=NS(type="fade", frames=12, color="black"), outro=NS(type="fade", frames=10, color="black"))
    chains, last = apply_edges(tr, "sub", env, 44)
    close = "tpad=stop_mode=clone:stop=-1,trim=end_frame="
    for lab, k in [("ih", 12), ("ir", 32), ("ic", 12), ("a", 44), ("or", 34), ("ot", 10), ("oc", 10), ("b", 44)]:
        c = next(c for c in chains if c.endswith(f"[te{lab}]"))
        assert f",{close}{k}[te{lab}]" in c, (lab, c)
    assert last == "teb"
