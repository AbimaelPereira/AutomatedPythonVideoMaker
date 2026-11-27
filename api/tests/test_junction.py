"""Junctions (A2) e sombra `{}` (A1): contrato 2026-11-27-studio-junctions.md."""

import pytest
from pydantic import ValidationError

from app.contents.defaults import SUBTITLE_SHADOW
from app.contents.prepare import _resolve_shadow
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.helpers import auth, fixture
from tests.test_prepare import _run


def _body(scenes, settings=None, chapters=None):
    b = fixture("short_scenes")
    b.pop("scenes", None)
    b["settings"] = {**(b.get("settings") or {}), **(settings or {})}
    if chapters:
        b["chapters"] = chapters
    else:
        b["scenes"] = scenes
    return b


def _d(extra=None):
    return {"narration": "oi", "duration": 3, **(extra or {})}


JD = {"junction": {"type": "dissolve", "duration": 0.5}}


# ---- A1: sombra ----


def test_resolve_shadow_regra():
    assert _resolve_shadow(None) is None
    assert _resolve_shadow({}) == SUBTITLE_SHADOW
    assert _resolve_shadow({"blur": 1}) == {**SUBTITLE_SHADOW, "blur": 1}


def test_shadow_vazio_vira_default_e_null_remove(client, session, token, cstorage):
    b = _body([
        _d({"subtitle": {"shadow": {}}}),
        _d({"subtitle": {"shadow": None}}),
        _d(),
    ])
    _, sc = _run(client, session, token, b)
    sub = [s.resolved["settings"]["subtitle"] for s in sc]
    assert sub[0]["shadow"] == SUBTITLE_SHADOW
    assert "shadow" not in sub[1] and "shadow" not in sub[2]


def test_shadow_vazio_no_conteudo(client, session, token, cstorage):
    b = _body([_d(), _d({"subtitle": {"shadow": None}})], settings={"subtitle": {"shadow": {}}})
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved["settings"]["subtitle"]["shadow"] == SUBTITLE_SHADOW
    assert "shadow" not in sc[1].resolved["settings"]["subtitle"]


# ---- A2: pedido ----


def test_junction_duration_em_cena_ou_capitulo_422():
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body([_d({"junction": {"duration": 0.5}})]))
    ch = [{"title": "c", "settings": {"junction": {"duration": 0.5}}, "scenes": [_d()]}]
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body(None, chapters=ch))
    ContentRequest.model_validate(_body([_d({"junction": {"type": "none"}})], settings=JD))


def test_junction_duration_limites():
    for bad in (-0.1, 2.5):
        with pytest.raises(ValidationError):
            ContentRequest.model_validate(_body([_d()], settings={"junction": {"duration": bad}}))


def test_junction_em_image_422():
    b = fixture("image_carousel")
    b["settings"] = {**(b.get("settings") or {}), **JD}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(b)
    b = fixture("image_carousel")
    b["scenes"][0]["junction"] = {"type": "fade"}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(b)


def test_redo_com_duration_na_cena_422(client, session, token, cstorage):
    c, _ = _run(client, session, token, _body([_d(), _d()]))
    r = client.put(f"/contents/{c.uid}/scenes/1", json={"request": {"junction": {"duration": 1}}},
                   headers=auth(token))
    assert r.status_code == 422


# ---- A2: resolved ----


def test_desligada_nao_emite_chaves_novas(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d(), _d()]))
    for s in sc:
        st = s.resolved["settings"]
        assert "junction" not in st
        assert set(st["transitions"]) == {"enabled", "type", "duration"}


def test_resolved_tres_cenas_formato(client, session, token, cstorage):
    b = _body([_d(), _d({"junction": {"type": "wipeleft"}}), _d()], settings={**JD, "transitions": {"enabled": True}})
    _, sc = _run(client, session, token, b)
    r = [s.resolved for s in sc]
    for x in r:
        ResolvedVideoScene.model_validate(x)
    assert r[0]["settings"]["junction"] == {"type": "dissolve", "frames": 15, "in_frames": 0, "out_frames": 15}
    assert r[1]["settings"]["junction"] == {"type": "wipeleft", "frames": 15, "in_frames": 15, "out_frames": 15}
    assert r[2]["settings"]["junction"] == {"type": "dissolve", "frames": 15, "in_frames": 15, "out_frames": 0}
    tr = [x["settings"]["transitions"] for x in r]
    assert (tr[0]["in"], tr[0]["out"]) == (True, False)
    assert (tr[1]["in"], tr[1]["out"]) == (False, False)
    assert (tr[2]["in"], tr[2]["out"]) == (False, True)


def test_type_none_corta_o_par(client, session, token, cstorage):
    b = _body([_d({"junction": {"type": "none"}}), _d(), _d()], settings=JD)
    _, sc = _run(client, session, token, b)
    j = [s.resolved["settings"]["junction"] for s in sc]
    assert (j[0]["type"], j[0]["in_frames"], j[0]["out_frames"]) == ("none", 0, 0)
    assert (j[1]["in_frames"], j[1]["out_frames"]) == (0, 15)
    assert (j[2]["in_frames"], j[2]["out_frames"]) == (15, 0)


def test_type_por_capitulo(client, session, token, cstorage):
    ch = [{"title": "a", "settings": {"junction": {"type": "none"}}, "scenes": [_d(), _d()]},
          {"title": "b", "scenes": [_d()]}]
    _, sc = _run(client, session, token, _body(None, settings=JD, chapters=ch))
    j = [s.resolved["settings"]["junction"] for s in sc]
    # cena 2 (type none herdado) corta o par 2->3; cena 1 emenda com a 2
    assert [(x["in_frames"], x["out_frames"]) for x in j] == [(0, 0), (0, 0), (0, 0)]


def test_cena_unica_sem_overlap(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d()], settings=JD))
    assert sc[0].resolved["settings"]["junction"]["out_frames"] == 0


def test_duracao_da_narracao_soma_T_so_sem_duration(client, session, token, cstorage):
    nar = {"narration": "uma frase um pouco mais longa para medir"}
    _, a = _run(client, session, token, _body([dict(nar), dict(nar)]))
    _, b = _run(client, session, token, _body([dict(nar), dict(nar)], settings={"junction": {"duration": 0.5}}))
    base = [s.resolved["scene"]["duration_ms"] for s in a]
    got = [s.resolved["scene"]["duration_ms"] for s in b]
    assert got == [base[0] + 500, base[1]]  # só a cena com emenda de saída
    _, c = _run(client, session, token, _body([_d(), _d()], settings=JD))
    assert [s.resolved["scene"]["duration_ms"] for s in c] == [3000, 3000]  # duration explícita não muda


def test_cena_curta_demais_falha_prepare(client, session, token, cstorage):
    b = _body([_d(), {"narration": "oi", "duration": 0.5}], settings=JD)
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved is not None and sc[1].resolved is None


def test_sfx_out_ancora_na_emenda(client, session, token, cstorage):
    sfx = {"type": "file", "source": "assets/sfx/input.mp3", "at": {"transition": "out"}}
    b = _body([_d({"sfx": [sfx]}), _d()], settings={**JD, "transitions": {"enabled": True, "duration": 0.9}})
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved["scene"]["sfx"][0]["start_ms"] == 3000 - 500
