"""Publicações YouTube/Instagram com fakes (`FAKE_PUBLISHERS=1`): estados, worker, regras e clientes."""

import base64
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from ulid import ULID

from app.contents.models import Content, Scene
from app.core import crypto, fakes
from app.core.config import settings
from app.core.external import AuthRevoked, ExternalError
from app.core.google import HttpYouTube, SessionExpired
from app.core.meta import HttpInstagram
from app.core.publisher_client import HttpPublisher
from app.publications import accounts, service, state
from app.publications.models import MODELS, InstagramAccount, YoutubeAccount
from tests.helpers import auth, default_brand
from worker import publish_instagram
from worker.loop import drain
from worker.publications import tick


@pytest.fixture(autouse=True)
def _fakes():
    assert settings.FAKE_PUBLISHERS
    fakes.reset()
    publish_instagram.reset_throttles()


@pytest.fixture
def accs(session):
    """Só as contas do teste ficam ativas na marca `default` (tudo desfeito no rollback)."""
    brand = default_brand(session)
    for m in (YoutubeAccount, InstagramAccount):
        session.execute(update(m).values(is_active=False))
    # publicações pré-existentes no banco de dev não entram nas voltas do teste
    for m in MODELS.values():
        session.execute(update(m).values(status="canceled"))
    session.execute(update(MODELS["instagram"]).values(remote_id=None))
    later = state.utcnow() + timedelta(days=50)
    yt = YoutubeAccount(brand_id=brand.id, channel_id=f"UC{ULID()}", access_token=crypto.encrypt("a"),
                        refresh_token=crypto.encrypt("r"), token_expires_at=later, default_privacy="unlisted")
    ig = InstagramAccount(brand_id=brand.id, ig_user_id=str(int.from_bytes(os.urandom(7))),
                          access_token=crypto.encrypt("IGQ"), token_expires_at=later,
                          token_refreshed_at=state.utcnow(), publisher_synced_at=state.utcnow() + timedelta(seconds=1))
    session.add_all([yt, ig])
    session.commit()
    return {"youtube": yt, "instagram": ig}


def iso(delta: timedelta) -> str:
    return (datetime.now(UTC) + delta).isoformat()


def video(publish=None, **extra):
    body = {"title": "Pub", "type": "video", "preview": "none", "output": {"ratio": "9:16", "quality": "low"},
            "scenes": [{"duration": 2}], **extra}
    return {**body, "publish": publish} if publish is not None else body


def image(n, publish=None):
    body = {"title": "Img", "type": "image", "scenes": [{} for _ in range(n)]}
    return {**body, "publish": publish} if publish is not None else body


THUMB = {"scenes": [{"background": {"visual": {"type": "color", "color": "#112233"}}}]}


def post(client, token, body, status=201):
    r = client.post("/contents", json=body, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def png(path, size="64x36", noise=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    src = f"color=c=red:size={size}"
    if noise:
        src = f"nullsrc=size={size},format=rgb24,geq=r='random(1)*255':g='random(2)*255':b='random(3)*255'"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src, "-frames:v", "1", "-update", "1",
                    str(path)], check=True)


def render(session, cstorage, uid, noise=False):
    """Roda os jobs; imagens ganham um PNG de verdade no lugar do marcador."""
    c = content(session, uid)
    drain(session, content_id=c.id)
    session.refresh(c)
    assert c.status == "rendered", c.error
    if c.type == "image":
        for s in session.scalars(select(Scene).where(Scene.content_id == c.id)):
            png(cstorage / s.output_key, "1400x1400" if noise else "64x64", noise)
    return c


def pubs(client, token, uid):
    return client.get(f"/contents/{uid}/publications", headers=auth(token)).json()


def one(client, token, uid, network="youtube"):
    return pubs(client, token, uid)[network][0]


def release(client, token, uid, status=200, body=None):
    r = client.post(f"/contents/{uid}/release", json=body, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def run(session, cstorage, uid):
    c = content(session, uid)
    return tick(session, content_id=c.id)


def row(session, pub_uid, network="youtube"):
    m = MODELS[network]
    return session.scalar(select(m).where(m.uid == pub_uid).execution_options(populate_existing=True))


def due(session, pub_uid, network="youtube"):
    row(session, pub_uid, network).next_attempt_at = None
    session.commit()


# ---------- regras ----------


@pytest.mark.parametrize("body", [
    image(1, {"instagram": {"media_type": "reels"}}),
    image(1, {"instagram": {"media_type": "carousel"}}),
    image(11, {"instagram": {"media_type": "carousel"}}),
    image(2, {"instagram": {"media_type": "image"}}),
    image(2, {"instagram": {"media_type": "story"}}),
    image(1, {"youtube": {}}),
    video({"instagram": {"media_type": "carousel"}}),
    video({"youtube": {"thumbnail": "auto"}}),
    video({"youtube": {"account_id": 999999999}}),
    video({"youtube": {"scheduled_at": "2030-01-01T10:00:00"}}),
    video({"youtube": {"scheduled_at": "2030-01-01T10:00:00Z"}}),  # conta unlisted: publishAt tornaria público
    video({}),
])
def test_regras_422(client, session, token, cstorage, accs, body):
    post(client, token, body, 422)


def test_conta_omitida_e_de_outra_marca(client, session, token, cstorage, accs):
    brand = default_brand(session)
    with pytest.raises(HTTPException) as e:  # outra marca (id inexistente, sem criar marca)
        service.pick_account(session, brand.id + 999_999, "youtube", accs["youtube"].id)
    assert e.value.status_code == 422
    session.add(YoutubeAccount(brand_id=brand.id, channel_id=f"UC{ULID()}", default_privacy="public"))
    session.commit()
    post(client, token, video({"youtube": {}}), 422)  # 2 contas ativas
    post(client, token, video({"youtube": {"account_id": accs["youtube"].id}}))
    session.execute(update(InstagramAccount).values(is_active=False))
    session.commit()
    post(client, token, video({"instagram": {"media_type": "reels"}}), 422)  # nenhuma


# ---------- estados ----------


def test_fluxo_aprovacao_e_youtube_publicado(client, session, token, cstorage, accs):
    d = post(client, token, video({"youtube": {"tags": ["a"], "playlist_id": "PL1", "language": "pt"}},
                                  thumbnail=THUMB))
    uid = d["uid"]
    p = one(client, token, uid)
    assert p["status"] == "waiting_content" and p["title"] == "Pub" and p["privacy"] == "unlisted"
    assert p["approval"] == "required"
    assert p["thumbnail_uid"] == d["thumbnail_uid"] and p["account_id"] == accs["youtube"].id
    release(client, token, uid, 409)
    render(session, cstorage, uid)
    assert one(client, token, uid)["status"] == "waiting_content"  # falta a thumb
    render(session, cstorage, d["thumbnail_uid"], noise=True)
    p = one(client, token, uid)
    assert p["status"] == "awaiting_approval" and p["approved_at"] is None
    assert not run(session, cstorage, uid)
    out = release(client, token, uid)["youtube"][0]
    assert out["status"] == "queued" and out["approved_at"].endswith("Z")
    thumb = content(session, d["thumbnail_uid"])
    assert (cstorage / thumb.output_key).stat().st_size > 2 * 1024 * 1024
    assert run(session, cstorage, uid)
    p = one(client, token, uid)
    assert p["status"] == "published", p["error"]
    assert p["external_id"] == "vid001" and p["external_url"] == "https://youtu.be/vid001" and p["published_at"]
    v = fakes.youtube.videos["vid001"]
    assert v["metadata"]["status"]["privacyStatus"] == "unlisted" and "publishAt" not in v["metadata"]["status"]
    assert v["data"] == (cstorage / content(session, uid).output_key).read_bytes()
    jpeg = fakes.youtube.thumbnails["vid001"]
    assert jpeg[:3] == b"\xff\xd8\xff" and len(jpeg) <= 2_000_000  # recomprimida
    assert fakes.youtube.playlists["PL1"] == ["vid001"]
    got = client.get(f"/contents/{uid}", headers=auth(token)).json()
    assert got["publications"] == [{"network": "youtube", "uid": p["uid"], "status": "published"}]
    # depois de enviado: nem altera nem cancela
    base = f"/contents/{uid}/publications/youtube/{p['uid']}"
    assert client.patch(base, json={"title": "novo"}, headers=auth(token)).status_code == 409
    assert client.post(f"{base}/cancel", headers=auth(token)).status_code == 409


def test_auto_com_data_futura_sobe_private_com_publish_at(client, session, token, cstorage, accs):
    spec = {"scheduled_at": iso(timedelta(days=3)), "privacy": "public"}
    uid = post(client, token, video({"approval": "auto", "youtube": spec}))["uid"]
    p = one(client, token, uid)
    assert p["approval"] == "auto" and p["status"] == "waiting_content" and p["approved_at"] is None
    render(session, cstorage, uid)
    p = one(client, token, uid)
    assert p["status"] == "queued" and p["approved_at"]
    run(session, cstorage, uid)
    p = one(client, token, uid)
    assert p["status"] == "scheduled" and p["published_at"] is None
    st = fakes.youtube.videos[p["external_id"]]["metadata"]["status"]
    assert st["privacyStatus"] == "private" and st["publishAt"].endswith("Z")
    run(session, cstorage, uid)
    assert not fakes.youtube.named("get_video")  # antes do publishAt não consulta
    r = row(session, p["uid"])
    r.scheduled_at = state.utcnow() - timedelta(minutes=1)
    session.commit()
    run(session, cstorage, uid)
    assert one(client, token, uid)["status"] == "scheduled"  # ainda private no YouTube
    fakes.youtube.videos[p["external_id"]]["status"]["privacyStatus"] = "public"
    row(session, p["uid"]).last_synced_at = None
    session.commit()
    run(session, cstorage, uid)
    p = one(client, token, uid)
    assert p["status"] == "published" and p["published_at"]


@pytest.mark.parametrize("approval,before,after", [("required", "queued", "awaiting_approval"),
                                                   ("auto", "queued", "queued")])
def test_rerender_volta_a_waiting_content(client, session, token, cstorage, accs, approval, before, after):
    uid = post(client, token, video({"approval": approval, "youtube": {}}))["uid"]
    render(session, cstorage, uid)
    if approval == "required":
        release(client, token, uid)
    assert one(client, token, uid)["status"] == before
    assert client.put(f"/contents/{uid}/scenes/1", json={"force": True}, headers=auth(token)).status_code == 200
    p = one(client, token, uid)
    assert p["status"] == "waiting_content" and bool(p["approved_at"]) == (approval == "auto")
    render(session, cstorage, uid)
    assert one(client, token, uid)["status"] == after


def test_endpoints_criar_editar_liberar_cancelar(client, session, token, cstorage, accs):
    d = post(client, token, video(thumbnail=THUMB))
    uid = d["uid"]
    render(session, cstorage, uid)
    render(session, cstorage, d["thumbnail_uid"])
    r = client.post(f"/contents/{uid}/publications/youtube", json={"approval": "required"}, headers=auth(token))
    assert r.status_code == 201 and r.json()["status"] == "awaiting_approval"
    assert r.json()["thumbnail_uid"] == d["thumbnail_uid"]
    yt = r.json()["uid"]
    r = client.post(f"/contents/{uid}/publications/instagram",
                    json={"media_type": "reels", "caption": "c"}, headers=auth(token))
    assert r.status_code == 201, r.text
    ig = r.json()["uid"]
    bad = client.post(f"/contents/{uid}/publications/instagram", json={"media_type": "image"}, headers=auth(token))
    assert bad.status_code == 422
    base = f"/contents/{uid}/publications/youtube/{yt}"
    r = client.patch(base, json={"title": "Outro", "thumbnail": None}, headers=auth(token))
    assert r.status_code == 200 and r.json()["title"] == "Outro" and r.json()["thumbnail_uid"] is None
    assert client.patch(base, json={"title": None}, headers=auth(token)).status_code == 422
    assert client.patch(base, json={"scheduled_at": iso(timedelta(days=1))}, headers=auth(token)).status_code == 422
    release(client, token, uid, 404, {"publications": ["nada"]})
    out = release(client, token, uid, body={"publications": [ig]})
    assert out["instagram"][0]["status"] == "queued" and out["youtube"][0]["status"] == "awaiting_approval"
    release(client, token, uid, 409, {"publications": [ig]})
    # queued sem data futura: não edita
    path = f"/contents/{uid}/publications/instagram/{ig}"
    assert client.patch(path, json={"caption": "x"}, headers=auth(token)).status_code == 409
    for _ in range(2):  # cancelar é idempotente e final
        r = client.post(f"{base}/cancel", headers=auth(token))
        assert r.status_code == 200 and r.json()["status"] == "canceled"
    assert client.patch(base, json={"title": "x"}, headers=auth(token)).status_code == 409
    assert not fakes.publisher.named("delete_post")


# ---------- YouTube: retry sem duplicar ----------


def queued_video(client, session, token, cstorage, spec=None, **extra):
    uid = post(client, token, video({"approval": "auto", "youtube": spec or {}}, **extra))["uid"]
    render(session, cstorage, uid)
    return uid, one(client, token, uid)["uid"]


def test_resposta_final_perdida_nao_duplica(client, session, token, cstorage, accs):
    uid, pid = queued_video(client, session, token, cstorage)
    fakes.youtube.lose_final_response = 1
    run(session, cstorage, uid)
    p = row(session, pid)
    assert p.status == "queued" and p.attempts == 1 and p.upload_session_url.startswith("final:")
    assert p.next_attempt_at > state.utcnow()
    assert not run(session, cstorage, uid)  # backoff
    assert client.post(f"/contents/{uid}/publications/youtube/{pid}/cancel", headers=auth(token)).status_code == 409
    due(session, pid)
    run(session, cstorage, uid)
    assert row(session, pid).status == "published"
    assert len(fakes.youtube.videos) == 1 and len(fakes.youtube.named("start_upload")) == 1


def test_sessao_sumida_depois_do_ultimo_bloco_nao_reenvia(client, session, token, cstorage, accs):
    uid, pid = queued_video(client, session, token, cstorage)
    fakes.youtube.lose_final_response = 1
    run(session, cstorage, uid)
    fakes.youtube.sessions.clear()
    due(session, pid)
    run(session, cstorage, uid)
    p = row(session, pid)
    assert p.status == "failed" and "conferir no YouTube" in p.error
    assert len(fakes.youtube.named("start_upload")) == 1


def test_falha_na_thumb_nao_sobe_de_novo_e_segue_com_aviso(client, session, token, cstorage, accs):
    d = post(client, token, video({"approval": "auto", "youtube": {}}, thumbnail=THUMB))
    uid = d["uid"]
    render(session, cstorage, uid)
    render(session, cstorage, d["thumbnail_uid"])
    pid = one(client, token, uid)["uid"]
    fakes.youtube.errors["set_thumbnail"] = [ExternalError("youtube: HTTP 403")] * 5
    for n, minutes in enumerate((1, 5, 30, 30), 1):
        run(session, cstorage, uid)
        p = row(session, pid)
        assert p.status == "queued" and p.attempts == n
        assert timedelta(minutes=minutes - 1) < p.next_attempt_at - state.utcnow() <= timedelta(minutes=minutes)
        due(session, pid)
    run(session, cstorage, uid)
    p = row(session, pid)  # o vídeo já está lá: segue, com aviso
    assert p.status == "published" and p.attempts == 5 and p.external_id == "vid001" and p.published_at
    assert p.error.startswith("aviso:") and "403" in p.error
    assert len(fakes.youtube.named("start_upload")) == 1
    r = client.post(f"/contents/{uid}/publications/youtube/{pid}/cancel", headers=auth(token))
    assert r.status_code == 409


def test_upload_em_fatias_devolve_a_vez(client, session, token, cstorage, accs, monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_UPLOAD_BUDGET_S", 0)
    monkeypatch.setattr(settings, "YOUTUBE_CHUNK_MB", 1)
    uid, pid = queued_video(client, session, token, cstorage)
    data = os.urandom(2 * 1024 * 1024 + 10)
    (cstorage / content(session, uid).output_key).write_bytes(data)
    assert run(session, cstorage, uid)
    p = row(session, pid)
    assert p.status == "uploading" and not state.leased(p) and p.attempts == 0
    assert len(fakes.youtube.named("upload_chunk")) == 1
    run(session, cstorage, uid)
    run(session, cstorage, uid)
    assert row(session, pid).status == "published"
    assert fakes.youtube.videos["vid001"]["data"] == data and len(fakes.youtube.named("start_upload")) == 1


def test_invalid_grant_desativa_conta(client, session, token, cstorage, accs):
    uid, pid = queued_video(client, session, token, cstorage)
    accs["youtube"].token_expires_at = state.utcnow()
    session.commit()
    fakes.youtube.errors["refresh"] = [AuthRevoked("youtube: invalid_grant")]
    run(session, cstorage, uid)
    p = row(session, pid)
    assert p.status == "failed" and "reconectar conta" in p.error
    session.refresh(accs["youtube"])
    assert not accs["youtube"].is_active


# ---------- Instagram ----------


def test_instagram_janela_envio_e_resultados(client, session, token, cstorage, accs):
    spec = {"media_type": "carousel", "caption": "oi", "scheduled_at": iso(timedelta(days=10))}
    uid = post(client, token, image(2, {"approval": "auto", "instagram": spec}))["uid"]
    render(session, cstorage, uid)
    pid = one(client, token, uid, "instagram")["uid"]
    assert not run(session, cstorage, uid)  # fora da janela
    assert row(session, pid, "instagram").status == "queued" and not fakes.publisher.posts
    r = client.patch(f"/contents/{uid}/publications/instagram/{pid}",
                     json={"scheduled_at": iso(timedelta(days=2))}, headers=auth(token))
    assert r.status_code == 200
    assert run(session, cstorage, uid)
    p = one(client, token, uid, "instagram")
    assert p["status"] == "scheduled", p["error"]
    assert p["sent_at"] and len(p["media_urls"]) == 2
    rid = row(session, pid, "instagram").remote_id
    assert rid.startswith(f"{pid}-") and len(rid) <= 64
    sent = fakes.publisher.posts[rid]
    assert sent["r2_keys"] == [f"ig/{rid}/0.jpg", f"ig/{rid}/1.jpg"] and sent["scheduled_at"].endswith("+00:00")
    assert sent["ig_user_id"] == accs["instagram"].ig_user_id
    assert fakes.bucket.objects[f"ig/{rid}/0.jpg"][:3] == b"\xff\xd8\xff"
    path = f"/contents/{uid}/publications/instagram/{pid}"
    assert client.patch(path, json={"caption": "x"}, headers=auth(token)).status_code == 409
    publish_instagram.reset_throttles()
    fakes.publisher.pending_results = [{"id": rid, "status": "published", "external_id": None, "external_url": None,
                                        "error": None, "published_at": "2026-12-05T10:00:00.000Z"}]
    run(session, cstorage, uid)
    p = one(client, token, uid, "instagram")
    assert p["status"] == "published" and p["published_at"] == "2026-12-05T10:00:00.000Z" and p["external_id"] is None
    assert fakes.publisher.named("ack") == [([rid],)]


def test_instagram_cancelar_enviado_e_409_do_publisher(client, session, token, cstorage, accs):
    uid = post(client, token, video({"approval": "auto", "instagram": {"media_type": "reels"}}))["uid"]
    render(session, cstorage, uid)
    pid = one(client, token, uid, "instagram")["uid"]
    run(session, cstorage, uid)
    rid = row(session, pid, "instagram").remote_id
    assert fakes.publisher.posts[rid]["r2_keys"] == [f"ig/{rid}/0.mp4"]
    path = f"/contents/{uid}/publications/instagram/{pid}/cancel"
    fakes.publisher.errors["delete_post"] = [ExternalError("publisher: HTTP 409", 409)]
    assert client.post(path, headers=auth(token)).status_code == 409
    r = client.post(path, headers=auth(token))
    assert r.status_code == 200 and r.json()["status"] == "canceled" and rid not in fakes.publisher.posts


# ---------- Instagram: envio não confirmado ----------


class LostResponse:
    """O POST chega ao publisher e a resposta se perde."""

    def __enter__(self):
        real = fakes.publisher.create_post

        def lost(post):
            real(post)
            raise ExternalError("publisher: falha de rede (resposta perdida)")

        fakes.publisher.create_post = lost
        return self

    def __exit__(self, *exc):
        del fakes.publisher.create_post


def unconfirmed_ig(client, session, token, cstorage, arrived, approval="required", **spec):
    uid = post(client, token, video({"approval": approval, "instagram": {"media_type": "reels", **spec}}))["uid"]
    render(session, cstorage, uid)
    if approval == "required":
        release(client, token, uid)
    pid = one(client, token, uid, "instagram")["uid"]
    if arrived:
        with LostResponse():
            run(session, cstorage, uid)
    else:
        fakes.publisher.errors["create_post"] = [ExternalError("publisher: falha de rede")]
        run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "queued" and p.remote_id and p.sent_at is None
    return uid, pid, p.remote_id


def redo(client, token, uid):
    r = client.put(f"/contents/{uid}/scenes/1", json={"request": {"duration": 3}}, headers=auth(token))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("arrived", [False, True])
def test_rerender_com_envio_nao_confirmado_exige_nova_aprovacao(client, session, token, cstorage, accs, arrived):
    uid, pid, old = unconfirmed_ig(client, session, token, cstorage, arrived)
    redo(client, token, uid)
    p = row(session, pid, "instagram")
    assert p.status == "waiting_content" and p.approved_at is None and p.remote_id is None
    assert fakes.publisher.named("delete_post") == [(old,)] and old not in fakes.publisher.posts
    render(session, cstorage, uid)
    assert not run(session, cstorage, uid) and not fakes.publisher.posts
    assert row(session, pid, "instagram").status == "awaiting_approval"
    release(client, token, uid)
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "scheduled" and p.remote_id != old and list(fakes.publisher.posts) == [p.remote_id]
    assert fakes.publisher.posts[p.remote_id]["r2_keys"] == [f"ig/{p.remote_id}/0.mp4"]


def test_cancelamento_falho_segura_em_waiting_content(client, session, token, cstorage, accs):
    uid, pid, old = unconfirmed_ig(client, session, token, cstorage, True, "auto")
    fakes.publisher.errors["delete_post"] = [ExternalError("publisher: HTTP 500", 500)]
    redo(client, token, uid)
    render(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "waiting_content" and p.remote_id == old and "cancelar" in p.error
    assert not run(session, cstorage, uid)  # espera antes de tentar de novo
    due(session, pid, "instagram")
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "scheduled" and p.remote_id != old and list(fakes.publisher.posts) == [p.remote_id]


def test_rerender_com_publisher_ja_publicando_nao_reenvia(client, session, token, cstorage, accs):
    uid, pid, old = unconfirmed_ig(client, session, token, cstorage, True)
    fakes.publisher.errors["delete_post"] = [ExternalError("publisher: HTTP 409", 409)]
    redo(client, token, uid)
    render(session, cstorage, uid)
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "scheduled" and p.remote_id == old and p.sent_at and "aguardando resultado" in p.error
    assert len(fakes.publisher.named("create_post")) == 1
    publish_instagram.reset_throttles()
    fakes.publisher.pending_results = [{"id": old, "status": "published", "external_id": "1", "external_url": None,
                                        "error": None, "published_at": None}]
    run(session, cstorage, uid)
    assert row(session, pid, "instagram").status == "published"


FLAGGED = "conferir no Instagram antes de reenviar (pode ter publicado): instagram: erro"


def fail_flagged(rid):
    """O publisher tentou `media_publish` e terminou `failed`."""
    fakes.publisher.maybe_published.add(rid)
    fakes.publisher.pending_results = [{"id": rid, "status": "failed", "external_id": None, "external_url": None,
                                        "error": FLAGGED, "published_at": None}]


def hold_results():
    publish_instagram.reset_throttles()
    publish_instagram._due("results", publish_instagram.RESULTS_INTERVAL_S)


def assert_stays_failed(session, cstorage, uid, pid, rid):
    for _ in range(3):
        publish_instagram.reset_throttles()
        run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "failed" and p.error == FLAGGED and p.remote_id == rid and p.sent_at
    assert len(fakes.publisher.named("create_post")) == 1 and not fakes.publisher.pending_results


@pytest.mark.parametrize("approval", ["required", "auto"])
def test_resposta_perdida_e_failed_apos_media_publish_nao_reenvia(client, session, token, cstorage, accs, approval):
    uid, pid, rid = unconfirmed_ig(client, session, token, cstorage, True, approval)
    fail_flagged(rid)
    hold_results()  # o tick tenta reenviar antes de buscar o resultado
    due(session, pid, "instagram")
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "scheduled" and p.remote_id == rid and "aguardando resultado" in p.error
    path = f"/contents/{uid}/publications/instagram/{pid}/cancel"
    assert client.post(path, headers=auth(token)).status_code == 409  # ainda sem resultado
    assert_stays_failed(session, cstorage, uid, pid, rid)
    redo(client, token, uid)
    render(session, cstorage, uid)
    assert_stays_failed(session, cstorage, uid, pid, rid)


def test_rerender_antes_do_resultado_failed_apos_media_publish(client, session, token, cstorage, accs):
    uid, pid, rid = unconfirmed_ig(client, session, token, cstorage, True, "auto")
    fail_flagged(rid)
    hold_results()
    redo(client, token, uid)  # DELETE responde 409
    assert row(session, pid, "instagram").status == "scheduled"
    render(session, cstorage, uid)
    assert_stays_failed(session, cstorage, uid, pid, rid)


@pytest.mark.parametrize("flagged", [True, False])
def test_resultado_failed_em_waiting_content(client, session, token, cstorage, accs, flagged):
    uid, pid, rid = unconfirmed_ig(client, session, token, cstorage, True, "auto")
    fakes.publisher.errors["delete_post"] = [ExternalError("publisher: HTTP 500", 500)]
    redo(client, token, uid)
    assert row(session, pid, "instagram").status == "waiting_content"
    fail_flagged(rid)
    if not flagged:
        fakes.publisher.maybe_published.clear()
        fakes.publisher.pending_results[0]["error"] = "instagram: container ERROR"
    publish_instagram.reset_throttles()
    run(session, cstorage, uid)
    render(session, cstorage, uid)
    if flagged:
        assert_stays_failed(session, cstorage, uid, pid, rid)
    else:  # com certeza não publicou: envia de novo, com id novo
        run(session, cstorage, uid)
        p = row(session, pid, "instagram")
        assert p.status == "scheduled" and p.remote_id != rid and len(fakes.publisher.named("create_post")) == 2


@pytest.mark.parametrize("ack_ok", [True, False])
def test_cancelar_failed_com_resultado_conhecido(client, session, token, cstorage, accs, ack_ok):
    uid, pid, rid = unconfirmed_ig(client, session, token, cstorage, True)
    fail_flagged(rid)
    if not ack_ok:
        fakes.publisher.errors["ack"] = [ExternalError("publisher: HTTP 500", 500)] * 2
    publish_instagram.reset_throttles()
    run(session, cstorage, uid)
    assert row(session, pid, "instagram").status == "failed"
    r = client.post(f"/contents/{uid}/publications/instagram/{pid}/cancel", headers=auth(token))
    assert r.status_code == 200 and r.json()["status"] == "canceled" and r.json()["error"] == FLAGGED
    assert (rid in fakes.publisher.maybe_published) == (not ack_ok)
    assert not run(session, cstorage, uid) and len(fakes.publisher.named("create_post")) == 1


def test_retry_cancela_o_anterior_e_usa_id_novo(client, session, token, cstorage, accs):
    uid, pid, old = unconfirmed_ig(client, session, token, cstorage, True)
    due(session, pid, "instagram")
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "scheduled" and p.remote_id != old and list(fakes.publisher.posts) == [p.remote_id]
    assert old in fakes.publisher.canceled


def test_patch_com_envio_nao_confirmado_cancela_antes(client, session, token, cstorage, accs):
    uid, pid, old = unconfirmed_ig(client, session, token, cstorage, True, scheduled_at=iso(timedelta(days=2)))
    path = f"/contents/{uid}/publications/instagram/{pid}"
    for status, expected in ((500, 502), (None, 200)):
        if status:
            fakes.publisher.errors["delete_post"] = [ExternalError("publisher: HTTP 500", status)]
        r = client.patch(path, json={"caption": "nova"}, headers=auth(token))
        assert r.status_code == expected, r.text
    assert old not in fakes.publisher.posts and row(session, pid, "instagram").remote_id is None
    due(session, pid, "instagram")
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert fakes.publisher.posts[p.remote_id]["caption"] == "nova"


def test_sem_publisher_nao_marca_envio(client, session, token, cstorage, accs, monkeypatch):
    from app.core import clients

    def missing():
        raise RuntimeError("PUBLISHER_URL/PUBLISHER_API_KEY não configurados")

    uid = post(client, token, video({"approval": "auto", "instagram": {"media_type": "reels"}}))["uid"]
    render(session, cstorage, uid)
    monkeypatch.setattr(clients, "publisher", missing)
    run(session, cstorage, uid)
    p = row(session, one(client, token, uid, "instagram")["uid"], "instagram")
    assert p.status == "queued" and p.attempts == 1 and p.remote_id is None


@pytest.mark.parametrize("during", ["upload", "post"])
def test_rerender_durante_o_envio_nao_publica(client, session, token, cstorage, accs, during):
    uid = post(client, token, video({"instagram": {"media_type": "reels"}}))["uid"]
    render(session, cstorage, uid)
    release(client, token, uid)
    pid = one(client, token, uid, "instagram")["uid"]
    fake, name = (fakes.bucket, "upload") if during == "upload" else (fakes.publisher, "create_post")
    real = getattr(fake, name)

    def hook(*args):
        redo(client, token, uid)
        return real(*args)

    setattr(fake, name, hook)
    try:
        run(session, cstorage, uid)
    finally:
        delattr(fake, name)
    run(session, cstorage, uid)
    p = row(session, pid, "instagram")
    assert p.status == "waiting_content" and p.approved_at is None and p.remote_id is None
    assert not fakes.publisher.posts


@pytest.mark.parametrize("files", [1, 2])
def test_cancelado_com_trava_vencida_no_upload_nao_envia(client, session, token, cstorage, accs, files):
    body = (video({"approval": "auto", "instagram": {"media_type": "reels"}}) if files == 1
            else image(2, {"approval": "auto", "instagram": {"media_type": "carousel"}}))
    uid = post(client, token, body)["uid"]
    render(session, cstorage, uid)
    pid = one(client, token, uid, "instagram")["uid"]
    real = fakes.bucket.upload

    def slow(path, key, mime):
        real(path, key, mime)
        due(session, pid, "instagram")  # o upload passou da trava
        r = client.post(f"/contents/{uid}/publications/instagram/{pid}/cancel", headers=auth(token))
        assert r.status_code == 200, r.text

    fakes.bucket.upload = slow
    try:
        run(session, cstorage, uid)
    finally:
        del fakes.bucket.upload
    p = row(session, pid, "instagram")
    assert p.status == "canceled" and p.remote_id is None
    assert not fakes.publisher.named("create_post") and len(fakes.bucket.named("upload")) == 1


def test_instagram_renova_token_e_expirado(client, session, token, cstorage, accs):
    a = accs["instagram"]
    a.token_expires_at = state.utcnow() + timedelta(days=10)
    a.token_refreshed_at = state.utcnow() - timedelta(days=2)
    session.commit()
    uid = post(client, token, video({"instagram": {"media_type": "reels"}}))["uid"]
    run(session, cstorage, uid)
    session.refresh(a)
    assert crypto.decrypt(a.access_token) == "fake-refreshed-token" and a.publisher_synced_at >= a.token_refreshed_at
    sent = base64.b64decode(fakes.publisher.accounts[a.ig_user_id]["token_enc"])
    assert len(sent) == 12 + len("fake-refreshed-token") + 16
    run(session, cstorage, uid)
    assert len(fakes.instagram.named("refresh")) == 1  # 1x/dia
    a.token_expires_at = state.utcnow() - timedelta(seconds=1)
    session.commit()
    run(session, cstorage, uid)
    p = one(client, token, uid, "instagram")
    assert p["status"] == "failed" and "reconectar conta" in p["error"]


def test_conectar_contas(session, accs):
    brand = default_brand(session)
    acc, warning = accounts.connect_instagram(session, brand, "curto")
    assert warning is None and crypto.decrypt(acc.access_token) == "fake-long-token" and acc.publisher_synced_at
    assert acc.ig_user_id in fakes.publisher.accounts
    from app.core.google import Tokens

    fakes.youtube.my_channel = lambda token: (f"UC{ULID()}", "Canal")
    try:
        yt = accounts.save_youtube(session, brand, Tokens("a", 3600, "r"))
    finally:
        del fakes.youtube.my_channel
    assert yt.access_token != "a" and crypto.decrypt(yt.refresh_token) == "r"
    assert any("instagram" in line for line in accounts.describe(session, brand))


# ---------- cifra e clientes reais (transporte simulado) ----------


def test_token_enc_vetor_do_publisher():
    key = base64.b64encode(bytes(range(32))).decode()
    got = crypto.publisher_encrypt("IGQ-token-de-teste", key, bytes(range(100, 112)))
    assert got == "ZGVmZ2hpamtsbW5vAVyPSw2GPftQTzuN9xEPjjanb2wbBvI85ImdaupaNl2h8Q=="
    assert crypto.publisher_encrypt("x", key) != crypto.publisher_encrypt("x", key)


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_youtube_http_resumivel():
    seen = []

    def handler(req):
        seen.append((req.method, req.headers.get("Content-Range")))
        if req.method == "POST":
            return httpx.Response(200, headers={"Location": "https://up/sess"})
        rng = req.headers["Content-Range"]
        if rng == "bytes */10":
            return httpx.Response(308, headers={"Range": "bytes=0-3"})
        if rng == "bytes 4-9/10":
            return httpx.Response(200, json={"id": "abc"})
        return httpx.Response(404)

    api = HttpYouTube(mock(handler))
    url = api.start_upload("t", {"snippet": {}}, 10, False)
    assert url == "https://up/sess" and api.query_upload("t", url, 10).offset == 4
    assert api.upload_chunk("t", url, b"456789", 4, 10).video == {"id": "abc"}
    with pytest.raises(SessionExpired):
        api.query_upload("t", url, 99)


def test_instagram_http_nao_vaza_token():
    def handler(req):
        assert req.url.host == "graph.instagram.com" and req.url.params["grant_type"] == "ig_refresh_token"
        return httpx.Response(400, json={"error": {"message": "bad SEGREDO", "code": 190}})

    with pytest.raises(AuthRevoked) as e:
        HttpInstagram(mock(handler)).refresh("SEGREDO")
    assert "SEGREDO" not in str(e.value)


def test_publisher_http(monkeypatch):
    monkeypatch.setattr(settings, "PUBLISHER_URL", "https://p.test/")
    monkeypatch.setattr(settings, "PUBLISHER_API_KEY", "k")

    def handler(req):
        assert req.headers["Authorization"] == "Bearer k"
        if req.method == "DELETE":
            return httpx.Response(409, json={"error": "publicado"})
        if req.url.path == "/posts":
            return httpx.Response(201, json={"id": json.loads(req.content)["id"], "media_urls": []})
        return httpx.Response(204)

    api = HttpPublisher(mock(handler))
    assert api.create_post({"id": "a"})["id"] == "a"
    api.ack(["a"])
    with pytest.raises(ExternalError) as e:
        api.delete_post("a")
    assert e.value.status == 409
