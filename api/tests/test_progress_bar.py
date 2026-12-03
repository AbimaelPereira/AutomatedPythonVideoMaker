"""Elemento `progress_bar` (contrato 2026-12-03-progress-bar.md). Marca `default`."""

import json
import shlex
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from app.core.config import settings
from tests.helpers import auth, fixture
from tests.test_motion import _body, _scene_with
from tests.test_prepare import _run
from worker.studio import run_studio

FONT = "assets/fonts/Inter/Inter-700.ttf"
_STUDIO_EL = Path(__file__).resolve().parents[2] / "studio" / "studio" / "elements" / "progress_bar.py"


def _pb(**kw):
    return {"type": "progress_bar", **kw}


def _bad(el):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body(_scene_with([el], narration=False)))


def _els(client, session, token, els, narration=False):
    _, rows = _run(client, session, token, _body(_scene_with(els, narration=narration)))
    r = rows[0].resolved
    ResolvedVideoScene.model_validate(r)
    return r["scene"]["visual_elements"], r


def test_pedido_completo_valido():
    ContentRequest.model_validate(_body(_scene_with([_pb(**{
        "from": 0, "to": 1, "start": {"word": "palavras"}, "duration": 2.2, "ease": "in_out_cubic", "height": 18,
        "color": "#0E0D0F", "track_color": None, "radius": None, "percent": True,
        "percent_style": {"font": FONT, "font_size": 28, "color": "#000", "position": "inside", "gap": 0},
        "placement": {"width": "60%", "height": 40}, "end": None, "motion": None})], narration=False)))


@pytest.mark.parametrize("patch", [
    {"from": 0.8, "to": 0.2}, {"from": -0.1}, {"to": 1.1}, {"start": -1}, {"start": {}}, {"duration": 0.04},
    {"duration": 31}, {"ease": "nope"}, {"height": 1}, {"height": 201}, {"radius": -1}, {"foo": 1},
    {"percent_style": {"position": "below"}}, {"percent_style": {"gap": 201}}, {"percent_style": {"gap": -1}},
    {"percent_style": {"font_size": 0}}, {"percent_style": {"font": "/etc/x.ttf"}},
])
def test_invalido_422(patch):
    _bad(_pb(**patch))


def test_post_422_e_fonte_inexistente(client, token, cstorage):
    for el in (_pb(**{"from": 1, "to": 0}), _pb(percent=True, percent_style={"font": "assets/fonts/nao.ttf"})):
        r = client.post("/contents", json=_body(_scene_with([el], narration=False)), headers=auth(token))
        assert r.status_code == 422, r.text


def test_imagem_422():
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [_pb()]
    with pytest.raises(ValidationError, match="progress_bar"):
        ContentRequest.model_validate(b)


def test_prepare_defaults(client, session, token, cstorage):
    els, r = _els(client, session, token, [_pb()])
    e = els[0]
    assert r["version"] == 5
    assert (e["from"], e["to"], e["start_t"], e["duration"], e["ease"]) == (0, 1, 0, 2.2, "in_out_cubic")
    assert (e["height"], e["radius"], e["color"], e["track_color"]) == (18, 9, "#0E0D0F", "#E6E6E8")
    assert e["percent"] is None and e["start"] == 0 and e["end"] is None


def test_percent_defaults_e_valores(client, session, token, cstorage):
    els, r = _els(client, session, token, [
        _pb(percent=True), _pb(percent=True, height=30, color="#FF0000"),
        _pb(percent=True, percent_style={"font": FONT, "font_size": 40, "color": "#123456", "position": "above",
                                         "gap": 0}),
        _pb(percent_style={"gap": 4})])
    a, b, c, d = (e["percent"] for e in els)
    assert a["font"]["key"] == r["settings"]["subtitle"]["font"]["key"]
    assert (a["font_size"], a["color"], a["position"], a["gap"]) == (29, "#0E0D0F", "right", 12)
    assert (b["font_size"], b["color"]) == (48, "#FF0000")
    assert c == {"font": {"key": FONT}, "font_size": 40, "color": "#123456", "position": "above", "gap": 0}
    assert d is None


def test_radius_e_track_color(client, session, token, cstorage):
    els, _ = _els(client, session, token, [
        _pb(radius=None, height=40), _pb(radius=4), _pb(radius=99, height=20), _pb(height=17),
        _pb(radius=0, track_color=None, placement={"width": "60%", "height": 99})])
    assert [e["radius"] for e in els] == [20, 4, 10, 8.5, 0]
    assert els[4]["track_color"] is None and els[0]["track_color"] == "#E6E6E8"
    assert "height" not in els[4]["placement"]


def test_start_segundos_default_e_visible(client, session, token, cstorage):
    els, _ = _els(client, session, token, [
        _pb(start=1.5), _pb(motion={"visible": {"from": 2, "to": 4}}),
        _pb(motion={"visible": {"from": 2, "to": 4}}, start=3), _pb(), _pb(start=99)])
    assert [e["start_t"] for e in els] == [1.5, 2, 3, 0, 5]
    assert all(e["start"] == 0 for e in els)


def test_start_ancora(client, session, token, cstorage):
    els, r = _els(client, session, token, [_pb(start={"word": "palavras", "offset": 0.07})], narration=True)
    w = next(x for x in r["scene"]["narration"]["words"] if x["word"].strip(".,").lower() == "palavras")
    assert els[0]["start_t"] == pytest.approx(w["start_ms"] / 1000 + 0.07, abs=1e-3)
    assert els[0]["start"] == 0


def test_start_ancora_strict_nao_achada_falha_prepare(client, session, token, cstorage):
    el = _pb(start={"word": "inexistente"}, motion={"on_missing": "strict"})
    _, rows = _run(client, session, token, _body(_scene_with([el])))
    assert rows[0].resolved is None


def test_resolved_invalido(client, session, token, cstorage):
    _, r = _els(client, session, token, [_pb(percent=True)])
    for patch in ({"start_t": 5.01}, {"from": 0.9, "to": 0.1}, {"radius": 10}, {"percent": {"gap": 1}}):
        bad = json.loads(json.dumps(r))
        bad["scene"]["visual_elements"][0].update(patch)
        with pytest.raises(ValidationError):
            ResolvedVideoScene.model_validate(bad)


@pytest.mark.studio
@pytest.mark.skipif(not (_STUDIO_EL.is_file() and shutil.which("ffmpeg")
                         and shutil.which(shlex.split(settings.STUDIO_BIN)[0])),
                    reason="studio sem progress_bar ou ffmpeg/uv indisponível")
def test_resolved_passa_no_studio_validate(client, session, token, cstorage):
    _, r = _els(client, session, token, [
        _pb(percent=True, start={"word": "palavras"}), _pb(height=17, track_color=None)], narration=True)
    assert run_studio("validate", ["--input", "-"], stdin=r)["ok"]
