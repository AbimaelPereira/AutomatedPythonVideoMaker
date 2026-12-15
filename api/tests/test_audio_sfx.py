"""Música por escopo, loop/playlist, ducking (merge) e SFX no resolved. Marca `default`, FAKE_GENERATORS=1."""

import copy

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.contents.models import Content
from app.contents.schemas import ContentRequest
from app.contents.settings import effective
from app.jobs.models import Job
from tests.helpers import auth, default_brand, fixture
from tests.test_motion import _body as motion_body
from tests.test_motion import _scene_with
from tests.test_prepare import _run

MUSIC = "assets/music/classico"
OUT = {"ratio": "9:16", "quality": "low"}


def _scene(text, **kw):
    return {"narration": text, **kw}


def _body(chapters=None, scenes=None, audio=None, **settings):
    b = {"title": "t", "type": "video", "preview": "none", "output": OUT,
         "settings": {"background": {"audio": audio or {"type": "directory", "source": MUSIC, "volume": 0.1}},
                      **settings}}
    if chapters:
        b["chapters"] = chapters
    else:
        b["scenes"] = scenes
    return b


def _ch(title, *scenes, settings=None):
    c = {"title": title, "scenes": list(scenes)}
    if settings:
        c["settings"] = settings
    return c


def _prepare_pending(session, c):
    from worker.loop import run_one

    while session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare", Job.status == "pending")):
        run_one(session, content_id=c.id)


def _audio(s):
    return s.resolved["settings"]["background"]["audio"]


# ---------- A: escopo da música ----------


def test_musica_mesma_por_capitulo(client, session, token, cstorage):
    b = _body(chapters=[_ch("a", _scene("um."), _scene("dois.")), _ch("b", _scene("tres."), _scene("quatro."))])
    _, sc = _run(client, session, token, b)
    a = [_audio(s) for s in sc]
    assert a[0]["key"] == a[1]["key"] and a[2]["key"] == a[3]["key"]
    assert [x["scope"] for x in a] == ["chapter"] * 4
    assert [x["group"] for x in a] == ["c1", "c1", "c2", "c2"]
    assert a[0]["strategy"] == "loop" and "tracks" not in a[0] or a[0]["tracks"] is None


def test_musica_mesma_sem_capitulos(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body(scenes=[_scene("um."), _scene("dois."), _scene("tres.")]))
    a = [_audio(s) for s in sc]
    assert len({x["key"] for x in a}) == 1
    assert {(x["scope"], x["group"]) for x in a} == {("content", "content")}


def test_musica_propria_da_cena(client, session, token, cstorage):
    own = {"type": "file", "source": "assets/music/inspiration/Future Glider - Brian Bolger.mp3", "volume": 0.3}
    _, sc = _run(client, session, token, _body(scenes=[_scene("um."), _scene("dois.", background={"audio": own})]))
    assert _audio(sc[0])["scope"] == "content"
    a = _audio(sc[1])
    assert a["scope"] == "scene" and a["group"] == "s2" and a["key"] == own["source"] and a["volume"] == 0.3


def test_musica_null_remove(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body(scenes=[_scene("um."), _scene("dois.", background={"audio": None})]))
    assert _audio(sc[0]) is not None and _audio(sc[1]) is None


def test_playlist_tracks_iguais_no_escopo(client, session, token, cstorage):
    au = {"type": "directory", "source": "assets/music/inspiration", "strategy": "playlist"}
    b = _body(chapters=[_ch("a", _scene("um."), _scene("dois.")), _ch("b", _scene("tres."))], audio=au)
    _, sc = _run(client, session, token, b)
    a = [_audio(s) for s in sc]
    assert a[0]["strategy"] == "playlist" and a[0]["tracks"][0] == a[0]["key"]
    assert a[0]["tracks"] == a[1]["tracks"]
    assert len(a[0]["tracks"]) == 3 and len(set(a[0]["tracks"])) == 3
    assert a[2]["tracks"][0] == a[2]["key"]


def test_loop_sem_tracks_e_redo_mantem_musica(client, session, token, cstorage):
    c, sc = _run(client, session, token, _body(scenes=[_scene("um."), _scene("dois.")]))
    before = copy.deepcopy(_audio(sc[1]))
    assert before["strategy"] == "loop" and before.get("tracks") is None
    r = client.put(f"/contents/{c.uid}/scenes/2", json={"request": None, "force": True}, headers=auth(token))
    assert r.status_code == 200
    _prepare_pending(session, c)
    session.refresh(sc[1])
    assert _audio(sc[1]) == before


def test_strategy_com_file_422(client, token, cstorage):
    au = {"type": "file", "source": "assets/music/inspiration/Future Glider - Brian Bolger.mp3",
          "strategy": "playlist"}
    r = client.post("/contents", json=_body(scenes=[_scene("um.")], audio=au), headers=auth(token))
    assert r.status_code == 422


# ---------- A: ducking ----------


def test_ducking_merge_camadas():
    content = {"audio": {"ducking": {"enabled": True, "amount_db": 8}}}
    ch = {"audio": {"ducking": {"amount_db": 12, "release_ms": 900}}}
    scene = {"audio": {"ducking": {"amount_db": 15}}}
    st, _, _ = effective(content, OUT, ch, scene)
    assert st["audio"] == {"ducking": {"enabled": True, "amount_db": 15, "attack_ms": 150, "release_ms": 900,
                                       "merge_gap_ms": 300}, "music_crossfade_ms": 500}
    st, _, _ = effective({}, OUT, None, {})
    assert st["audio"]["ducking"]["enabled"] is False  # desligado por padrão


def test_ducking_no_resolved(client, session, token, cstorage):
    b = _body(chapters=[_ch("a", _scene("um."), _scene("dois.", audio={"ducking": {"amount_db": 20}}),
                            settings={"audio": {"music_crossfade_ms": 100}})])
    b["settings"]["audio"] = {"ducking": {"enabled": True, "amount_db": 6}}
    _, sc = _run(client, session, token, b)
    a0, a1 = (s.resolved["settings"]["audio"] for s in sc)
    assert a0 == {"ducking": {"enabled": True, "amount_db": 6, "attack_ms": 150, "release_ms": 400,
                              "merge_gap_ms": 300}, "music_crossfade_ms": 100}
    assert a1["ducking"]["amount_db"] == 20 and a1["ducking"]["enabled"] is True


def test_resolved_sempre_tem_audio_completo(client, session, token, cstorage):
    _, sc = _run(client, session, token, fixture("short_scenes"))
    for s in sc:
        assert s.resolved["settings"]["audio"]["ducking"]["enabled"] is False
        assert s.resolved["settings"]["audio"]["music_crossfade_ms"] == 500


@pytest.mark.parametrize("patch", [
    lambda d: d["settings"].update(audio={"ducking": {"enabled": True}}),
    lambda d: d["scenes"][0].update(audio={"music_crossfade_ms": 1}),
    lambda d: d["scenes"][0].update(sfx=[{"type": "file", "source": "assets/sfx/ui/beep.mp3", "at": {"ms": 0}}]),
    lambda d: d["settings"].update(audio={"sfx_volume": 0.5}),
])
def test_image_recusa_audio_e_sfx(patch):
    d = copy.deepcopy(fixture("image_carousel"))
    patch(d)
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_image_audio_422_no_post(client, token, cstorage):
    d = fixture("image_carousel")
    d["settings"] = {**(d.get("settings") or {}), "audio": {"ducking": {"enabled": True}}}
    assert client.post("/contents", json=d, headers=auth(token)).status_code == 422


@pytest.mark.parametrize("ducking", [{"amount_db": 41}, {"amount_db": -1}, {"attack_ms": -1}])
def test_ducking_invalido(ducking):
    d = fixture("short_scenes")
    d["settings"]["audio"] = {"ducking": ducking}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


# ---------- B: SFX ----------

WHOOSH = "assets/sfx/whoosh"
INPUT = "assets/sfx/ui/beep.mp3"


def _sfx_scene(*sfx, **kw):
    return _scene("Uma frase com varias palavras de teste.", sfx=list(sfx), **kw)


def _sfx(at, type_="file", source=INPUT, **kw):
    return {"type": type_, "source": source, "at": at, **kw}


def test_sfx_formas_de_at(client, session, token, cstorage):
    sc_req = _sfx_scene(
        _sfx({"ms": 1200}, volume=0.8),
        _sfx({"word_index": 2}, offset_ms=-100),
        _sfx({"transition": "in"}),
        _sfx({"transition": "out"}, offset_ms=50),
    )
    b = _body(scenes=[sc_req])
    b["settings"]["transitions"] = {"outro": {"duration": 0}}  # marca default liga o outro
    _, sc = _run(client, session, token, b)
    r = sc[0].resolved
    dur = r["scene"]["duration_ms"]
    w = r["scene"]["narration"]["words"]
    fx = r["scene"]["sfx"]
    assert [f["anchor"] for f in fx] == ["ms", "word", "transition_in", "transition_out"]
    assert fx[0] == {"key": INPUT, "volume": 0.8, "start_ms": 1200, "anchor": "ms"}
    assert fx[1]["start_ms"] == w[2]["start_ms"] - 100
    assert fx[2]["start_ms"] == 0 and fx[2]["volume"] == 1.0
    assert fx[3]["start_ms"] == dur + 50  # transições desligadas: início da saída = fim da cena


def test_sfx_transition_out_com_transicoes(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"transition": "out"}))])
    b["settings"]["transitions"] = {"duration": 0.5, "outro": {"duration": 0}}
    _, sc = _run(client, session, token, b)
    # uma cena só, sem outro: fim da cena (emenda não existe)
    assert sc[0].resolved["scene"]["sfx"][0]["start_ms"] == sc[0].resolved["scene"]["duration_ms"]


def test_sfx_transition_out_com_outro(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"transition": "out"}))])
    b["settings"]["transitions"] = {"outro": {"duration": 0.5}}
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved["scene"]["sfx"][0]["start_ms"] == sc[0].resolved["scene"]["duration_ms"] - 500


def test_sfx_directory_estavel_e_sem_copia(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}, "directory", WHOOSH), _sfx({"ms": 5}, "directory", WHOOSH))])
    c, sc = _run(client, session, token, b)
    keys = [f["key"] for f in sc[0].resolved["scene"]["sfx"]]
    assert all(k.startswith(WHOOSH + "/") for k in keys)
    assert not any((cstorage / f"contents/{c.uid}").rglob("whoosh*"))
    client.put(f"/contents/{c.uid}/scenes/1", json={"request": None, "force": True}, headers=auth(token))
    _prepare_pending(session, c)
    session.refresh(sc[0])
    assert [f["key"] for f in sc[0].resolved["scene"]["sfx"]] == keys


def test_sfx_word_index_fora_do_intervalo_falha_o_prepare(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"word_index": 99}))])
    c, sc = _run(client, session, token, b)
    assert sc[0].resolved is None
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    assert job.status == "failed" and "word_index" in job.error


def test_sfx_word_index_sem_narracao_falha(client, session, token, cstorage):
    b = _body(scenes=[{"duration": 2, "sfx": [_sfx({"word_index": 0})]}])
    c, sc = _run(client, session, token, b)
    assert sc[0].resolved is None
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    assert job.status == "failed" and "narração" in job.error


def test_sfx_chave_inexistente_422_no_post(client, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}, source="assets/sfx/nao-existe.mp3"))])
    assert client.post("/contents", json=b, headers=auth(token)).status_code == 422


def test_sfx_chave_inexistente_no_resolved_falha(client, session, token, cstorage, monkeypatch):
    from app.contents import prepare

    real = prepare.pick.pick_file
    monkeypatch.setattr(prepare.pick, "pick_file",
                        lambda d, **kw: "assets/sfx/fantasma.mp3" if "sfx" in kw["seed"] else real(d, **kw))
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}, "directory", WHOOSH))])
    c, sc = _run(client, session, token, b)
    assert sc[0].resolved is None


@pytest.mark.parametrize("at", [{}, {"ms": 1, "word_index": 1}, {"transition": "meio"}, {"ms": -5}])
def test_sfx_at_invalido(at):
    d = _body(scenes=[_sfx_scene(_sfx(at))])
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_resolved_sem_sfx_tem_lista_vazia(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body(scenes=[_scene("um.")]))
    assert sc[0].resolved["scene"]["sfx"] == []


# ---------- B: volume global dos SFX (audio.sfx_volume) ----------


@pytest.fixture
def brand_defaults(session):
    """Marca `default`: restaura `defaults` no teardown."""
    brand = default_brand(session)
    original = copy.deepcopy(brand.defaults)
    yield brand
    brand.defaults = original
    session.flush()


def _sfx_vols(s):
    return [f["volume"] for f in s.resolved["scene"]["sfx"]]


def test_sfx_volume_fallback_na_cena(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}), _sfx({"ms": 5}))])
    b["settings"]["audio"] = {"sfx_volume": 0.5}
    _, sc = _run(client, session, token, b)
    assert _sfx_vols(sc[0]) == [0.5, 0.5]


def test_sfx_volume_explicito_vence(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}, volume=0.9), _sfx({"ms": 5}), audio={"sfx_volume": 0.3})])
    _, sc = _run(client, session, token, b)
    assert _sfx_vols(sc[0]) == [0.9, 0.3]


def test_sem_sfx_volume_fica_1_0_e_fora_do_resolved(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}))])
    _, sc = _run(client, session, token, b)
    assert _sfx_vols(sc[0]) == [1.0]
    assert "sfx_volume" not in sc[0].resolved["settings"]["audio"]


def test_sfx_volume_fora_do_resolved_com_sfx_volume(client, session, token, cstorage):
    b = _body(scenes=[_sfx_scene(_sfx({"ms": 0}))])
    b["settings"]["audio"] = {"sfx_volume": 0.4}
    _, sc = _run(client, session, token, b)
    assert "sfx_volume" not in sc[0].resolved["settings"]["audio"]
    assert sc[0].resolved["settings"]["audio"]["music_crossfade_ms"] == 500


def test_sfx_volume_null_na_cena_remove_heranca(client, session, token, cstorage):
    b = _body(chapters=[_ch("a", _sfx_scene(_sfx({"ms": 0})), _sfx_scene(_sfx({"ms": 0}), audio={"sfx_volume": None}),
                            settings={"audio": {"sfx_volume": 0.5}})])
    _, sc = _run(client, session, token, b)
    assert _sfx_vols(sc[0]) == [0.5] and _sfx_vols(sc[1]) == [1.0]


def test_sfx_volume_precedencia_marca_conteudo_capitulo_cena(client, session, token, cstorage, brand_defaults):
    d = copy.deepcopy(brand_defaults.defaults)
    d.setdefault("audio", {})["sfx_volume"] = 0.5
    brand_defaults.defaults = d
    session.flush()
    b = _body(chapters=[
        _ch("a", _sfx_scene(_sfx({"ms": 0})), _sfx_scene(_sfx({"ms": 0}), audio={"sfx_volume": 0.2}),
            settings={"audio": {"sfx_volume": 0.4}}),
        _ch("b", _sfx_scene(_sfx({"ms": 0}), audio={"sfx_volume": 0.7})),
    ])
    b["settings"]["audio"] = {"sfx_volume": 0.6}
    _, sc = _run(client, session, token, b)
    assert [_sfx_vols(s) for s in sc] == [[0.4], [0.2], [0.7]]


def test_sfx_volume_so_da_marca(client, session, token, cstorage, brand_defaults):
    d = copy.deepcopy(brand_defaults.defaults)
    d.setdefault("audio", {})["sfx_volume"] = 0.5
    brand_defaults.defaults = d
    session.flush()
    _, sc = _run(client, session, token, _body(scenes=[_sfx_scene(_sfx({"ms": 0}))]))
    assert _sfx_vols(sc[0]) == [0.5]


def test_sfx_volume_em_acao_de_motion(client, session, token, cstorage):
    acts = [{"at": 1.0, "preset": "pop_in", "sfx": "assets/sfx/ui/beep.mp3"},
            {"at": 2.0, "preset": "pop_in", "sfx": {"source": "assets/sfx/ui/beep.mp3", "volume": 0.9}}]
    b = motion_body(_scene_with([{"type": "text_box", "text": "a", "motion": {"actions": acts}}], narration=False))
    b["settings"]["audio"] = {"sfx_volume": 0.5}
    _, rows = _run(client, session, token, b)
    fx = [f for f in rows[0].resolved["scene"]["sfx"] if f["anchor"] == "motion"]
    assert [f["volume"] for f in fx] == [0.5, 0.9]
