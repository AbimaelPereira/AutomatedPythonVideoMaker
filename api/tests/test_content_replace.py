"""PUT /contents/{uid}: pedido completo, replanejamento por fingerprint (contrato 2026-12-15-editar-conteudo, 3.1-3.4)."""

import copy

from sqlalchemy import select, update

from app.contents.models import Content, Scene
from app.jobs.models import Job
from app.publications.models import YoutubePublication
from tests.helpers import auth, fixture
from tests.test_publications import accs  # noqa: F401  (fixture: contas ativas na marca default)
from worker.loop import drain

PUB_BODY = {"approval": "auto", "youtube": {"title": "Pub", "privacy": "private"}}
THUMB = {"scenes": [{"background": {"visual": {"type": "color", "color": "#112233"}}}]}


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _create(client, token, body=None, name="short_scenes"):
    return client.post("/contents", json=body or fixture(name), headers=auth(token)).json()


def _rendered(client, session, token, cstorage, body=None):
    uid = _create(client, token, body)["uid"]
    c = _content(session, uid)
    drain(session, content_id=c.id)
    return uid, c


def _put(client, token, uid, body, status=200):
    r = client.put(f"/contents/{uid}", json=body, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def _scenes(session, c):
    session.expire_all()
    return list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))


def _vig(session, c):
    session.expire_all()
    return [j for j in session.scalars(select(Job).where(Job.content_id == c.id))
            if j.superseded_by is None and j.status != "superseded"]


def _body(**changes):
    b = copy.deepcopy(fixture("short_scenes"))
    for k, v in changes.items():
        b[k] = v
    return b


def test_sem_mudanca_nao_replaneja(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    total = len(list(session.scalars(select(Job).where(Job.content_id == c.id))))
    d = _put(client, token, uid, fixture("short_scenes"))
    assert d["replanned"] is False and d["replanned_positions"] == [] and d["status"] == "rendered"
    session.expire_all()
    assert len(list(session.scalars(select(Job).where(Job.content_id == c.id)))) == total


def test_troca_uma_cena_no_meio(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    before = {s.position: s for s in _scenes(session, c)}
    keep = {p: (before[p].resolved is not None) for p in (1, 3)}
    body = _body()
    body["scenes"][1]["narration"] = "Texto novo."
    d = _put(client, token, uid, body)
    assert d["replanned"] is True and d["replanned_positions"] == [2]
    after = {s.position: s for s in _scenes(session, c)}
    assert all(keep[p] and after[p].resolved is not None for p in (1, 3))
    assert after[2].resolved is None and after[2].request["narration"] == "Texto novo."
    pend = [j.type for j in _vig(session, c) if j.status == "pending"]
    assert sorted(pend) == sorted(["prepare", "render_video", "render_audio", "concat_video", "mux"])
    assert drain(session, content_id=c.id) == 5
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_adiciona_cena_no_meio(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    body = _body()
    body["scenes"].insert(1, {"narration": "Nova no meio.", "visual_elements": [{"type": "text_box", "text": "Nova"}]})
    d = _put(client, token, uid, body)
    assert d["replanned_positions"] == [2]
    assert [s.position for s in _scenes(session, c)] == [1, 2, 3, 4]
    assert drain(session, content_id=c.id) > 0
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_remove_cena(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    removed_id = _scenes(session, c)[1].id
    body = _body()
    del body["scenes"][1]
    d = _put(client, token, uid, body)
    assert d["replanned"] is True and d["replanned_positions"] == []
    assert [s.position for s in _scenes(session, c)] == [1, 2]
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.scene_id == removed_id)))
    assert any(j.type == "render_audio" and j.status == "pending" for j in _vig(session, c))
    assert drain(session, content_id=c.id) > 0
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_reordena_refaz_saida_final(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    body = _body()
    body["scenes"][0], body["scenes"][2] = body["scenes"][2], body["scenes"][0]
    d = _put(client, token, uid, body)
    assert d["replanned"] is True and d["replanned_positions"] == []
    assert any(j.type == "mux" and j.status == "pending" for j in _vig(session, c))
    assert drain(session, content_id=c.id) > 0


def test_preview_muda_so_o_preview(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    resolved = {s.position: s.resolved for s in _scenes(session, c)}
    d = _put(client, token, uid, _body(preview="approve"))
    assert d["replanned_positions"] == [1, 2, 3]
    after = _scenes(session, c)
    assert all(s.resolved == resolved[s.position] for s in after)  # resolved mantido
    pend = [j for j in _vig(session, c) if j.status == "pending"]
    assert sum(j.type == "preview" for j in pend) == 3
    assert not [j for j in _vig(session, c) if j.type == "prepare" and j.status == "pending"]


def test_tipo_parent_thumb_publish_422(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    before = len(list(session.scalars(select(Job).where(Job.content_id == c.id))))
    _put(client, token, uid, _body(type="image"), 422)
    _put(client, token, uid, _body(parent_uid="NAOEXISTE"), 422)
    _put(client, token, uid, _body(thumbnail=THUMB), 422)
    _put(client, token, uid, _body(publish=PUB_BODY), 422)
    session.expire_all()
    assert len(list(session.scalars(select(Job).where(Job.content_id == c.id)))) == before


def test_422_nada_gravado(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    before = [(s.position, s.resolved is not None) for s in _scenes(session, c)]
    body = _body()
    body["scenes"][1]["background"] = {"visual": {"type": "image", "source": "assets/images/nao_existe.png"}}
    _put(client, token, uid, body, 422)
    assert [(s.position, s.resolved is not None) for s in _scenes(session, c)] == before
    assert len(_scenes(session, c)) == 3


def test_job_running_409(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, cstorage)
    j = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "mux"))
    j.status = "running"
    session.flush()
    body = _body()
    body["scenes"][1]["narration"] = "Mudou."
    _put(client, token, uid, body, 409)
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_publicacao_enviada_409(client, session, token, cstorage, accs):
    body = _body(publish=PUB_BODY, preview="none")
    body["scenes"] = body["scenes"][:2]
    uid, c = _rendered(client, session, token, cstorage, body)
    session.execute(update(YoutubePublication).where(YoutubePublication.content_id == c.id).values(status="published"))
    session.flush()
    changed = _body(publish=None)
    changed["scenes"][0]["narration"] = "Mudou."
    _put(client, token, uid, changed, 409)
    assert client.get(f"/contents/{uid}", headers=auth(token)).status_code == 200  # sem efeito colateral


def test_thumb_replanejado_quando_pai_muda(client, session, token, cstorage):
    body = _body(thumbnail=THUMB)
    created = _create(client, token, body)
    uid, child_uid = created["uid"], created["thumbnail_uid"]
    c = _content(session, uid)
    child = _content(session, child_uid)
    drain(session, content_id=c.id)
    drain(session, content_id=child.id)
    assert client.get(f"/contents/{child_uid}", headers=auth(token)).json()["status"] == "rendered"
    changed = _body(thumbnail=None)
    changed["scenes"][1]["narration"] = "Mudou."
    d = _put(client, token, uid, changed)
    assert d["replanned_positions"] == [2]
    child_vig = _vig(session, child)
    assert child_vig and all(j.status == "pending" for j in child_vig)
    session.expire_all()
    assert any(j.status == "superseded" for j in session.scalars(select(Job).where(Job.content_id == child.id)))


def test_scene_busy_vira_409_com_rollback(client, session, token, cstorage, monkeypatch):
    from app.contents import service
    monkeypatch.setattr(service, "_guard", lambda s, c, t: None)  # o SceneBusy do replanejamento precisa pegar
    uid, c = _rendered(client, session, token, cstorage)
    session.expire_all()
    session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "mux")).status = "running"
    session.flush()
    body = _body()
    body["scenes"][0]["narration"] = "Mudou."
    _put(client, token, uid, body, 409)
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))
    assert [s.position for s in _scenes(session, c)] == [1, 2, 3]


def test_remocao_no_meio_replaneja_directory_depois(client, session, token, cstorage):
    body = {
        "title": "Dir", "type": "video", "preview": "none", "output": {"ratio": "9:16", "quality": "low"},
        "scenes": [
            {"duration": 2},
            {"duration": 3},
            {"duration": 2,
             "background": {"visual": {"type": "directory", "source": "assets/images"}}},
        ],
    }
    uid = _create(client, token, body)["uid"]
    c = _content(session, uid)
    d = _put(client, token, uid, {**body, "scenes": [body["scenes"][0], body["scenes"][2]]})
    assert d["replanned_positions"] == [2]
    assert [s.position for s in _scenes(session, c)] == [1, 2]
