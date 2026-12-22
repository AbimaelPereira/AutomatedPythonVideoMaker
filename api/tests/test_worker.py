from sqlalchemy import select

from app.contents.models import Content, Scene
from app.jobs.models import Job
from app.jobs.plan import DEPENDENCIES, MAX_RETRIES, ready_jobs
from tests.helpers import auth, fixture
from worker.loop import drain


def _create(client, token, name="short_scenes"):
    return client.post("/contents", json=fixture(name), headers=auth(token)).json()["uid"]


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def test_dependencias_documentadas():
    assert set(DEPENDENCIES) == {"preview", "render_video", "render_transition", "render_image", "render_audio", "concat_video", "mux"}


def test_so_prepare_pronto_no_inicio(client, session, token, cstorage):
    c = _content(session, _create(client, token))
    assert {j.type for j in ready_jobs(session, content_id=c.id)} == {"prepare"}


def test_drain_ate_rendered(client, session, token, cstorage):
    uid = _create(client, token)
    c = _content(session, uid)
    assert drain(session, content_id=c.id) == 9
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert d["status"] == "rendered" and d["progress"] == {"done": 9, "total": 9}
    assert d["output_key"] == f"contents/{uid}/output.mp4"
    base = cstorage / "contents" / uid
    for rel in ["audio.m4a", "video.mp4", "output.mp4", "scenes/03/output.mp4"]:
        assert (base / rel).is_file(), rel
    assert not [p for p in base.rglob("*.json") if "_cache" not in p.parts]  # sem JSON intermediário (cache em _cache/ é interno)
    assert (base / "audio.m4a").read_bytes().startswith(b"FAKE render_audio")
    session.refresh(c)
    assert c.status == "rendered" and c.video_key and c.audio_key
    s1 = session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == 1))
    assert s1.resolved["scene"]["duration_ms"] > 0
    assert s1.resolved["settings"]["subtitle"]["font_size"] == 70 and s1.status == "rendered"


def test_ordem_respeita_dependencias(client, session, token, cstorage):
    c = _content(session, _create(client, token, "chapters"))
    drain(session, content_id=c.id)
    jobs = list(session.scalars(select(Job).where(Job.content_id == c.id)))
    by = lambda t: [j for j in jobs if j.type == t]  # noqa: E731
    last_prepare = max(j.finished_at for j in by("prepare"))
    assert min(j.started_at for j in by("render_audio")) >= last_prepare
    for j in by("render_video") + by("preview"):
        p = next(x for x in by("prepare") if x.scene_id == j.scene_id)
        assert j.started_at >= p.finished_at
    concat, audio, mux = by("concat_video")[0], by("render_audio")[0], by("mux")[0]
    assert concat.started_at >= max(j.finished_at for j in by("render_video"))
    assert mux.started_at >= max(concat.finished_at, audio.finished_at)
    assert c.status == "rendered"


def test_imagem(client, session, token, cstorage):
    uid = _create(client, token, "image_carousel")
    c = _content(session, uid)
    assert drain(session, content_id=c.id) == 6
    session.refresh(c)
    assert c.status == "rendered" and c.output_key == f"contents/{uid}/scenes/01/output.png"
    assert (cstorage / "contents" / uid / "scenes/03/output.png").is_file()


def test_falha_render_video_cena_2(client, session, token, cstorage, monkeypatch):
    from worker import executors

    uid = _create(client, token)
    c = _content(session, uid)
    original = executors.EXECUTORS["render_video"]

    def boom(session_, job, content, scene, storage):
        if scene.position == 2:
            raise RuntimeError("falha simulada")
        original(session_, job, content, scene, storage)

    monkeypatch.setitem(executors.EXECUTORS, "render_video", boom)
    drain(session, content_id=c.id)
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert d["status"] == "failed" and "falha simulada" in d["error"]
    status = {s["step"]: s["status"] for s in d["steps"]}
    assert status["render_video"] == "failed" and status["concat_video"] == "pending" and status["mux"] == "pending"
    failed = session.scalar(select(Job).where(Job.content_id == c.id, Job.status == "failed"))
    assert failed.attempts == MAX_RETRIES + 1  # retry automático antes de falhar
    sc2 = next(s for s in d["scenes"] if s["position"] == 2)
    assert sc2["status"] == "failed" and sc2["render_video"] == "failed"


def test_falha_por_env(client, session, token, cstorage, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL_JOB_TYPES", "render_audio")
    c = _content(session, _create(client, token))
    drain(session, content_id=c.id)
    session.refresh(c)
    assert c.status == "failed"
    assert {j.status for j in session.scalars(select(Job).where(Job.content_id == c.id, Job.type == "mux"))} == {"pending"}


def test_prepare_so_apos_cenas_anteriores(client, session, token, cstorage):
    c = _content(session, _create(client, token))
    pos = dict(session.execute(select(Scene.id, Scene.position).where(Scene.content_id == c.id)).all())
    ready = ready_jobs(session, content_id=c.id)
    assert [pos[j.scene_id] for j in ready] == [min(pos.values())]
