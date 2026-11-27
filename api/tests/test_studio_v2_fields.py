"""Studio V2 / A1: animation (string|objeto), motion de elemento, text_box e subtitle.shadow."""

import pytest

from app.contents.prepare import normalize_animation
from app.contents.resolved import ResolvedVideoScene
from tests.helpers import auth, fixture
from tests.test_prepare import _run


def _body(elements=None, settings=None):
    b = fixture("short_scenes")
    b["scenes"] = [{"narration": "oi", "visual_elements": elements or []}]
    if settings:
        b["settings"] = {**(b.get("settings") or {}), **settings}
    return b


def _resolved(client, session, token, elements, **kw):
    _, scenes = _run(client, session, token, _body(elements, **kw))
    ResolvedVideoScene.model_validate(scenes[0].resolved)
    return scenes[0].resolved


@pytest.mark.parametrize("raw,want", [
    (None, None),
    ("fade_in", {"in": "fade", "out": None, "duration_ms": 400}),
    ("slide_up", {"in": "slide_up", "out": None, "duration_ms": 400}),
    ("zoom_out", {"in": "zoom", "out": None, "duration_ms": 400}),
    ("none", None),
    ({"in": "slide_up", "out": "fade_out", "duration": 0.25}, {"in": "slide_up", "out": "fade", "duration_ms": 250}),
    ({"out": "pop"}, {"in": None, "out": "pop", "duration_ms": 400}),
    ({"in": None, "out": None}, None),
])
def test_normalize_animation(raw, want):
    assert normalize_animation(raw) == want


def test_animation_string_e_objeto_no_resolved(client, session, token, cstorage):
    r = _resolved(client, session, token, [
        {"type": "text_box", "text": "a", "animation": "fade_in"},
        {"type": "text_box", "text": "b", "animation": {"in": "slide_up", "out": "fade_out", "duration": 0.5},
         "motion": {"type": "zoom_in"}},
        {"type": "text_box", "text": "c"},
    ])
    a, b, c = r["scene"]["visual_elements"]
    assert a["animation"] == {"in": "fade", "out": None, "duration_ms": 400}
    assert b["animation"] == {"in": "slide_up", "out": "fade", "duration_ms": 500}
    assert b["motion"] == {"type": "zoom_in", "intensity": 0.1}
    assert c["animation"] is None and "motion" not in c


def test_text_box_defaults_vem_da_legenda(client, session, token, cstorage):
    st = {"subtitle": {"font": "assets/fonts/Inter/Inter-700.ttf", "font_size": 50, "color": "#ABCDEF"}}
    r = _resolved(client, session, token, [
        {"type": "text_box", "text": "x"},
        {"type": "text_box", "text": "y", "font_size": 20, "color": "#000000", "padding": 8, "radius": 0,
         "align": "left", "stroke_color": "#FF0000", "stroke_width": 2, "background_color": "#000000AA"},
    ], settings=st)
    x, y = r["scene"]["visual_elements"]
    assert x["font"] == {"key": "assets/fonts/Inter/Inter-700.ttf"} and x["font_size"] == 50
    assert x["color"] == "#ABCDEF" and x["background_color"] is None
    assert (x["padding"], x["radius"], x["align"], x["stroke_color"], x["stroke_width"]) == (24, 16, "center", None, 0)
    assert (y["font_size"], y["color"], y["padding"], y["radius"], y["align"]) == (20, "#000000", 8, 0, "left")
    assert (y["stroke_color"], y["stroke_width"], y["background_color"]) == ("#FF0000", 2, "#000000AA")


def test_shadow_mescla_global_e_cena(client, session, token, cstorage):
    b = _body(settings={"subtitle": {"shadow": {"blur": 10, "opacity": 0.3}}})
    b["scenes"] = [
        {"narration": "um"},
        {"narration": "dois", "subtitle": {"shadow": {"offset": [2, 3]}}},
        {"narration": "tres", "subtitle": {"shadow": None}},
    ]
    _, scenes = _run(client, session, token, b)
    sub = [s.resolved["settings"]["subtitle"] for s in scenes]
    assert sub[0]["shadow"] == {"color": "#000000", "opacity": 0.3, "blur": 10, "offset": [0, 4]}
    assert sub[1]["shadow"] == {"color": "#000000", "opacity": 0.3, "blur": 10, "offset": [2, 3]}
    assert "shadow" not in sub[2]  # null = sem sombra (chave omitida)


def test_sem_shadow_resolved_sem_chave(client, session, token, cstorage):
    r = _resolved(client, session, token, [])
    assert "shadow" not in r["settings"]["subtitle"]


def test_image_text_box_completo(client, session, token, cstorage):
    _, scenes = _run(client, session, token, fixture("image_carousel"))
    found = 0
    for s in scenes:
        for el in s.resolved["scene"]["visual_elements"]:
            if el["type"] == "text_box":
                found += 1
                assert el["font"]["key"] and el["font_size"] and el["color"] and el["padding"] == 24
    assert found


@pytest.mark.parametrize("extra", [{"motion": {"type": "zoom_in"}}, {"animation": "fade_in"},
                                   {"animation": {"in": "fade"}}])
def test_image_proibe_animation_e_motion(client, token, extra):
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [{"type": "text_box", "text": "x", **extra}]
    r = client.post("/contents", json=b, headers=auth(token))
    assert r.status_code == 422, r.text
