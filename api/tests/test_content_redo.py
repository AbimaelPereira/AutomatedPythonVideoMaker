"""POST /contents/{uid}/redo: refaz tudo, sem mudar o pedido (contrato 2026-12-15-editar-conteudo, 3.3 item 8)."""

from sqlalchemy import delete, select

from app.brands.models import Brand
from app.contents.models import Content, Scene
from app.jobs.models import Job
from tests.helpers import auth, fixture, token_for
from worker.loop import drain


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _rendered(client, session, token, name="short_scenes"):
    uid = client.post("/contents", json=fixture(name), headers=auth(token)).json()["uid"]
    c = _content(session, uid)
    drain(session, content_id=c.id)
    return uid, c


def _vig(session, c):
    session.expire_all()
    return [j for j in session.scalars(select(Job).where(Job.content_id == c.id))
            if j.superseded_by is None and j.status != "superseded"]


def test_redo_refaz_todas_as_cenas(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    old_ids = [j.id for j in session.scalars(select(Job).where(Job.content_id == c.id))]
    r = client.post(f"/contents/{uid}/redo", headers=auth(token))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["replanned"] is True and d["replanned_positions"] == [1, 2, 3]
    assert d["output_key"] is None and d["video_key"] is None and d["audio_key"] is None
    vig = _vig(session, c)
    assert len(vig) == 9 and all(j.status == "pending" for j in vig)
    session.expire_all()
    old = list(session.scalars(select(Job).where(Job.id.in_(old_ids))))
    assert all(j.status == "superseded" and j.superseded_by for j in old)
    assert drain(session, content_id=c.id) == 9
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_redo_com_aprovacao_zera_approved_at(client, session, token, cstorage):
    body = fixture("short_scenes")
    body["preview"] = "approve"
    uid = client.post("/contents", json=body, headers=auth(token)).json()["uid"]
    c = _content(session, uid)
    drain(session, content_id=c.id)
    assert client.post(f"/contents/{uid}/approve", headers=auth(token)).status_code == 200
    session.expire_all()
    assert all(s.approved_at for s in session.scalars(select(Scene).where(Scene.content_id == c.id)))
    d = client.post(f"/contents/{uid}/redo", headers=auth(token)).json()
    assert d["replanned_positions"] == [1, 2, 3]
    session.expire_all()
    assert all(s.approved_at is None for s in session.scalars(select(Scene).where(Scene.content_id == c.id)))


def test_redo_imagem(client, session, token, cstorage):
    uid, c = _rendered(client, session, token, "image_carousel")
    before = client.get(f"/contents/{uid}", headers=auth(token)).json()["output_key"]
    assert before
    n = len(_vig(session, c)) // 2  # imagem: prepare + render_image por cena
    d = client.post(f"/contents/{uid}/redo", headers=auth(token)).json()
    assert d["replanned_positions"] == list(range(1, n + 1)) and d["output_key"] is None
    assert drain(session, content_id=c.id) > 0
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_redo_job_running_409(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    j = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "render_video"))
    j.status = "running"
    session.flush()
    assert client.post(f"/contents/{uid}/redo", headers=auth(token)).status_code == 409
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_redo_outra_marca_404(client, session, token, cstorage):
    uid, _ = _rendered(client, session, token)
    other = Brand(slug="outra_so_neste_teste", name="Outra")
    session.add(other)
    session.flush()
    t2 = token_for(session, other, email="outro-redo@example.com")
    assert client.post(f"/contents/{uid}/redo", headers=auth(t2)).status_code == 404


def test_redo_scene_busy_vira_409_com_rollback(client, session, token, cstorage, monkeypatch):
    from app.contents import service
    monkeypatch.setattr(service, "_guard", lambda s, c, t: None)
    uid, c = _rendered(client, session, token)
    scene = session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == 1))
    j = session.scalar(select(Job).where(Job.scene_id == scene.id, Job.type == "render_video"))
    j.status = "running"
    session.flush()
    assert client.post(f"/contents/{uid}/redo", headers=auth(token)).status_code == 409
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_redo_sem_cenas_replaneja_thumb(client, session, token, cstorage):
    thumb = {"scenes": [{"background": {"visual": {"type": "color", "color": "#112233"}}}]}
    created = client.post("/contents", json={**fixture("short_scenes"), "thumbnail": thumb},
                          headers=auth(token)).json()
    uid, child_uid = created["uid"], created["thumbnail_uid"]
    c = _content(session, uid)
    child = _content(session, child_uid)
    drain(session, content_id=c.id)
    drain(session, content_id=child.id)
    session.execute(delete(Scene).where(Scene.content_id == c.id))
    session.flush()
    d = client.post(f"/contents/{uid}/redo", headers=auth(token)).json()
    assert d["replanned"] is True and d["replanned_positions"] == []
    session.expire_all()
    child_vig = [j for j in session.scalars(select(Job).where(Job.content_id == child.id))
                 if j.superseded_by is None and j.status != "superseded"]
    assert child_vig and all(j.status == "pending" for j in child_vig)
    assert any(j.status == "superseded" for j in session.scalars(select(Job).where(Job.content_id == child.id)))
