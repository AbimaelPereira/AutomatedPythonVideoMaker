"""Thumb filha de vídeo: pedido, referência `type=parent` e execução (contrato 2026-12-03, 3.2-3.4)."""

import copy
import subprocess

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.brands.models import Brand
from app.contents import service
from app.contents.models import Content, Scene
from app.contents.schemas import ContentRequest
from app.core.auth import Principal
from app.jobs.models import Job
from app.jobs.plan import ready_jobs
from tests.helpers import auth, default_brand, token_for
from worker.loop import drain, run_one

FONT = "assets/fonts/Inter/Inter-700.ttf"


def parent_ref(scene=1, asset="background", **kw):
    return {"type": "parent", "scene": scene, "asset": asset, **kw}


def video_body(**extra):
    return {
        "title": "Vídeo pai", "type": "video", "preview": "none", "output": {"ratio": "16:9", "quality": "low"},
        "scenes": [
            {"duration": 2, "background": {"visual": {"type": "image", "source": "assets/images/1.png"}},
             "visual_elements": [{"type": "text_box", "text": "a", "font": FONT},
                                 {"type": "image", "source": "assets/images/2.png"}]},
            {"duration": 2, "background": {"visual": {"type": "directory", "source": "assets/images/eleicoes"}},
             "visual_elements": [{"type": "ai", "prompt": "clipe", "content_type": "video"}]},
        ],
        **extra,
    }


def thumb_scene(**extra):
    return {"background": {"visual": parent_ref()},
            "visual_elements": [parent_ref(asset="element", index=1, placement={"width": "40%"}),
                                {"type": "text_box", "text": "THUMB", "font": FONT}], **extra}


def thumb_body(parent_uid, scene=None, **extra):
    return {"title": "t", "type": "image", "parent_uid": parent_uid, "output": {"ratio": "16:9", "quality": "low"},
            "scenes": [scene or thumb_scene()], **extra}


def post(client, token, body, status=201):
    r = client.post("/contents", json=body, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def scene(session, c, position=1):
    return session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == position))


def prepare_job(session, c):
    return session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare",
                                            Job.superseded_by.is_(None)).order_by(Job.id))


def test_thumbnail_no_post_cria_filho(client, session, token, cstorage):
    d = post(client, token, video_body(thumbnail={"scenes": [thumb_scene()]}))
    parent, child = content(session, d["uid"]), content(session, d["thumbnail_uid"])
    assert child.parent_id == parent.id and child.type == "image" and child.title == "Vídeo pai (thumb)"
    assert child.settings["output"] == parent.settings["output"] and child.request["parent_uid"] == parent.uid
    got = client.get(f"/contents/{parent.uid}", headers=auth(token)).json()
    assert got["children"] == [child.uid] and got["parent_uid"] is None and got["publications"] == []
    assert client.get(f"/contents/{child.uid}", headers=auth(token)).json()["parent_uid"] == parent.uid


def test_varios_filhos_e_apagar_pai_apaga_filhos(client, session, token, cstorage):
    uid = post(client, token, video_body())["uid"]
    kids = [post(client, token, thumb_body(uid))["uid"] for _ in range(2)]
    assert client.get(f"/contents/{uid}", headers=auth(token)).json()["children"] == kids
    session.execute(delete(Content).where(Content.uid == uid))
    session.commit()
    assert session.scalars(select(Content.id).where(Content.uid.in_(kids))).all() == []


@pytest.mark.parametrize("scene_", [
    thumb_scene(background={"visual": parent_ref(scene=9)}),
    {"visual_elements": [parent_ref(asset="element", index=0)]},          # text_box
    {"visual_elements": [parent_ref(asset="element", index=7)]},          # index inexistente
    {"visual_elements": [parent_ref(asset="element")]},                   # sem index
    {"visual_elements": [parent_ref(asset="background", index=0)]},       # index sobrando
    {"visual_elements": [{**parent_ref(), "motion": {"type": "zoom_in"}}]},
    {"visual_elements": [{**parent_ref(), "animation": "fade_in"}]},
])
def test_referencia_invalida_422(client, session, token, cstorage, scene_):
    uid = post(client, token, video_body())["uid"]
    post(client, token, thumb_body(uid, scene_), 422)
    body = video_body(thumbnail={"scenes": [scene_]})
    post(client, token, body, 422)


def test_fundo_color_do_pai_422(client, session, token, cstorage):
    body = video_body()
    body["scenes"][0]["background"] = {"visual": {"type": "color", "color": "#000000"}}
    uid = post(client, token, body)["uid"]
    post(client, token, thumb_body(uid), 422)


def test_regras_de_parentesco_422(client, session, token, cstorage):
    uid = post(client, token, video_body())["uid"]
    two = thumb_body(uid)
    two["scenes"] = [thumb_scene(), thumb_scene()]
    post(client, token, two, 422)
    post(client, token, video_body(thumbnail={"scenes": [thumb_scene(), thumb_scene()]}), 422)
    post(client, token, thumb_body("NAOEXISTE"), 422)
    child = post(client, token, thumb_body(uid))["uid"]
    post(client, token, thumb_body(child), 422)  # pai não é vídeo
    post(client, token, video_body(parent_uid=uid), 422)
    post(client, token, {"title": "x", "type": "image", "scenes": [thumb_scene()]}, 422)  # ref sem pai
    video = video_body()
    video["scenes"][0]["visual_elements"].append(parent_ref())
    post(client, token, video, 422)
    # imagem comum com N cenas continua valendo
    post(client, token, {"title": "c", "type": "image", "scenes": [{}, {}, {}]})


def test_pai_de_outra_marca_422(client, session, token, cstorage):
    uid = post(client, token, video_body())["uid"]
    real = default_brand(session)
    token_for(session, email="outra-marca@example.com")
    other = Principal(user=None, brand=Brand(id=real.id + 999_999, slug="default", name="x", defaults={}), token_id=0)
    with pytest.raises(HTTPException) as e:
        service.create_content(session, other, ContentRequest.model_validate(thumb_body(uid)))
    assert e.value.status_code == 422 and "parent_uid" in e.value.detail


def test_thumb_espera_o_pai_sem_contar_tentativa(client, session, token, cstorage):
    d = post(client, token, video_body(thumbnail={"scenes": [thumb_scene()]}))
    parent, child = content(session, d["uid"]), content(session, d["thumbnail_uid"])
    assert ready_jobs(session, content_id=child.id) == []
    assert drain(session, content_id=child.id) == 0
    session.refresh(child)
    assert child.status == "queued" and prepare_job(session, child).attempts == 0
    drain(session, content_id=parent.id)
    assert drain(session, content_id=child.id) == 2
    session.refresh(child)
    assert child.status == "rendered"


def test_corrida_pai_refeito_volta_a_pending(client, session, token, cstorage, monkeypatch):
    from app.contents import parent_ref as module

    d = post(client, token, video_body(thumbnail={"scenes": [thumb_scene()]}))
    child = content(session, d["thumbnail_uid"])
    monkeypatch.setattr(module, "is_ready", lambda *a: True)  # o pai perdeu o resolved depois do claim
    assert run_one(session, content_id=child.id)
    job = prepare_job(session, child)
    assert job.status == "pending" and job.attempts == 0 and job.error is None


def test_resolved_da_thumb_e_refazer(client, session, token, cstorage):
    d = post(client, token, video_body(thumbnail={"scenes": [thumb_scene()]}))
    parent, child = content(session, d["uid"]), content(session, d["thumbnail_uid"])
    drain(session, content_id=parent.id)
    drain(session, content_id=child.id)
    s = scene(session, child)
    r = s.resolved
    assert r["settings"]["background"]["visual"]["type"] == "image"
    assert r["settings"]["background"]["visual"]["key"] == "assets/images/1.png"
    el = r["scene"]["visual_elements"][0]
    assert el["type"] == "image" and el["key"] == "assets/images/2.png" and el["placement"]["width"] == "40%"
    assert s.request["visual_elements"][0]["type"] == "parent"  # o pedido guarda a referência
    before = copy.deepcopy(r)

    # refazer o pai não refaz a thumb
    new = {"duration": 2, "background": {"visual": {"type": "image", "source": "assets/images/2.png"}},
           "visual_elements": video_body()["scenes"][0]["visual_elements"]}
    assert client.put(f"/contents/{parent.uid}/scenes/1", json={"request": new}, headers=auth(token)).status_code == 200
    drain(session, content_id=parent.id)
    session.refresh(s)
    session.refresh(child)
    assert s.resolved == before and child.status == "rendered"
    # refazer a thumb usa os arquivos atuais do pai
    assert client.put(f"/contents/{child.uid}/scenes/1", json={"force": True}, headers=auth(token)).status_code == 200
    drain(session, content_id=child.id)
    session.refresh(s)
    assert s.resolved["settings"]["background"]["visual"]["key"] == "assets/images/2.png"
    bad = {"visual_elements": [parent_ref(asset="element", index=0)]}
    assert client.put(f"/contents/{child.uid}/scenes/1", json={"request": bad}, headers=auth(token)).status_code == 422
    ref = {"visual_elements": [parent_ref()]}
    assert client.put(f"/contents/{parent.uid}/scenes/1", json={"request": ref}, headers=auth(token)).status_code == 422


def test_video_vira_quadro_e_directory_usa_o_mesmo_arquivo(client, session, token, cstorage):
    sc = {"background": {"visual": parent_ref(scene=2)},
          "visual_elements": [parent_ref(scene=2, asset="element", index=0, at=0.5)]}
    d = post(client, token, video_body(thumbnail={"scenes": [sc]}))
    parent, child = content(session, d["uid"]), content(session, d["thumbnail_uid"])
    drain(session, content_id=parent.id)
    p2 = scene(session, parent, 2).resolved
    clip = p2["scene"]["visual_elements"][0]["key"]
    # o stub de vídeo IA não é um mp4: troca por um real para extrair o quadro
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x36:rate=10:duration=1",
                    "-pix_fmt", "yuv420p", str(cstorage / clip)], check=True)
    drain(session, content_id=child.id)
    session.refresh(child)
    assert child.status == "rendered", child.error
    r = scene(session, child).resolved
    assert r["settings"]["background"]["visual"]["key"] == p2["settings"]["background"]["visual"]["segments"][0]["key"]
    frame = r["scene"]["visual_elements"][0]
    assert frame["key"] == f"contents/{child.uid}/thumb_frames/el_00.png" and frame["type"] == "image"
    assert (frame["width"], frame["height"]) == (64, 36)
    assert (cstorage / frame["key"]).read_bytes()[:4] == b"\x89PNG"
