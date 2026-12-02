"""Elementos `text_reveal` e `highlight` (contrato 2026-12-02-whip-text-reveal.md). Marca `default`."""

import pytest
from pydantic import ValidationError

from app.contents.resolved import ResolvedImageScene, ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.helpers import fixture
from tests.test_motion import OUT, _body, _scene_with
from tests.test_prepare import _run


def _tr(**kw):
    return {"type": "text_reveal", "text": "O segredo do dinheiro", **kw}


def _bad(el, narration=False):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body(_scene_with([el], narration=narration)))


def _els(client, session, token, els, narration=True):
    _, rows = _run(client, session, token, _body(_scene_with(els, narration=narration)))
    r = rows[0].resolved
    ResolvedVideoScene.model_validate(r)
    return r["scene"]["visual_elements"], r


def test_pedido_valido_completo():
    ContentRequest.model_validate(_body(_scene_with([_tr(
        unit="letter", reveal_start={"word": "segredo", "offset": 0.07}, stagger_frames=1, unit_duration_frames=4,
        blur_from=8, rise_px=24, ease="out_cubic", shadow={"color": "#00000080", "blur": 6, "dx": 0, "dy": 4},
        align="center", stroke_color=None, stroke_width=0, color="#111",
        motion={"actions": [{"preset": "fade_out", "at": 4}]})], narration=False)))


@pytest.mark.parametrize("patch", [
    {"unit": "line"}, {"ease": "nope"}, {"text": ""}, {"unit_duration_frames": 0}, {"unit_duration_frames": 31},
    {"blur_from": 41}, {"rise_px": 201}, {"stagger_frames": -1}, {"shadow": {"blur": 51}}, {"foo": 1},
    {"text": "x" * 401, "unit": "letter"}, {"text": " ".join(["a"] * 401), "unit": "word"},
])
def test_text_reveal_invalido_422(patch):
    _bad({**_tr(), **patch})


def test_limite_400_unidades_ok():
    ContentRequest.model_validate(_body(_scene_with([_tr(text="x" * 400, unit="letter")], narration=False)))


def test_highlight_invalido_422():
    for patch in ({"color": None}, {"padding": 201}, {"rotation": 6}, {"softness": 11}, {"radius": 101},
                  {"opacity": 1.1}):
        el = {"type": "highlight", "color": "#FFE600", **patch}
        _bad({k: v for k, v in el.items() if v is not None})


def test_imagem_text_reveal_422_highlight_ok():
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [_tr()]
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(b)
    b["scenes"][0]["visual_elements"] = [{"type": "highlight", "color": "#FFE600"}]
    ContentRequest.model_validate(b)
    b["scenes"][0]["visual_elements"] = [{"type": "highlight", "color": "#FFE600",
                                          "motion": {"actions": [{"preset": "highlight_wipe", "at": 0}]}}]
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(b)


def test_prepare_defaults_por_unit(client, session, token, cstorage):
    els, r = _els(client, session, token, [_tr(unit="letter"), _tr(unit="word"), _tr()], narration=False)
    assert r["version"] == 5
    a, b, c = els
    assert (a["unit"], a["stagger_frames"], a["unit_duration_frames"]) == ("letter", 1.0, 4)
    assert (b["unit"], b["stagger_frames"], b["unit_duration_frames"]) == ("word", 2.0, 3)
    assert c["unit"] == "word"
    for e in els:
        assert (e["blur_from"], e["rise_px"], e["ease"], e["align"]) == (6, 20, "out_cubic", "center")
        assert e["shadow"] is None and e["stroke_width"] == 0 and e["font"]["key"] and e["font_size"] and e["color"]
        assert e["reveal_t"] == 0.0


def test_prepare_valores_dados_e_sombra_parcial(client, session, token, cstorage):
    els, _ = _els(client, session, token, [_tr(unit="letter", stagger_frames=0.5, unit_duration_frames=6, blur_from=0,
                                               rise_px=-10, ease="linear", shadow={"blur": 2}, align="left")],
                  narration=False)
    e = els[0]
    assert (e["stagger_frames"], e["unit_duration_frames"], e["blur_from"], e["rise_px"], e["ease"], e["align"]) == (
        0.5, 6, 0, -10, "linear", "left")
    assert e["shadow"] == {"color": "#00000080", "blur": 2, "dx": 0, "dy": 4}


def test_reveal_start_segundos_start_e_visible(client, session, token, cstorage):
    els, _ = _els(client, session, token, [
        _tr(reveal_start=1.5), _tr(start=1.2), _tr(motion={"visible": {"from": 2, "to": 4}}),
        _tr(start=1.2, motion={"visible": {"from": 2, "to": 4}}, reveal_start=3)], narration=False)
    assert [e["reveal_t"] for e in els] == [1.5, 1.2, 2.0, 3.0]


def test_reveal_start_ancora(client, session, token, cstorage):
    els, r = _els(client, session, token, [_tr(reveal_start={"word": "palavras", "offset": 0.07}),
                                           _tr(reveal_start={"word": "palavras"}, motion={"stagger_group": "g"})])
    w = next(x for x in r["scene"]["narration"]["words"] if x["word"].strip(".,").lower() == "palavras")
    assert els[0]["reveal_t"] == pytest.approx(w["start_ms"] / 1000 + 0.07, abs=1e-3)
    assert els[1]["reveal_t"] == pytest.approx(w["start_ms"] / 1000, abs=1e-3)


def test_reveal_start_ancora_strict_nao_achada_falha_prepare(client, session, token, cstorage):
    el = _tr(reveal_start={"word": "inexistente"}, motion={"on_missing": "strict"})
    _, rows = _run(client, session, token, _body(_scene_with([el])))
    assert rows[0].resolved is None


def test_reveal_t_limitado_a_duracao(client, session, token, cstorage):
    els, _ = _els(client, session, token, [_tr(reveal_start=99)], narration=False)
    assert els[0]["reveal_t"] == 5.0


def test_prepare_highlight_wipe(client, session, token, cstorage):
    el = {"type": "highlight", "color": "#FFE600", "padding": 12, "rotation": -1, "softness": 1.5, "radius": 4,
          "start": 2.0, "motion": [{"preset": "highlight_wipe", "at": {"word": "palavras"}}]}
    els, r = _els(client, session, token, [el, {"type": "highlight", "color": "#fff"}])
    h = els[0]
    assert (h["type"], h["color"], h["padding"], h["rotation"], h["softness"], h["radius"], h["opacity"]) == (
        "highlight", "#FFE600", 12, -1, 1.5, 4, 1)
    keys = h["motion"]["tracks"]["reveal_x"]["keys"]
    assert len(keys) == 15 and max(k["v"] for k in keys) == 1.04 and keys[-1]["v"] == 1.0
    d = els[1]
    assert (d["padding"], d["rotation"], d["softness"], d["radius"], d["opacity"]) == (8, 0, 1, 0, 1)
    assert d["start"] == 0.0 and d["end"] is None


def test_prepare_imagem_com_highlight(client, session, token, cstorage):
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [{"type": "highlight", "color": "#FFE600"}]
    _, rows = _run(client, session, token, b)
    r = rows[0].resolved
    ResolvedImageScene.model_validate(r)
    assert r["version"] == 5
    assert r["scene"]["visual_elements"][0]["type"] == "highlight"
    assert "start" not in r["scene"]["visual_elements"][0]


def test_resolved_reveal_t_acima_da_duracao_invalido(client, session, token, cstorage):
    els, r = _els(client, session, token, [_tr(reveal_start=1)], narration=False)
    r["scene"]["visual_elements"][0]["reveal_t"] = 5.01
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(r)


def test_prepare_highlight_text_preenche_fonte(client, session, token, cstorage):
    els, _ = _els(client, session, token, [
        {"type": "highlight", "color": "#FFE600", "text": "TÍTULO"},
        {"type": "highlight", "color": "#FFE600", "text": "X", "font": "assets/fonts/Inter/Inter-700.ttf", "font_size": 40},
        {"type": "highlight", "color": "#FFE600"}])
    a, b, c = els
    assert a["text"] == "TÍTULO" and a["font"]["key"] and a["font_size"] > 0
    assert (b["font"], b["font_size"]) == ({"key": "assets/fonts/Inter/Inter-700.ttf"}, 40)
    assert c.get("text") is None and c.get("font") is None and c.get("font_size") is None


def test_resolved_highlight_text_sem_fonte_invalido():
    from app.contents.resolved import ResolvedHighlight
    base = {"type": "highlight", "color": "#fff", "text": "A"}
    with pytest.raises(Exception):
        ResolvedHighlight.model_validate({**base, "start": 0, "end": None})
