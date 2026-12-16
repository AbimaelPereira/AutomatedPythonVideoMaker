"""Geração IA avulsa (`/generations`) e registro das chamadas de IA do prepare. Marca `default`; tudo no rollback.
FAKE_GENERATORS=1 (conftest): provedores viram stubs; o storage é temporário (`cstorage`)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.brands.models import Brand
from app.contents.models import Content
from app.core import fakes
from app.core.config import settings
from app.core.storage import LocalStorage
from app.generations import service
from app.generations.models import AiGeneration, AiGenerationQuota
from tests.helpers import auth, default_brand, fixture, token_for
from worker.cleanup import purge
from worker.generations import run_one
from worker.loop import drain


@pytest.fixture(autouse=True)
def _fakes():
    fakes.reset()


def _body(**kw) -> dict:
    return {"kind": "image", "prompt": "um gato azul", "width": 1080, "height": 1920, **kw}


def _post(client, token, **kw):
    return client.post("/generations", json=_body(**kw), headers=auth(token))


def _row(session, uid: str) -> AiGeneration:
    session.expire_all()
    return session.scalar(select(AiGeneration).where(AiGeneration.uid == uid))


def _quota(session, brand: Brand, model: str, limit: int) -> None:
    session.add(AiGenerationQuota(brand_id=brand.id, model=model, daily_limit=limit))
    session.flush()


def _ai_scene(prompt, **kw):
    return {"narration": "oi", "visual_elements": [{"type": "ai", "prompt": prompt, **kw}]}


# ---------- POST / validação ----------


def test_post_cria_pending_sem_expiracao(client, session, token):
    r = _post(client, token)
    assert r.status_code == 201, r.text
    j = r.json()
    assert len(j["uid"]) == 26 and j["status"] == "pending" and j["origin"] == "avulsa"
    assert j["provider"] == "pollinations" and j["model"] == "flux" and j["file_url"] is None
    assert j["expires_at"] is None and j["content_uid"] is None
    row = _row(session, j["uid"])
    assert row.requested_by_user_id is not None and row.brand_id == default_brand(session).id


@pytest.mark.parametrize("body", [
    {"provider": "dalle"},                       # provedor não existe para image
    {"prompt": ""},
    {"width": 1},
    {"kind": "audio"},
    {"unknown": 1},
])
def test_post_422(client, token, body):
    assert _post(client, token, **body).status_code == 422


def test_video_provider_invalido_para_video(client, token):
    r = client.post("/generations", json={"kind": "video", "provider": "modelscope", "prompt": "x",
                                          "width": 720, "height": 1280}, headers=auth(token))
    assert r.status_code == 422


# ---------- quota ----------


def test_quota_429_no_limite(client, session, token):
    _quota(session, default_brand(session), "flux", 1)
    assert _post(client, token).status_code == 201
    r = _post(client, token)
    assert r.status_code == 429
    assert r.json() == {"detail": "Quota diária atingida para este modelo", "limit": 1, "used": 1, "model": "flux"}


def test_quota_zero_bloqueia_e_sem_linha_nao_limita(client, session, token):
    assert _post(client, token).status_code == 201  # sem linha de quota = sem limite
    _quota(session, default_brand(session), "flux", 0)
    assert _post(client, token).status_code == 429


def test_quota_por_modelo(client, session, token):
    _quota(session, default_brand(session), "veo", 0)  # outro modelo: não afeta flux
    assert _post(client, token).status_code == 201


def test_quota_conta_geracao_de_conteudo(client, session, token):
    _quota(session, default_brand(session), "flux", 1)
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("um gato")]
    r = client.post("/contents", json=b, headers=auth(token))
    uid = r.json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    drain(session, content_id=c.id)
    assert _post(client, token).status_code == 429  # a chamada do prepare já ocupou o limite do dia


def test_quota_virada_do_dia_sao_paulo(session, token, monkeypatch):
    brand = default_brand(session)
    _quota(session, brand, "flux", 1)
    old = AiGeneration(uid="0" * 26, brand_id=brand.id, origin="avulsa", kind="image", provider="pollinations",
                       model="flux", prompt="x", width=8, height=8, status="done",
                       created_at=datetime(2026, 12, 15, 23, 0))
    session.add(old)
    session.flush()
    # 15/12 23h SP ontem: não conta no dia 16
    used = service._count_used(session, brand.id, "flux", datetime(2026, 12, 16, 0, 30))
    assert used == 0
    assert service._count_used(session, brand.id, "flux", datetime(2026, 12, 15, 23, 59)) == 1


# ---------- leitura e visibilidade ----------


def test_get_lista_e_arquivo_so_do_usuario(client, session, token):
    uid = _post(client, token).json()["uid"]
    r = client.get(f"/generations/{uid}", headers=auth(token))
    assert r.status_code == 200 and r.json()["uid"] == uid
    lst = client.get("/generations?kind=image&limit=10", headers=auth(token)).json()
    assert lst["total"] >= 1 and any(i["uid"] == uid for i in lst["items"])
    assert client.get(f"/generations/{uid}/file", headers=auth(token)).status_code == 409  # ainda pending


def test_outro_usuario_da_mesma_marca_404(client, session, token):
    uid = _post(client, token).json()["uid"]
    other = token_for(session, email="outro-gen@example.com")
    assert client.get(f"/generations/{uid}", headers=auth(other)).status_code == 404
    assert client.get(f"/generations/{uid}/file", headers=auth(other)).status_code == 404
    assert all(i["uid"] != uid for i in client.get("/generations", headers=auth(other)).json()["items"])


def test_outra_marca_404(client, session, token):
    uid = _post(client, token).json()["uid"]
    other_brand = session.scalar(select(Brand).where(Brand.slug != "default").limit(1))
    if other_brand is None:  # só a marca default existe no banco de teste: nada a comparar
        pytest.skip("sem outra marca no banco de teste")
    other = token_for(session, brand=other_brand, email="outra-marca-gen@example.com")
    assert client.get(f"/generations/{uid}", headers=auth(other)).status_code == 404


def test_list_paginacao_e_422(client, token):
    assert client.get("/generations?limit=0", headers=auth(token)).status_code == 422
    r = client.get("/generations?limit=1&offset=0", headers=auth(token)).json()
    assert r["limit"] == 1 and r["offset"] == 0 and len(r["items"]) <= 1


# ---------- worker: avulsa ----------


def test_worker_gera_avulsa(client, session, token, cstorage):
    uid = _post(client, token).json()["uid"]
    row = _row(session, uid)
    assert run_one(session, LocalStorage(), generation_id=row.id)
    row = _row(session, uid)
    assert row.status == "done" and row.model_used == "flux" and row.attempts == 1
    assert row.storage_key.startswith(f"generations/{uid}/output.") and (cstorage / row.storage_key).is_file()
    assert row.expires_at is not None and row.expires_at == row.finished_at + timedelta(days=settings.GENERATIONS_TTL_DAYS)
    out = client.get(f"/generations/{uid}", headers=auth(token)).json()
    assert out["status"] == "done" and out["file_url"] == f"/generations/{uid}/file"
    r = client.get(f"/generations/{uid}/file", headers=auth(token))
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/")


def test_worker_falha_do_provedor_vira_failed(client, session, token, cstorage, monkeypatch):
    uid = _post(client, token).json()["uid"]
    row = _row(session, uid)
    monkeypatch.setattr(service, "call_provider", lambda job, storage: (_ for _ in ()).throw(RuntimeError("provedor fora do ar")))
    assert run_one(session, LocalStorage(), generation_id=row.id)  # não levanta
    row = _row(session, uid)
    assert row.status == "failed" and "provedor fora do ar" in row.error and row.expires_at is not None
    assert client.get(f"/generations/{uid}/file", headers=auth(token)).status_code == 409


def test_file_410_quando_arquivo_sumiu_do_disco(client, session, token, cstorage):
    uid = _post(client, token).json()["uid"]
    run_one(session, LocalStorage(), generation_id=_row(session, uid).id)
    (cstorage / _row(session, uid).storage_key).unlink()
    r = client.get(f"/generations/{uid}/file", headers=auth(token))
    assert r.status_code == 410


def test_file_410_depois_do_purge(client, session, token, cstorage):
    uid = _post(client, token).json()["uid"]
    run_one(session, LocalStorage(), generation_id=_row(session, uid).id)
    assert client.get(f"/generations/{uid}/file", headers=auth(token)).status_code == 200
    session.execute(update(AiGeneration).where(AiGeneration.uid == uid).values(expires_at=datetime(2000, 1, 1)))
    session.flush()
    service.purge_expired(session, LocalStorage())
    assert client.get(f"/generations/{uid}/file", headers=auth(token)).status_code == 410
    assert client.get(f"/generations/{uid}", headers=auth(token)).json()["status"] == "expired"


def test_file_410_status_expired_direto(client, session, token, cstorage):
    uid = _post(client, token).json()["uid"]
    session.execute(update(AiGeneration).where(AiGeneration.uid == uid).values(status="expired"))
    session.flush()
    assert client.get(f"/generations/{uid}/file", headers=auth(token)).status_code == 410


def test_worker_fila_vazia(session, cstorage):
    assert run_one(session, LocalStorage(), generation_id=-1) is False


# ---------- recovery ----------


def _running(session, brand: Brand, attempts: int, origin: str = "avulsa", content_id=None) -> AiGeneration:
    row = AiGeneration(uid=f"{attempts:02d}{origin[:3]}".ljust(26, "R"), brand_id=brand.id, origin=origin,
                       content_id=content_id, kind="image", provider="pollinations", model="flux", prompt="x",
                       width=8, height=8, status="running", attempts=attempts, started_at=datetime.now())
    session.add(row)
    session.flush()
    return row


def test_recovery_avulsa_volta_a_pending_ou_failed(session):
    brand = default_brand(session)
    a = _running(session, brand, attempts=1)
    b = _running(session, brand, attempts=3)
    service.recover_orphans(session)
    session.expire_all()
    assert session.get(AiGeneration, a.id).status == "pending"
    assert session.get(AiGeneration, b.id).status == "failed"


def test_recovery_conteudo_vira_failed(session):
    brand = default_brand(session)
    c = _running(session, brand, attempts=1, origin="content")
    service.recover_orphans(session)
    session.expire_all()
    assert session.get(AiGeneration, c.id).status == "failed"


# ---------- expiração ----------


def test_purge_apaga_so_avulsa_vencida(client, session, token, cstorage):
    uid = _post(client, token).json()["uid"]
    row = _row(session, uid)
    run_one(session, LocalStorage(), generation_id=row.id)
    key = _row(session, uid).storage_key
    assert (cstorage / key).is_file()

    # vencida: apaga a pasta e marca expired
    session.execute(update(AiGeneration).where(AiGeneration.uid == uid).values(expires_at=datetime(2000, 1, 1)))
    session.flush()
    assert uid in service.purge_expired(session, LocalStorage())
    row = _row(session, uid)
    assert row.status == "expired" and row.storage_key is None and row.expired_at is not None
    assert not (cstorage / "generations" / uid).exists()


def test_purge_nao_vencida_intocada_e_conteudo_nunca(client, session, token, cstorage, monkeypatch):
    uid = _post(client, token).json()["uid"]
    row = _row(session, uid)
    run_one(session, LocalStorage(), generation_id=row.id)
    key = _row(session, uid).storage_key
    service.purge_expired(session, LocalStorage())  # expires_at no futuro: nada
    assert _row(session, uid).status == "done" and (cstorage / key).is_file()

    # conteúdo com expires_at no passado continua intocado (origin='content' não entra)
    brand = default_brand(session)
    c = AiGeneration(uid="C" * 26, brand_id=brand.id, origin="content", kind="image", provider="pollinations",
                     prompt="x", width=8, height=8, status="done", storage_key="contents/x/a.png",
                     expires_at=datetime(2000, 1, 1))
    session.add(c)
    session.flush()
    service.purge_expired(session, LocalStorage())
    session.expire_all()
    assert session.get(AiGeneration, c.id).status == "done"


def test_ttl_zero_nao_expira(monkeypatch):
    monkeypatch.setattr(settings, "GENERATIONS_TTL_DAYS", 0)
    assert service._ttl_expires(datetime.now()) is None


# ---------- conteúdo: registro no prepare e no delete ----------


def test_prepare_registra_chamada_de_conteudo(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("um gato"), _ai_scene("um gato"), _ai_scene("um cachorro")]
    r = client.post("/contents", json=b, headers=auth(token))
    c = session.scalar(select(Content).where(Content.uid == r.json()["uid"]))
    drain(session, content_id=c.id)
    rows = list(session.scalars(select(AiGeneration).where(AiGeneration.content_id == c.id)))
    assert len(rows) == 2  # dedupe: "um gato" (2 cenas) gera uma vez; "um cachorro" outra
    for row in rows:
        assert row.origin == "content" and row.status == "done" and row.expires_at is None
        assert row.brand_id == c.brand_id and row.requested_by_user_id == c.requested_by_user_id
        assert row.storage_key.startswith(f"contents/{c.uid}/") and (cstorage / row.storage_key).is_file()
        assert row.model_used == "flux"


def test_delete_conteudo_marca_geracoes_expired(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("um gato")]
    r = client.post("/contents", json=b, headers=auth(token))
    c = session.scalar(select(Content).where(Content.uid == r.json()["uid"]))
    drain(session, content_id=c.id)
    uids = [x.uid for x in session.scalars(select(AiGeneration).where(AiGeneration.content_id == c.id))]
    assert uids
    assert client.delete(f"/contents/{c.uid}", headers=auth(token)).status_code == 204
    session.expire_all()
    for u in uids:
        row = _row(session, u)
        assert row.status == "expired" and row.content_id is None and row.storage_key is None
        assert row.expired_at is not None


def test_limpeza_de_conteudo_expira_geracoes(client, session, token, cstorage, monkeypatch):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("um gato")]
    r = client.post("/contents", json=b, headers=auth(token))
    c = session.scalar(select(Content).where(Content.uid == r.json()["uid"]))
    drain(session, content_id=c.id)
    uid = session.scalar(select(AiGeneration.uid).where(AiGeneration.content_id == c.id))
    monkeypatch.setattr(settings, "CLEANUP_MAX_AGE_H", 1)
    import os
    import time
    old = time.time() - 10 * 3600
    for root, dirs, files in os.walk(cstorage / "contents" / c.uid):
        for n in dirs + files:
            os.utime(os.path.join(root, n), (old, old))
    os.utime(cstorage / "contents" / c.uid, (old, old))
    assert c.uid in purge(session, LocalStorage(), now=time.time())
    assert _row(session, uid).status == "expired"
