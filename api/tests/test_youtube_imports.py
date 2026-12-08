"""Importação dos últimos vídeos do canal (`source='imported'`) e publisher que ignora importados.

Fakes Google (sem rede). Marca `default` (seed); conta de teste criada e desfeita no rollback."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from ulid import ULID

from app.contents.models import Content
from app.core import crypto, fakes
from app.core.config import settings
from app.publications import state
from app.publications.models import YoutubeAccount, YoutubePublication
from app.youtube_metrics.models import YoutubeMetricsSync
from tests.helpers import auth, default_brand
from worker.publications import _claim
from worker.youtube_metrics import tick

DT = datetime(2026, 3, 1, 12, 0, 0)


@pytest.fixture(autouse=True)
def _fakes():
    assert settings.FAKE_PUBLISHERS
    fakes.reset()


@pytest.fixture
def world(session):
    brand = default_brand(session)
    session.execute(update(YoutubeMetricsSync).values(status="done"))
    session.execute(update(YoutubePublication).values(status="canceled"))
    acc = YoutubeAccount(brand_id=brand.id, channel_id=f"UC{ULID()}", access_token=crypto.encrypt("a"),
                         refresh_token=crypto.encrypt("r"), token_expires_at=state.utcnow() + timedelta(days=50),
                         default_privacy="unlisted", is_active=True)
    session.add(acc)
    session.commit()
    return {"brand": brand, "account": acc}


def info(vid: str, title: str = "Vídeo importado", privacy: str = "unlisted"):
    return {"id": vid, "snippet": {"title": title, "description": "desc", "tags": ["a", "b"], "categoryId": "24",
                                   "publishedAt": "2026-03-01T12:00:00Z", "defaultAudioLanguage": "pt-BR"},
            "status": {"privacyStatus": privacy, "madeForKids": True}}


def seed_uploads(n: int) -> None:
    """Canal com `n` vídeos, do mais novo (v000) ao mais antigo."""
    fakes.youtube.upload_ids = [f"v{i:03d}" for i in range(n)]
    fakes.youtube.infos = {f"v{i:03d}": info(f"v{i:03d}") for i in range(n)}


def make_pub(session, world, ext: str, title: str = "Original") -> YoutubePublication:
    content = Content(uid=str(ULID()), brand_id=world["brand"].id, title=title, type="video", request={},
                      status="rendered", output_key="x.mp4")
    session.add(content)
    session.flush()
    p = YoutubePublication(uid=str(ULID()), content_id=content.id, account_id=world["account"].id, status="published",
                           approval="required", attempts=0, title=title, privacy="unlisted", external_id=ext,
                           external_url=f"https://youtu.be/{ext}", published_at=DT, created_at=DT, updated_at=DT)
    session.add(p)
    session.commit()
    return p


def start_run(session, world, account_id=None) -> YoutubeMetricsSync:
    run = YoutubeMetricsSync(uid=str(ULID()), brand_id=world["brand"].id, account_id=account_id, status="pending",
                             processed=0, errors=0, created_at=DT)
    session.add(run)
    session.commit()
    return run


def run_all(session, max_ticks: int = 50) -> None:
    for _ in range(max_ticks):
        if not tick(session):
            return
    raise AssertionError("worker não terminou")


def imported(session, world) -> list[YoutubePublication]:
    session.expire_all()
    return list(session.scalars(select(YoutubePublication).where(
        YoutubePublication.account_id == world["account"].id, YoutubePublication.source == "imported")
        .order_by(YoutubePublication.external_id)))


def test_importa_so_os_50_ultimos(session, world):
    seed_uploads(60)
    start_run(session, world)
    run_all(session)
    rows = imported(session, world)
    assert [p.external_id for p in rows] == [f"v{i:03d}" for i in range(50)]
    assert fakes.youtube.named("recent_upload_ids") == [(50,)]
    assert all(p.content_id is None and p.status == "published" for p in rows)


def test_campos_do_youtube_e_corte_do_titulo(session, world):
    fakes.youtube.upload_ids = ["abc"]
    fakes.youtube.infos = {"abc": info("abc", title="T" * 150, privacy="public")}
    start_run(session, world)
    run_all(session)
    (p,) = imported(session, world)
    assert p.title == "T" * 100 and p.privacy == "public" and p.made_for_kids is True
    assert p.tags == ["a", "b"] and p.category_id == "24" and p.language == "pt-BR"
    assert p.published_at == DT
    assert p.external_url == "https://youtu.be/abc" and p.uid and p.source == "imported"


def test_importacao_idempotente_e_nao_muda_existentes(session, world):
    seed_uploads(3)
    existing = make_pub(session, world, "v001")  # já publicado pela API
    start_run(session, world)
    run_all(session)
    assert [p.external_id for p in imported(session, world)] == ["v000", "v002"]
    kept = session.get(YoutubePublication, existing.id)
    assert kept.source == "api" and kept.title == "Original" and kept.content_id is not None
    # segunda sincronização: nada novo, nada duplicado
    start_run(session, world)
    run_all(session)
    assert [p.external_id for p in imported(session, world)] == ["v000", "v002"]
    n = session.scalar(select(func.count()).select_from(YoutubePublication).where(
        YoutubePublication.account_id == world["account"].id, YoutubePublication.external_id == "v001"))
    assert n == 1


def test_publisher_ignora_importado(session, world):
    p = YoutubePublication(uid=str(ULID()), content_id=None, source="imported", account_id=world["account"].id,
                           status="queued", approval="auto", attempts=0, title="x", privacy="unlisted",
                           external_id=None, created_at=DT, updated_at=DT)
    session.add(p)
    session.commit()
    assert _claim(session, "youtube", None) is None
    session.expire_all()
    assert session.get(YoutubePublication, p.id).status == "queued"


def test_listagem_mostra_importado_sem_conteudo(client, token, session, world):
    seed_uploads(1)
    start_run(session, world)
    run_all(session)
    r = client.get("/youtube/metrics/videos", headers=auth(token))
    assert r.status_code == 200
    (item,) = r.json()["items"]
    assert item["source"] == "imported" and item["content_uid"] is None and item["external_id"] == "v000"
