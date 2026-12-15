"""Elemento `counter` (contrato motion-keyframes 3.1c): formato pt-BR, valores, sfx, 422. Marca `default`."""

import pytest
from pydantic import ValidationError

from app.contents import counter as C
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.test_motion import OUT, TEXT, _body, _scene_with
from tests.test_prepare import _run

BRL = {"prefix": "R$ ", "decimals": 2}


@pytest.mark.parametrize("v,fmt,out", [
    (300.51, BRL, "R$ 300,51"),
    (1234567.891, BRL, "R$ 1.234.567,89"),
    (89.9, BRL, "R$ 89,90"),
    (-5, {"decimals": 1}, "-5,0"),
    (-0.004, {"decimals": 2}, "0,00"),
    (-0.4, {}, "0"),
    (2.5, {}, "3"),
    (1234.5, {"decimal": ".", "thousands": ",", "decimals": 1, "suffix": "%"}, "1,234.5%"),
    (12, None, "12"),
])
def test_format_value(v, fmt, out):
    assert C.format_value(v, fmt) == out


def test_steps_default_e_maximo():
    assert C.default_steps(0.5) == 15 and C.default_steps(10) == 60 and C.default_steps(0.001) == 1
    vals = C.values({"from": 0, "to": 100, "duration": 10, "ease": "linear"}, 0, 20)
    assert len(vals) == 61 and vals[0]["text"] == "0" and vals[-1]["text"] == "100"


def test_values_ease_t_e_clamp():
    vals = C.values({"from": 300.51, "to": 89.9, "duration": 0.7, "steps": 7, "format": BRL, "ease": "out_expo"},
                    1.7, 10)
    assert vals[0] == {"t": 1.7, "text": "R$ 300,51"} and vals[-1] == {"t": 2.4, "text": "R$ 89,90"}
    assert all(b["t"] > a["t"] for a, b in zip(vals, vals[1:]))
    cut = C.values({"from": 0, "to": 10, "duration": 4, "steps": 4, "ease": "linear"}, 8, 10)
    assert [v["t"] for v in cut] == [8.0, 9.0, 10.0] and cut[-1]["text"] == "10"
    assert C.values({"from": 0, "to": 9, "duration": 0}, 1, 5) == [{"t": 1.0, "text": "9"}]


def test_sfx_each_sem_steps_cai_para_start():
    vals = C.values({"from": 0, "to": 5, "duration": 1, "steps": 5, "ease": "linear"}, 1, 5)
    c = {"sfx": {"source": "x", "on": "each"}, "steps": 5}
    assert C.sfx_times(c, vals) == [v["t"] for v in vals[1:]]
    assert C.sfx_times({"sfx": {"source": "x", "on": "each"}}, vals) == [1.0]
    assert C.sfx_times({"sfx": {"source": "x"}, "steps": 5}, vals) == [1.0]
    assert C.sfx_times({}, vals) == []


def _el(**kw):
    return {"type": "counter", "from": 300.51, "to": 89.90, "duration": 0.7, "format": BRL, **kw}


def _bad(el):
    with pytest.raises(ValidationError) as e:
        ContentRequest.model_validate(_body({"duration": 3, "visual_elements": [el]}))
    return str(e.value)


@pytest.mark.parametrize("patch", [
    {"to": None}, {"to": "x"}, {"duration": -1}, {"steps": 61}, {"steps": 0}, {"format": {"decimals": 7}},
    {"ease": "nope"}, {"easing": "nope"}, {"foo": 1}, {"sfx": {"source": "assets/sfx/ui", "on": "x"}},
    {"visible": {"from": 1}, "motion": {"actions": []}},
])
def test_counter_invalido_422(patch):
    el = {**_el(), **patch}
    el = {k: v for k, v in el.items() if v is not None}
    _bad(el)


def test_from_ausente_422():
    el = _el()
    del el["from"]
    _bad(el)


def test_aliases_e_raiz_movida_para_motion():
    r = ContentRequest.model_validate(_body({"duration": 3, "visual_elements": [
        _el(easing="out_expo", visible={"from": 1, "to": 2}, actions=[{"preset": "pop_in", "at": 1}])]}))
    el = r.scenes[0].visual_elements[0]
    assert el.ease == "out_expo" and el.motion.visible.from_ == 1 and el.motion.actions[0].preset == "pop_in"


def test_prepare_counter_resolved(client, session, token, cstorage):
    el = _el(steps=7, count_start={"word": "palavras"}, ease="out_expo",
             sfx={"source": "assets/sfx/ui", "on": "each", "volume": 0.5},
             motion={"actions": [{"preset": "pop_in", "at": 1.5, "sfx": "assets/sfx/coins"}],
                     "visible": {"from": 1.5, "to": 3}})
    _, rows = _run(client, session, token, _body(_scene_with([el])))
    r = rows[0].resolved
    ResolvedVideoScene.model_validate(r)
    ce = r["scene"]["visual_elements"][0]
    assert ce["type"] == "counter" and ce["font"]["key"]
    w = next(x for x in r["scene"]["narration"]["words"] if x["word"].strip(".,").lower() == "palavras")
    assert ce["values"][0] == {"t": pytest.approx(w["start_ms"] / 1000), "text": "R$ 300,51"}
    assert ce["values"][-1]["text"] == "R$ 89,90" and len(ce["values"]) <= 8
    assert ce["motion"]["visible"] == {"from": 1.5, "to": 3.0}
    fx = r["scene"]["sfx"]
    each = [f for f in fx if f["anchor"] == "counter"]
    assert len(each) == len(ce["values"]) - 1 and all(f["volume"] == 0.5 for f in each)
    assert each[0]["key"].startswith("assets/sfx/ui/")
    assert [f["start_ms"] for f in fx] == sorted(f["start_ms"] for f in fx)
    assert any(f["anchor"] == "motion" and f["start_ms"] == 1500 for f in fx)


def test_prepare_count_start_default_visible_e_start(client, session, token, cstorage):
    sc = _scene_with([_el(visible={"from": 2, "to": 4}), _el(start=1.2)], narration=False)
    _, rows = _run(client, session, token, _body(sc))
    els = rows[0].resolved["scene"]["visual_elements"]
    assert els[0]["values"][0]["t"] == 2.0 and els[1]["values"][0]["t"] == 1.2


def test_sfx_spec_volume_omitido_e_none():
    assert C.sfx_spec({"sfx": "assets/sfx/x.wav"}) == {"source": "assets/sfx/x.wav", "volume": None}
    assert C.sfx_spec({"sfx": {"source": "assets/sfx/x.wav"}})["volume"] is None
    assert C.sfx_spec({"sfx": {"source": "assets/sfx/x.wav", "volume": 0.2}})["volume"] == 0.2
    assert C.sfx_spec({}) is None


def test_prepare_counter_sfx_usa_sfx_volume(client, session, token, cstorage):
    el = _el(count_start={"word": "palavras"}, sfx="assets/sfx/ui/beep.mp3")
    b = _body(_scene_with([el]))
    b["settings"]["audio"] = {"sfx_volume": 0.4}
    _, rows = _run(client, session, token, b)
    each = [f for f in rows[0].resolved["scene"]["sfx"] if f["anchor"] == "counter"]
    assert len(each) == 1 and each[0]["volume"] == 0.4
