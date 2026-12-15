"""PATCH /contents/{uid}: título, output, settings (merge patch) e force (contrato 2026-12-15-editar-conteudo, 3.2-3.3)."""

from sqlalchemy import select

from app.contents.models import Content, Scene
from app.jobs.models import Job
from tests.helpers import auth, fixture
from worker.loop import drain


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _rendered(client, session, token, cstorage, name="short_scenes"):
    uid = client.post("/contents", json=fixture(name), headers=auth(token)).json()["uid"]
    c = _content(session, uid)
    drain(session, content_id=c.id)
    return uid, c


def _patch(client, token, uid, body, status=200):
    r = client.patch(f"/contents/{uid}", json=body, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def _vig(session, c):
    session.expire_all()
    return [j for j in session.scalars(select(Job).where(Job.content_id == c.id))
            if j.superseded_by is None and j.status != "superseded"]


def _types(session, c, t):
    return [j for j in _vig(session, c) if j.type == t]


def test_so_titulo_nao_replaneja(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    total = len(list(session.scalars(select(Job).where(Job.content_id == c.id))))
    d = _patch(client, token, uid, {"title": "Novo título"})
    assert d["title"] == "Novo título" and d["replanned"] is False and d["replanned_positions"] == []
    session.expire_all()
    assert c.request["title"] == "Novo título"
    assert len(list(session.scalars(select(Job).where(Job.content_id == c.id)))) == total


def test_tts_voice_replaneja_cenas_com_narracao(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    d = _patch(client, token, uid, {"settings": {"tts": {"voice": "pt-BR-OutraVoz"}}})
    assert d["replanned"] is True and d["replanned_positions"] == [1, 2, 3]
    session.expire_all()
    assert c.settings["tts"]["voice"] == "pt-BR-OutraVoz"
    assert len(_types(session, c, "prepare")) == 3


def test_null_remove_chave(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    assert "subtitle" in c.settings
    _patch(client, token, uid, {"settings": {"subtitle": None}})
    session.expire_all()
    assert "subtitle" not in c.settings


def test_troca_de_provider_substitui_tts(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    _patch(client, token, uid, {"settings": {"tts": {"provider": "kokoro", "voice": "af_bella"}}})
    session.expire_all()
    assert c.settings["tts"] == {"provider": "kokoro", "voice": "af_bella"}


def test_output_ratio_replaneja_tudo(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    d = _patch(client, token, uid, {"output": {"ratio": "16:9", "quality": "medium"}})
    assert d["replanned_positions"] == [1, 2, 3]
    session.expire_all()
    assert c.settings["output"] == {"ratio": "16:9", "quality": "medium"}


def test_transitions_liga_e_desliga(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    assert not _types(session, c, "render_transition")
    d = _patch(client, token, uid, {"settings": {"transitions": {"type": "dissolve", "duration": 0.5}}})
    assert d["replanned_positions"] == [1, 2, 3]
    assert len(_types(session, c, "render_transition")) == 2  # N-1 emendas
    assert drain(session, content_id=c.id) > 0
    d = _patch(client, token, uid, {"settings": {"transitions": None}})
    assert not _types(session, c, "render_transition")
    assert d["replanned_positions"] == [1, 2, 3]


def test_force_replaneja_sem_mudanca(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    d = _patch(client, token, uid, {"force": True})
    assert d["replanned"] is True and d["replanned_positions"] == [1, 2, 3]
    assert drain(session, content_id=c.id) == 9
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_campos_invalidos_422_nada_gravado(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    before = dict(c.settings)
    _patch(client, token, uid, {"campo_extra": 1}, 422)
    _patch(client, token, uid, {"settings": {"output": {"ratio": "16:9"}}}, 422)
    _patch(client, token, uid, {"settings": {"subtitle": {"font": "assets/fonts/nao_existe.ttf"}}}, 422)
    _patch(client, token, uid, {"title": None}, 422)
    session.expire_all()
    assert c.settings == before


def test_tts_em_imagem_422(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage, name="image_carousel")
    _patch(client, token, uid, {"settings": {"tts": {"provider": "kokoro", "voice": "af_bella"}}}, 422)


def test_running_409(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    j = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "mux"))
    j.status = "running"
    session.flush()
    _patch(client, token, uid, {"output": {"ratio": "16:9", "quality": "medium"}}, 409)


def test_outra_marca_404(client, session, token, cstorage):
    from app.brands.models import Brand
    from tests.helpers import token_for

    uid, _ = _rendered(client, session, token, cstorage)
    other = Brand(slug="outra_so_neste_teste", name="Outra")
    session.add(other)
    session.flush()
    t2 = token_for(session, other, email="outro-edit@example.com")
    assert client.patch(f"/contents/{uid}", json={"title": "x"}, headers=auth(t2)).status_code == 404


def test_scene_busy_vira_409_com_rollback(client, session, token, cstorage, monkeypatch):
    from app.contents import service
    monkeypatch.setattr(service, "_guard", lambda s, c, t: None)
    uid, c = _rendered(client, session, token, cstorage)
    session.expire_all()
    scene = session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == 1))
    j = session.scalar(select(Job).where(Job.scene_id == scene.id, Job.type == "render_video"))
    j.status = "running"
    session.flush()
    _patch(client, token, uid, {"settings": {"tts": {"voice": "pt-BR-OutraVoz"}}}, 409)
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_troca_de_provider_reflete_no_request(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    _patch(client, token, uid, {"settings": {"tts": {"provider": "kokoro", "voice": "af_bella", "speed": 1.2}}})
    _patch(client, token, uid, {"settings": {"tts": {"provider": "polly", "voice": "Camila"}}})
    session.expire_all()
    assert c.settings["tts"] == {"provider": "polly", "voice": "Camila"}
    assert c.request["settings"]["tts"] == {"provider": "polly", "voice": "Camila"}
