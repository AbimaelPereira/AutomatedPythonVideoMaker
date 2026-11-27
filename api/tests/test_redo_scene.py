from sqlalchemy import select

from app.contents.models import Content, Scene
from app.jobs.models import Job
from tests.helpers import auth, fixture
from worker.loop import drain


def _rendered(client, session, token):
    uid = client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    drain(session, content_id=c.id)
    return uid, c


def _new_request():
    return {"narration": "Texto novo.", "visual_elements": [{"type": "text_box", "text": "Texto novo."}]}


def test_refaz_so_o_necessario(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    r = client.put(f"/contents/{uid}/scenes/2", json={"request": _new_request()}, headers=auth(token))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["replanned"] is True and d["status"] == "queued" or d["status"] == "prepared" or d["status"] == "preparing"
    assert d["output_key"] is None and d["video_key"] is None and d["audio_key"] is None
    session.expire_all()
    jobs = list(session.scalars(select(Job).where(Job.content_id == c.id)))
    vig = [j for j in jobs if j.superseded_by is None and j.status != "superseded"]
    assert len(vig) == 9  # sem duplicar o plano
    pend = {(j.type, j.scene_id is not None) for j in vig if j.status == "pending"}
    assert len(pend) == 5 and sum(j.status == "pending" for j in vig) == 5
    assert sum(j.status == "done" for j in vig) == 4
    old = [j for j in jobs if j.status == "superseded"]
    assert len(old) == 5 and all(j.superseded_by for j in old)
    assert {j.id for j in vig if j.status == "pending"} == {j.superseded_by for j in old}
    s2 = session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == 2))
    assert s2.resolved is None and s2.output_key is None and s2.request["narration"] == "Texto novo."

    assert drain(session, content_id=c.id) == 5
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert d["status"] == "rendered" and d["output_key"] and d["progress"] == {"done": 9, "total": 9}


def test_mesmo_request_sem_force(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    r = client.put(f"/contents/{uid}/scenes/1", json={"request": fixture("short_scenes")["scenes"][0]}, headers=auth(token))
    assert r.status_code == 200 and r.json()["replanned"] is False and r.json()["status"] == "rendered"
    r = client.put(f"/contents/{uid}/scenes/1", json={}, headers=auth(token))
    assert r.json()["replanned"] is False
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_force_refaz_com_mesmo_pedido(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    r = client.put(f"/contents/{uid}/scenes/1", json={"force": True}, headers=auth(token))
    assert r.json()["replanned"] is True
    assert drain(session, content_id=c.id) == 5
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["status"] == "rendered"


def test_running_409(client, session, token, cstorage):
    uid, c = _rendered(client, session, token)
    j = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "mux"))
    j.status = "running"
    session.flush()
    r = client.put(f"/contents/{uid}/scenes/1", json={"force": True}, headers=auth(token))
    assert r.status_code == 409
    session.expire_all()
    assert not list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "superseded")))


def test_cena_inexistente_404(client, session, token, cstorage):
    uid, _ = _rendered(client, session, token)
    assert client.put(f"/contents/{uid}/scenes/99", json={"force": True}, headers=auth(token)).status_code == 404


def test_asset_inexistente_422(client, session, token, cstorage):
    uid, _ = _rendered(client, session, token)
    body = {"request": {"background": {"visual": {"type": "image", "source": "assets/images/nao_existe.png"}}}}
    assert client.put(f"/contents/{uid}/scenes/1", json=body, headers=auth(token)).status_code == 422


def test_redo_imagem_cena2_mantem_output(client, session, token, cstorage):
    uid = client.post("/contents", json=fixture("image_carousel"), headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    drain(session, content_id=c.id)
    before = client.get(f"/contents/{uid}", headers=auth(token)).json()["output_key"]
    assert before
    r = client.put(f"/contents/{uid}/scenes/2", json={"force": True}, headers=auth(token))
    assert r.status_code == 200, r.text
    drain(session, content_id=c.id)
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert d["status"] == "rendered" and d["output_key"] == before
