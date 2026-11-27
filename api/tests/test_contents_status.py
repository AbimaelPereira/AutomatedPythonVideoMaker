from app.brands.models import Brand
from app.contents.status import content_status, scene_status, step_status
from app.jobs.models import Job
from tests.helpers import auth, fixture, token_for


def _create(client, token, name="short_scenes"):
    return client.post("/contents", json=fixture(name), headers=auth(token)).json()["uid"]


def test_get_logo_apos_post(client, token, cstorage):
    uid = _create(client, token)
    r = client.get(f"/contents/{uid}", headers=auth(token))
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "queued" and d["type"] == "video" and d["title"] == "Short de teste"
    assert d["progress"] == {"done": 0, "total": 9}
    assert [s["step"] for s in d["steps"]] == ["prepare", "render_video", "render_audio", "concat_video", "mux"]
    assert all(s["status"] == "pending" and s["done"] == 0 for s in d["steps"])
    assert [s["position"] for s in d["scenes"]] == [1, 2, 3]
    assert d["scenes"][0]["prepare"] == "pending" and d["scenes"][0]["render_video"] == "pending"
    assert d["scenes"][0]["chapter"] is None and d["output_key"] is None


def test_steps_com_preview_e_capitulo(client, token, cstorage):
    uid = _create(client, token, "chapters")
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert [s["step"] for s in d["steps"]][:3] == ["prepare", "preview", "render_video"]
    assert [s["chapter"] for s in d["scenes"]] == [1, 1, 2, 2]


def test_imagem_steps(client, token, cstorage):
    uid = _create(client, token, "image_carousel")
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert [s["step"] for s in d["steps"]] == ["prepare", "render_image"]


def test_outra_marca_404(client, session, token, cstorage):
    uid = _create(client, token)
    other = Brand(slug="outra_so_neste_teste", name="Outra")  # desfeita no rollback
    session.add(other)
    session.flush()
    t2 = token_for(session, other, email="outro@example.com")
    assert client.get(f"/contents/{uid}", headers=auth(t2)).status_code == 404
    assert client.put(f"/contents/{uid}/scenes/1", json={}, headers=auth(t2)).status_code == 404


def test_uid_inexistente(client, token):
    assert client.get("/contents/NAOEXISTE", headers=auth(token)).status_code == 404


def _j(type_, status, scene_id=None):
    return Job(type=type_, status=status, scene_id=scene_id)


def test_step_status():
    assert step_status([_j("x", "pending"), _j("x", "pending")]) == "pending"
    assert step_status([_j("x", "done"), _j("x", "pending")]) == "running"
    assert step_status([_j("x", "running"), _j("x", "pending")]) == "running"
    assert step_status([_j("x", "done"), _j("x", "done")]) == "done"
    assert step_status([_j("x", "done"), _j("x", "failed")]) == "failed"


def test_content_status():
    p = lambda s: _j("prepare", s)  # noqa: E731
    r = lambda s: _j("render_video", s)  # noqa: E731
    assert content_status([p("pending"), r("pending")]) == "queued"
    assert content_status([p("running"), r("pending")]) == "preparing"
    assert content_status([p("done"), r("pending")]) == "prepared"
    assert content_status([p("done"), r("running")]) == "rendering"
    assert content_status([p("done"), r("done")]) == "rendered"
    assert content_status([p("done"), r("failed")]) == "failed"


def test_scene_status():
    assert scene_status([_j("prepare", "pending"), _j("render_video", "pending")]) == "pending"
    assert scene_status([_j("prepare", "running")]) == "preparing"
    assert scene_status([_j("prepare", "done"), _j("render_video", "pending")]) == "prepared"
    assert scene_status([_j("prepare", "done"), _j("preview", "done"), _j("render_video", "pending")]) == "previewed"
    assert scene_status([_j("prepare", "done"), _j("render_video", "running")]) == "rendering"
    assert scene_status([_j("prepare", "done"), _j("render_video", "done")]) == "rendered"
    assert scene_status([_j("prepare", "done"), _j("render_video", "failed")]) == "failed"
