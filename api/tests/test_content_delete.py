"""DELETE /contents/{uid} (contrato 2026-12-15-excluir-conteudo, seção 6). Marca `default`; tudo no rollback."""

import logging
import os
import time

import pymysql
import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from ulid import ULID

from app.brands.models import Brand
from app.contents import delete as delete_service
from app.contents.models import Chapter, Content, Scene
from app.core import fakes
from app.core.config import settings
from app.core.external import ExternalError
from app.core.storage import LocalStorage
from app.jobs.models import Job
from app.publications.models import InstagramAccount, InstagramPublication, YoutubeAccount, YoutubePublication
from app.youtube_metrics.models import YoutubePublicationStats
from tests.helpers import auth, default_brand, fixture, token_for
from worker import loop
from worker.cleanup import purge
from worker.loop import drain, run_one

THUMB = {"scenes": [{"background": {"visual": {"type": "color", "color": "#112233"}}}]}
MSG_ACTIVE = "Publicação agendada ou já enviada: cancele antes"


@pytest.fixture(autouse=True)
def _fakes():
    fakes.reset()


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _create(client, token, body=None, drained=True, session=None):
    r = client.post("/contents", json=body or fixture("short_scenes"), headers=auth(token))
    assert r.status_code == 201, r.text
    uid = r.json()["uid"]
    if drained and session is not None:
        drain(session, content_id=_content(session, uid).id)
    return uid


def _delete(client, token, uid):
    return client.delete(f"/contents/{uid}", headers=auth(token))


def _exists(session, uid) -> bool:
    session.expire_all()
    return _content(session, uid) is not None


def _rows(session, c_id) -> dict[str, int]:
    return {
        "chapters": len(session.scalars(select(Chapter).where(Chapter.content_id == c_id)).all()),
        "scenes": len(session.scalars(select(Scene).where(Scene.content_id == c_id)).all()),
        "jobs": len(session.scalars(select(Job).where(Job.content_id == c_id)).all()),
    }


def _accounts(session):
    brand = default_brand(session)
    yt = YoutubeAccount(brand_id=brand.id, channel_id=f"UC{ULID()}")
    ig = InstagramAccount(brand_id=brand.id, ig_user_id=str(int.from_bytes(os.urandom(7))))
    session.add_all([yt, ig])
    session.flush()
    return yt, ig


def _pub(session, content, network, account, thumb=None, **kw):
    if network == "youtube":
        p = YoutubePublication(uid=str(ULID()), content_id=content.id, account_id=account.id, title="t",
                               privacy="unlisted", thumbnail_content_id=thumb.id if thumb else None, **kw)
    else:
        p = InstagramPublication(uid=str(ULID()), content_id=content.id, account_id=account.id,
                                 media_type="VIDEO", thumbnail_content_id=None, **kw)
    session.add(p)
    session.flush()
    return p


def _pub_count(session, content) -> int:
    from app.publications.models import MODELS
    n = 0
    for m in MODELS.values():
        n += len(session.scalars(select(m).where(m.content_id == content.id)).all())
    return n


# 1. apaga conteúdo sem jobs/publicações; cascata + pasta
def test_apaga_conteudo_com_jobs_e_pasta(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    ids = (c.id,)
    assert _rows(session, c.id)["jobs"] > 0
    assert (cstorage / "contents" / uid).is_dir()

    assert _delete(client, token, uid).status_code == 204

    session.expire_all()
    assert _content(session, uid) is None
    assert _rows(session, ids[0]) == {"chapters": 0, "scenes": 0, "jobs": 0}
    assert not (cstorage / "contents" / uid).exists()


# 2. vídeo com thumb: os dois somem
def test_apaga_video_com_thumb(client, session, token, cstorage):
    created = client.post("/contents", json={**fixture("short_scenes"), "thumbnail": THUMB},
                          headers=auth(token)).json()
    uid, child_uid = created["uid"], created["thumbnail_uid"]
    drain(session, content_id=_content(session, uid).id)
    drain(session, content_id=_content(session, child_uid).id)

    assert _delete(client, token, uid).status_code == 204

    assert not _exists(session, uid) and not _exists(session, child_uid)
    assert not (cstorage / "contents" / uid).exists()
    assert not (cstorage / "contents" / child_uid).exists()


# 3. thumb sozinho: pai intacto
def test_apaga_thumb_sozinho(client, session, token, cstorage):
    created = client.post("/contents", json={**fixture("short_scenes"), "thumbnail": THUMB},
                          headers=auth(token)).json()
    uid, child_uid = created["uid"], created["thumbnail_uid"]
    drain(session, content_id=_content(session, uid).id)
    drain(session, content_id=_content(session, child_uid).id)

    assert _delete(client, token, child_uid).status_code == 204

    assert not _exists(session, child_uid)
    assert _exists(session, uid)
    assert (cstorage / "contents" / uid).is_dir()


# 4. 404: inexistente, outra marca, segundo DELETE
def test_404(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    other = Brand(slug="outra-teste", name="Outra")
    session.add(other)
    session.flush()
    other_token = token_for(session, brand=other, email="outra@example.com")

    assert _delete(client, token, "01NAOEXISTE0000000000000000").status_code == 404
    assert _delete(client, other_token, uid).status_code == 404
    assert _exists(session, uid)
    assert _delete(client, token, uid).status_code == 204
    assert _delete(client, token, uid).status_code == 404


# 5. job running não bloqueia
def test_job_running_nao_bloqueia(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    j = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    j.status = "running"
    session.flush()

    assert _delete(client, token, uid).status_code == 204

    assert not _exists(session, uid)
    assert not (cstorage / "contents" / uid).exists()


# 6. job pending (conteúdo aguardando aprovação): apaga e o worker não executa nada
def test_pending_awaiting_approval_apagado(client, session, token, cstorage):
    body = fixture("short_scenes")
    body["preview"] = "approve"
    uid = _create(client, token, body, session=session)
    c_id = _content(session, uid).id
    assert session.scalar(select(Job).where(Job.content_id == c_id, Job.status == "pending"))

    assert _delete(client, token, uid).status_code == 204

    assert drain(session, content_id=c_id) == 0
    assert _rows(session, c_id)["jobs"] == 0


# 7. 409 para publicação publicada/agendada/enviada: nada apagado
@pytest.mark.parametrize("case", [
    ("youtube", {"status": "published"}, "Publicação já publicada"),
    ("youtube", {"status": "scheduled"}, MSG_ACTIVE),
    ("youtube", {"status": "uploading"}, MSG_ACTIVE),
    ("youtube", {"status": "queued", "external_id": "vid123"}, MSG_ACTIVE),
    ("youtube", {"status": "queued", "upload_session_url": "final:https://x"}, MSG_ACTIVE),
    ("instagram", {"status": "published"}, "Publicação já publicada"),
    ("instagram", {"status": "scheduled"}, MSG_ACTIVE),
    ("instagram", {"status": "failed", "remote_id": "r1", "sent_at": "2026-12-01 10:00:00"}, MSG_ACTIVE),
])
def test_409_publicacao_enviada(client, session, token, cstorage, case):
    network, kw, msg = case
    if kw.get("sent_at"):
        from datetime import datetime
        kw["sent_at"] = datetime(2026, 12, 1, 10, 0, 0)
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    yt, ig = _accounts(session)
    p = _pub(session, c, network, yt if network == "youtube" else ig, **kw)
    if kw["status"] == "published":
        p.published_at = p.created_at

    r = _delete(client, token, uid)

    assert r.status_code == 409, r.text
    assert r.json()["detail"] == msg
    assert _exists(session, uid)
    assert _pub_count(session, c) == 1


# 8. publicação não enviada: cascata apaga publicação e stats
def test_publicacoes_nao_enviadas_somem(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    yt, ig = _accounts(session)
    _pub(session, c, "youtube", yt, status="waiting_content")
    queued = _pub(session, c, "youtube", yt, status="queued")
    _pub(session, c, "instagram", ig, status="canceled")
    session.add(YoutubePublicationStats(publication_id=queued.id))
    session.flush()
    queued_id = queued.id

    assert _delete(client, token, uid).status_code == 204

    session.expire_all()
    assert _pub_count(session, c) == 0
    assert session.scalar(select(YoutubePublicationStats).where(
        YoutubePublicationStats.publication_id == queued_id)) is None


# 9. Instagram com remote_id sem sent_at: publisher.delete_post
def test_instagram_remote_id_cancela_no_publisher(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    _, ig = _accounts(session)
    _pub(session, c, "instagram", ig, status="queued", remote_id="rem-1")

    assert _delete(client, token, uid).status_code == 204

    assert [args for args in fakes.publisher.named("delete_post")] == [("rem-1",)]
    assert not _exists(session, uid)


def test_instagram_publisher_500_da_502_e_nada_apagado(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token, session=session)
    c = _content(session, uid)
    _, ig = _accounts(session)
    _pub(session, c, "instagram", ig, status="queued", remote_id="rem-2")

    timeouts = []

    def boom(post_id, timeout=None):
        timeouts.append(timeout)
        raise ExternalError("publisher: HTTP 500", 500)

    monkeypatch.setattr(fakes.publisher, "delete_post", boom)
    r = _delete(client, token, uid)

    assert r.status_code == 502
    assert timeouts == [delete_service.DELETE_POST_TIMEOUT_S] and timeouts[0] < 50
    assert _exists(session, uid)
    assert _pub_count(session, c) == 1


# 10. thumb em publicação ativa do pai: 409; após canceled: 204
def test_thumb_em_publicacao_ativa(client, session, token, cstorage):
    created = client.post("/contents", json={**fixture("short_scenes"), "thumbnail": THUMB},
                          headers=auth(token)).json()
    uid, child_uid = created["uid"], created["thumbnail_uid"]
    parent, child = _content(session, uid), _content(session, child_uid)
    yt, _ = _accounts(session)
    p = _pub(session, parent, "youtube", yt, thumb=child, status="queued")

    r = _delete(client, token, child_uid)
    assert r.status_code == 409 and r.json()["detail"] == "Thumb em uso por publicação ativa"
    assert _exists(session, child_uid)

    p.status = "canceled"
    session.flush()
    assert _delete(client, token, child_uid).status_code == 204
    assert _exists(session, uid)
    assert not _exists(session, child_uid)


# 11. falha no storage após o commit: 204, log de erro; purge recolhe a pasta órfã
def test_falha_storage_apos_commit(client, session, token, cstorage, monkeypatch, caplog):
    uid = _create(client, token, session=session)
    folder = cstorage / "contents" / uid
    assert folder.is_dir()
    real = LocalStorage.delete_tree

    def boom(self, key):
        raise OSError("disco")

    monkeypatch.setattr(LocalStorage, "delete_tree", boom)
    with caplog.at_level(logging.ERROR):
        r = _delete(client, token, uid)
    monkeypatch.setattr(LocalStorage, "delete_tree", real)

    assert r.status_code == 204
    assert not _exists(session, uid)
    assert folder.is_dir()  # órfã
    assert any("falha ao apagar" in m for m in caplog.messages)

    old = time.time() - 3 * 86400
    for root, dirs, files in os.walk(folder):
        for name in [*dirs, *files, "."]:
            os.utime(os.path.join(root, name), (old, old))
    os.utime(folder, (old, old))
    monkeypatch.setattr(settings, "CLEANUP_MAX_AGE_H", 24)
    assert uid in purge(session)
    assert not folder.exists()


# 12. falha no commit: 500, storage intacto
def test_falha_no_commit(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token, session=session)
    calls = []
    monkeypatch.setattr(LocalStorage, "delete_tree", lambda self, key: calls.append(key))

    commit = session.commit
    vezes = {"n": 0}

    def boom():
        vezes["n"] += 1  # 1º commit é o da autenticação do token; 2º é o do DELETE
        if vezes["n"] == 2:
            raise SQLAlchemyError("commit falhou")
        commit()

    monkeypatch.setattr(session, "commit", boom)
    r = _delete(client, token, uid)
    assert vezes["n"] == 2

    assert r.status_code == 500
    assert calls == []
    assert (cstorage / "contents" / uid).is_dir()


# 13. arquivos compartilhados: assets/ e a fonte da cena continuam
def test_assets_compartilhados_intactos(client, session, token, cstorage):
    uid = _create(client, token, session=session)
    font = cstorage / "assets" / "fonts" / "Inter" / "Inter-700.ttf"
    assert font.is_file()

    assert _delete(client, token, uid).status_code == 204

    assert (cstorage / "assets").is_symlink()
    assert font.is_file()


# job apagado durante a execução: o worker segue, não recria a pasta e processa o próximo job
def test_worker_job_apagado_em_execucao(client, session, token, cstorage, monkeypatch):
    uid1 = _create(client, token)
    uid2 = _create(client, token)
    c1, c2 = _content(session, uid1), _content(session, uid2)
    real = loop.execute
    feito = {"ok": False}

    def apaga_no_meio(session_, job, content, scene, storage):
        if content.uid == uid1 and not feito["ok"]:
            feito["ok"] = True
            assert _delete(client, token, uid1).status_code == 204
            (cstorage / "contents" / uid1 / "scenes").mkdir(parents=True, exist_ok=True)  # execução recriou
            (cstorage / "contents" / uid1 / "scenes" / "x.txt").write_bytes(b"x")
            return
        return real(session_, job, content, scene, storage)

    monkeypatch.setattr(loop, "execute", apaga_no_meio)

    assert run_one(session, content_id=c1.id) is True
    assert not (cstorage / "contents" / uid1).exists()
    assert not _exists(session, uid1)

    job2 = session.scalar(select(Job).where(Job.content_id == c2.id, Job.type == "prepare").order_by(Job.id))
    assert run_one(session, content_id=c2.id) is True
    session.expire_all()
    assert session.get(Job, job2.id).status == "done"
    assert (cstorage / "contents" / uid2).is_dir()


def _trava_1205(session, monkeypatch, vezes: int):
    """Os próximos `vezes` SELECT ... FOR UPDATE falham com 1205 (espera de lock do DELETE esgotada)."""
    real = session.scalar
    n = {"k": 0}

    def scalar(stmt, *a, **kw):
        if "FOR UPDATE" in str(stmt) and n["k"] < vezes:
            n["k"] += 1
            raise OperationalError("SELECT ... FOR UPDATE", {},
                                   pymysql.err.OperationalError(1205, "Lock wait timeout exceeded"))
        return real(stmt, *a, **kw)

    monkeypatch.setattr(session, "scalar", scalar)
    return real


# 1205 uma vez: o worker tenta de novo na mesma transação e conclui o job
def test_worker_1205_uma_vez_conclui(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token)
    c = _content(session, uid)
    _trava_1205(session, monkeypatch, 1)

    assert run_one(session, content_id=c.id) is True

    session.expire_all()
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare").order_by(Job.id))
    assert job.status == "done"
    assert (cstorage / "contents" / uid).is_dir()


# 1205 persistente: o worker não cai, devolve o job a pending (sem contar tentativa) e não remove a pasta
def test_worker_1205_persistente_devolve_job(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token)
    c = _content(session, uid)
    real = _trava_1205(session, monkeypatch, 10**6)

    assert run_one(session, content_id=c.id) is True

    monkeypatch.setattr(session, "scalar", real)
    session.expire_all()
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare").order_by(Job.id))
    assert job.status == "pending" and job.attempts == 0
    assert _exists(session, uid)
    assert (cstorage / "contents" / uid).is_dir()
    assert run_one(session, content_id=c.id) is True
    session.expire_all()
    assert session.get(Job, job.id).status == "done"
