from sqlalchemy import select

from app.contents.models import Content, Scene
from app.jobs.models import Job
from tests.helpers import auth, fixture
from worker.loop import drain, run_one


def _create(client, token, preview=None, name="short_scenes"):
    d = fixture(name)
    if preview is None:
        d.pop("preview", None)
    else:
        d["preview"] = preview
    r = client.post("/contents", json=d, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()["uid"]


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _get(client, token, uid):
    return client.get(f"/contents/{uid}", headers=auth(token)).json()


def _types(session, c):
    return {j.type for j in session.scalars(select(Job).where(Job.content_id == c.id))}


def _render_jobs(session, c):
    q = select(Job).where(Job.content_id == c.id, Job.superseded_by.is_(None), Job.type == "render_video")
    return {j.scene_id: j.id for j in session.scalars(q)}


def _to_awaiting(client, session, token):
    uid = _create(client, token, "approve")
    c = _content(session, uid)
    drain(session, content_id=c.id)
    return uid, c


def test_padrao_auto_e_bool_422(client, session, token, cstorage):
    uid = _create(client, token)
    assert _content(session, uid).preview_mode == "auto"
    assert _get(client, token, uid)["preview_mode"] == "auto"
    for bad in (True, False):
        d = fixture("short_scenes")
        d["preview"] = bad
        assert client.post("/contents", json=d, headers=auth(token)).status_code == 422


def test_image_com_preview_422(client, session, token, cstorage):
    d = fixture("image_carousel")
    d["preview"] = "auto"
    assert client.post("/contents", json=d, headers=auth(token)).status_code == 422
    d.pop("preview")
    uid = client.post("/contents", json=d, headers=auth(token)).json()["uid"]
    assert _content(session, uid).preview_mode == "none"


def test_none_sem_preview_ate_mux(client, session, token, cstorage):
    uid = _create(client, token, "none")
    c = _content(session, uid)
    assert "preview" not in _types(session, c)
    drain(session, content_id=c.id)
    assert _get(client, token, uid)["status"] == "rendered"


def test_auto_sem_intervencao(client, session, token, cstorage):
    uid = _create(client, token, "auto")
    c = _content(session, uid)
    assert "preview" in _types(session, c)
    drain(session, content_id=c.id)
    assert _get(client, token, uid)["status"] == "rendered"


def test_approve_para_apos_previews(client, session, token, cstorage):
    uid, c = _to_awaiting(client, session, token)
    d = _get(client, token, uid)
    assert d["status"] == "awaiting_approval" and d["preview_mode"] == "approve"
    assert all(s["status"] == "awaiting_approval" and s["approved_at"] is None for s in d["scenes"])
    jobs = list(session.scalars(select(Job).where(Job.content_id == c.id, Job.type == "render_video")))
    assert jobs and all(j.status == "pending" for j in jobs)


def test_approve_antes_do_preview_409(client, session, token, cstorage):
    uid = _create(client, token, "approve")
    c = _content(session, uid)
    run_one(session, content_id=c.id)  # só 1 prepare
    r = client.post(f"/contents/{uid}/approve", headers=auth(token))
    assert r.status_code == 409 and "Preview ainda não pronto" in r.json()["detail"]
    assert all(s.approved_at is None for s in session.scalars(select(Scene).where(Scene.content_id == c.id)))


def test_approve_conclui(client, session, token, cstorage):
    uid, c = _to_awaiting(client, session, token)
    r = client.post(f"/contents/{uid}/approve", headers=auth(token))
    assert r.status_code == 200, r.text
    assert all(s["approved_at"] for s in r.json()["scenes"])
    drain(session, content_id=c.id)
    assert _get(client, token, uid)["status"] == "rendered"


def test_approve_em_auto_e_none_409(client, session, token, cstorage):
    for mode in ("auto", "none"):
        uid = _create(client, token, mode)
        r = client.post(f"/contents/{uid}/approve", headers=auth(token))
        assert r.status_code == 409 and "não usa aprovação" in r.json()["detail"]


def test_segundo_approve_409(client, session, token, cstorage):
    uid, _ = _to_awaiting(client, session, token)
    assert client.post(f"/contents/{uid}/approve", headers=auth(token)).status_code == 200
    r = client.post(f"/contents/{uid}/approve", headers=auth(token))
    assert r.status_code == 409 and r.json()["detail"] == "Nada a aprovar"


def test_approve_inexistente_404(client, token):
    assert client.post("/contents/NAOEXISTE/approve", headers=auth(token)).status_code == 404


def test_redo_cena_zera_so_a_dela(client, session, token, cstorage):
    uid, c = _to_awaiting(client, session, token)
    client.post(f"/contents/{uid}/approve", headers=auth(token))
    drain(session, content_id=c.id)
    before = _render_jobs(session, c)
    r = client.put(f"/contents/{uid}/scenes/2", json={"force": True}, headers=auth(token))
    assert r.status_code == 200, r.text
    ap = {s["position"]: s["approved_at"] for s in r.json()["scenes"]}
    assert ap[2] is None and ap[1] and ap[3]
    drain(session, content_id=c.id)
    d = _get(client, token, uid)
    assert d["status"] == "awaiting_approval"
    st = {s["position"]: s["status"] for s in d["scenes"]}
    assert st == {1: "rendered", 2: "awaiting_approval", 3: "rendered"}
    assert client.post(f"/contents/{uid}/approve", headers=auth(token)).status_code == 200
    drain(session, content_id=c.id)
    assert _get(client, token, uid)["status"] == "rendered"
    after = _render_jobs(session, c)
    assert [sid for sid in after if after[sid] != before[sid]] != [] and len(
        [sid for sid in after if after[sid] != before[sid]]
    ) == 1
