from sqlalchemy import select

from app.contents.models import Chapter, Content, Scene
from app.jobs.models import Job
from tests.helpers import auth, fixture


def _post(client, token, body):
    return client.post("/contents", json=body, headers=auth(token))


def test_sem_token(client, cstorage):
    assert client.post("/contents", json=fixture("short_scenes")).status_code == 401


def test_video_scenes(client, session, token, cstorage):
    r = _post(client, token, fixture("short_scenes"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "queued" and body["scenes"] == 3 and body["jobs"] == 2 * 3 + 3
    c = session.scalar(select(Content).where(Content.uid == body["uid"]))
    assert len(body["uid"]) == 26 and c.status == "queued"
    assert c.settings["output"] == {"ratio": "9:16", "quality": "medium"}
    assert c.settings["subtitle"]["font_size"] == 70  # request sobre brand
    assert c.settings["subtitle"]["highlight_color"] == "#D97757"  # herdado da marca default
    assert c.requested_by_user_id is not None
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    assert [s.position for s in scenes] == [1, 2, 3] and all(s.status == "pending" and s.request_hash for s in scenes)
    jobs = list(session.scalars(select(Job).where(Job.content_id == c.id)))
    assert all(j.status == "pending" for j in jobs)
    assert sorted({j.type for j in jobs}) == ["concat_video", "mux", "prepare", "render_audio", "render_video"]


def test_chapters_com_preview(client, session, token, cstorage):
    r = _post(client, token, fixture("chapters"))
    assert r.status_code == 201, r.text
    assert r.json()["jobs"] == 3 * 4 + 3  # prepare, preview, render_video por cena + 3
    c = session.scalar(select(Content).where(Content.uid == r.json()["uid"]))
    chs = list(session.scalars(select(Chapter).where(Chapter.content_id == c.id).order_by(Chapter.position)))
    assert [(x.position, x.title) for x in chs] == [(1, "Intro"), (2, "Desenvolvimento")]
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    assert [s.chapter_id for s in scenes] == [chs[0].id, chs[0].id, chs[1].id, chs[1].id]


def test_imagem(client, token, cstorage):
    r = _post(client, token, fixture("image_carousel"))
    assert r.status_code == 201, r.text
    assert r.json()["scenes"] == 3 and r.json()["jobs"] == 6


def test_16x9(client, token, cstorage):
    assert _post(client, token, fixture("placement_16x9")).status_code == 201


def test_invalidas_422(client, token, cstorage):
    for n in ("invalid_extra_field", "invalid_scenes_and_chapters", "invalid_asset_dotdot"):
        assert _post(client, token, fixture(n)).status_code == 422, n


def test_asset_inexistente_422_com_loc(client, session, token, cstorage):
    r = _post(client, token, fixture("invalid_asset_missing"))
    assert r.status_code == 422
    err = r.json()["detail"][0]
    assert err["loc"] == ["scenes", 2, "background", "visual", "source"] and err["msg"] == "asset not found"
    assert session.scalar(select(Content).where(Content.title == "Short de teste")) is None


def test_asset_pasta_vs_arquivo(client, token, cstorage):
    d = fixture("short_scenes")
    d["settings"]["background"]["audio"]["source"] = "assets/music/inspiration/nada.mp3"
    assert _post(client, token, d).status_code == 422
    d["settings"]["background"]["audio"] = {"type": "file", "source": "assets/music/inspiration"}
    assert _post(client, token, d).status_code == 422  # pasta onde se espera arquivo
