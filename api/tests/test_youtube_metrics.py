"""Métricas do YouTube: runs de sincronização, worker e listagem/detalhe. Fakes Google (sem rede).

Marca `default` (seed). Outra marca só é usada como dona de uma conta (nenhuma marca é criada)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from ulid import ULID

from app.contents.models import Content
from app.core import crypto, fakes
from app.core.config import settings
from app.core.external import AuthRevoked, ExternalError
from app.core.google import SCOPES
from app.publications import state
from app.publications.models import YoutubeAccount, YoutubePublication
from app.youtube_metrics.models import YoutubeMetricsSync, YoutubePublicationStats
from tests.helpers import auth, default_brand
from worker.youtube_metrics import tick

OTHER_BRAND_ID = 620  # existente no seed de dev; só dona de uma conta de teste
DT = datetime(2026, 3, 1, 12, 0, 0)


@pytest.fixture(autouse=True)
def _fakes():
    assert settings.FAKE_PUBLISHERS
    fakes.reset()


@pytest.fixture
def world(session):
    """Só os dados do teste ficam ativos (tudo desfeito no rollback)."""
    brand = default_brand(session)
    session.execute(update(YoutubeMetricsSync).values(status="done"))
    session.execute(update(YoutubePublication).values(status="canceled"))
    acc = YoutubeAccount(brand_id=brand.id, channel_id=f"UC{ULID()}", access_token=crypto.encrypt("a"),
                         refresh_token=crypto.encrypt("r"), token_expires_at=state.utcnow() + timedelta(days=50),
                         default_privacy="unlisted", is_active=True)
    session.add(acc)
    session.commit()
    return {"brand": brand, "account": acc}


def make_pub(session, world, ext: str | None, published: datetime | None = DT, account=None, title="Vídeo"):
    account = account or world["account"]
    content = Content(uid=str(ULID()), brand_id=account.brand_id, title=title, type="video", request={},
                      status="rendered", output_key="x.mp4")
    session.add(content)
    session.flush()
    p = YoutubePublication(uid=str(ULID()), content_id=content.id, account_id=account.id, status="published",
                           approval="required", attempts=0, title=title, privacy="unlisted",
                           external_id=ext, external_url=f"https://youtu.be/{ext}" if ext else None,
                           published_at=published, created_at=state.utcnow(), updated_at=state.utcnow())
    session.add(p)
    session.commit()
    return p


def stats(session, pub):
    session.expire_all()
    return session.scalar(select(YoutubePublicationStats).where(YoutubePublicationStats.publication_id == pub.id))


def start_sync(client, token, body=None, status=201):
    r = client.post("/youtube/metrics/syncs", json=body or {}, headers=auth(token))
    assert r.status_code == status, r.text
    return r.json()


def run_all(session, max_ticks=50):
    for _ in range(max_ticks):
        if not tick(session):
            return
    raise AssertionError("worker não terminou")


def run_row(session, uid):
    session.expire_all()
    return session.scalar(select(YoutubeMetricsSync).where(YoutubeMetricsSync.uid == uid))


def analytics_totals(views: int) -> dict:
    return {"views": views, "engagedViews": views - 1, "redViews": 0, "likes": 3, "dislikes": 0, "comments": 1,
            "shares": 2, "estimatedMinutesWatched": 12.5, "averageViewDuration": 40.0,
            "averageViewPercentage": 55.5, "subscribersGained": 4, "subscribersLost": 1,
            "videosAddedToPlaylists": 0}


# ---------- SCOPES e POST/GET do run ----------


def test_scopes_contem_os_seis_escopos():
    assert len(SCOPES) == 6
    assert "https://www.googleapis.com/auth/yt-analytics-monetary.readonly" in SCOPES
    assert "https://www.googleapis.com/auth/yt-analytics.readonly" in SCOPES
    assert "https://www.googleapis.com/auth/youtube.readonly" in SCOPES


def test_post_cria_run_e_409_com_run_ativo(client, token, world):
    body = start_sync(client, token)
    assert body["status"] == "pending" and body["account_id"] is None
    assert body["processed"] == 0 and body["errors"] == 0
    start_sync(client, token, status=409)


def test_post_conta_inexistente_ou_inativa_422(client, token, session, world):
    start_sync(client, token, {"account_id": 999999999}, status=422)
    world["account"].is_active = False
    session.commit()
    start_sync(client, token, {"account_id": world["account"].id}, status=422)


def test_post_conta_de_outra_marca_422(client, token, session, world):
    other = YoutubeAccount(brand_id=OTHER_BRAND_ID, channel_id=f"UC{ULID()}", access_token=crypto.encrypt("a"),
                           refresh_token=crypto.encrypt("r"), token_expires_at=state.utcnow() + timedelta(days=50),
                           is_active=True)
    session.add(other)
    session.commit()
    start_sync(client, token, {"account_id": other.id}, status=422)


def test_get_sync_outra_marca_404(client, token, session, world):
    run = start_sync(client, token)
    assert client.get(f"/youtube/metrics/syncs/{run['uid']}", headers=auth(token)).status_code == 200
    stray = YoutubeMetricsSync(uid=str(ULID()), brand_id=OTHER_BRAND_ID, status="done", processed=0, errors=0,
                               created_at=state.utcnow())
    session.add(stray)
    session.commit()
    assert client.get(f"/youtube/metrics/syncs/{stray.uid}", headers=auth(token)).status_code == 404


# ---------- worker ----------


def test_worker_formato_pelo_duration_e_upsert(client, token, session, world):
    short = make_pub(session, world, "vS")
    edge = make_pub(session, world, "vE")
    long_ = make_pub(session, world, "vL")
    fakes.youtube.durations = {"vS": 60, "vE": 180, "vL": 181}
    for ext in ("vS", "vE", "vL"):
        fakes.youtube.totals[ext] = analytics_totals(10)
    run = start_sync(client, token)
    run_all(session)
    assert stats(session, short).format == "short"
    assert stats(session, edge).format == "short"
    assert stats(session, long_).format == "long"
    done = run_row(session, run["uid"])
    assert done.status == "done" and done.total == 3 and done.processed == 3 and done.errors == 0
    assert done.finished_at is not None

    # 2ª sincronização: mesma linha, valores atualizados
    fakes.youtube.totals["vS"] = analytics_totals(99)
    start_sync(client, token)
    run_all(session)
    rows = session.scalars(select(YoutubePublicationStats).where(YoutubePublicationStats.publication_id == short.id)).all()
    assert len(rows) == 1 and rows[0].views == 99


def test_monetario_vazio_grava_null(client, token, session, world):
    p = make_pub(session, world, "vM")
    fakes.youtube.durations = {"vM": 100}
    fakes.youtube.totals["vM"] = analytics_totals(5)
    start_sync(client, token)
    run_all(session)
    s = stats(session, p)
    assert s.estimated_revenue is None and s.monetized_playbacks is None and s.cpm is None
    assert s.views == 5 and s.synced_at is not None and s.sync_error is None


def test_erro_no_monetario_grava_base_e_null(client, token, session, world):
    p = make_pub(session, world, "vMe")
    fakes.youtube.durations = {"vMe": 100}
    fakes.youtube.totals["vMe"] = analytics_totals(7)
    fakes.youtube.errors["analytics_monetary"] = [ExternalError("youtube: HTTP 500: erro interno", 500)]
    run = start_sync(client, token)
    run_all(session)
    s = stats(session, p)
    assert s.views == 7 and s.synced_at is not None and s.sync_error is None
    assert s.estimated_revenue is None and s.monetized_playbacks is None
    done = run_row(session, run["uid"])
    assert done.status == "done" and done.errors == 0


def test_403_no_monetario_grava_video_sem_receita(client, token, session, world):
    p = make_pub(session, world, "vMe403")
    fakes.youtube.durations = {"vMe403": 100}
    fakes.youtube.errors["analytics_monetary"] = [ExternalError("youtube: HTTP 403: sem escopo", 403)]
    run = start_sync(client, token)
    run_all(session)
    assert run_row(session, run["uid"]).status == "done"
    st = session.scalar(select(YoutubePublicationStats).where(YoutubePublicationStats.publication_id == p.id))
    assert st.views is not None and st.estimated_revenue is None and st.sync_error is None


def test_erro_num_detalhamento_perde_so_ele(client, token, session, world):
    p = make_pub(session, world, "vSub")
    fakes.youtube.durations = {"vSub": 100}
    fakes.youtube.fail_dimensions["subscribedStatus"] = ExternalError("youtube: HTTP 500: erro interno", 500)
    run = start_sync(client, token)
    run_all(session)
    assert run_row(session, run["uid"]).status == "done"
    st = session.scalar(select(YoutubePublicationStats).where(YoutubePublicationStats.publication_id == p.id))
    assert st.sync_error is None and st.views is not None
    assert st.breakdowns["subscribed_status"] is None and st.breakdowns["devices"] is not None


def test_monetario_preenchido_grava_valor_como_veio(client, token, session, world):
    p = make_pub(session, world, "vR")
    fakes.youtube.durations = {"vR": 100}
    fakes.youtube.monetary["vR"] = {"estimatedRevenue": 1.2345, "estimatedAdRevenue": 1.0, "grossRevenue": 1.5,
                                    "cpm": 3.2, "playbackBasedCpm": 2.9, "adImpressions": 7,
                                    "monetizedPlaybacks": 6}
    start_sync(client, token)
    run_all(session)
    s = stats(session, p)
    assert s.estimated_revenue == Decimal("1.2345") and s.monetized_playbacks == 6 and s.ad_impressions == 7


def test_erro_de_um_video_nao_para_os_outros(client, token, session, world):
    ok = make_pub(session, world, "vOk")
    bad = make_pub(session, world, "vBad")
    fakes.youtube.durations = {"vOk": 30, "vBad": 30}
    fakes.youtube.totals["vOk"] = analytics_totals(8)
    fakes.youtube.fail_videos["vBad"] = ExternalError("youtube: HTTP 500: erro interno", 500)
    run = start_sync(client, token)
    run_all(session)
    assert stats(session, ok).sync_error is None and stats(session, ok).views == 8
    sb = stats(session, bad)
    assert sb.sync_error.startswith("ExternalError: ") and sb.synced_at is None
    done = run_row(session, run["uid"])
    assert done.status == "done" and done.errors == 1 and done.processed == 2


def test_video_fora_da_data_api_vira_sync_error(client, token, session, world):
    p = make_pub(session, world, "vSem")
    start_sync(client, token)
    run_all(session)
    assert "não encontrado" in stats(session, p).sync_error


def test_403_marca_run_failed(client, token, session, world):
    make_pub(session, world, "v403")
    fakes.youtube.durations = {"v403": 30}
    fakes.youtube.errors["analytics_report"] = [ExternalError("youtube: HTTP 403: sem escopo", 403)]
    run = start_sync(client, token)
    run_all(session)
    done = run_row(session, run["uid"])
    assert done.status == "failed" and "403" in done.error and done.finished_at is not None


def test_authrevoked_marca_run_failed(client, token, session, world):
    make_pub(session, world, "vAuth")
    fakes.youtube.errors["video_details"] = [AuthRevoked("youtube: invalid_grant", 400)]
    run = start_sync(client, token)
    run_all(session)
    done = run_row(session, run["uid"])
    assert done.status == "failed" and done.error.startswith("reconectar conta")


def test_breakdowns_limites(client, token, session, world):
    p = make_pub(session, world, "vB")
    fakes.youtube.durations = {"vB": 100}
    fakes.youtube.breakdowns["vB"] = {
        "elapsedVideoTimeRatio": [{"elapsedVideoTimeRatio": i / 100, "audienceWatchRatio": 0.5,
                                   "relativeRetentionPerformance": 0.1} for i in range(1, 121)],
        "insightTrafficSourceDetail": [{"insightTrafficSourceDetail": f"t{i}", "views": i,
                                        "estimatedMinutesWatched": 1.0} for i in range(40)],
        "country": [{"country": "BR", "views": 9, "averageViewPercentage": 50.0}],
    }
    start_sync(client, token)
    run_all(session)
    b = stats(session, p).breakdowns
    assert len(b["retention"]) == 100
    assert b["retention"][0] == {"ratio": 0.01, "audience_watch_ratio": 0.5, "relative_retention_performance": 0.1}
    assert len(b["search_terms"]) == 25
    assert b["search_terms"][0]["term"] == "t0"
    assert b["countries"] == [{"country": "BR", "views": 9, "average_view_percentage": 50.0}]
    assert b["traffic_sources"] == [] and set(b) == {
        "retention", "traffic_sources", "search_terms", "countries", "age_gender", "devices",
        "playback_locations", "subscribed_status", "sharing_services"}


# ---------- listagem e detalhe ----------


def seed_three(session, world):
    """A: short, 10 views, 2026-01-01 · B: long, 50 views, 2026-03-01 · C: nunca sincronizado."""
    a = make_pub(session, world, "lA", published=datetime(2026, 1, 1))
    b = make_pub(session, world, "lB", published=datetime(2026, 3, 1))
    c = make_pub(session, world, "lC", published=datetime(2026, 2, 1))
    session.add_all([
        YoutubePublicationStats(publication_id=a.id, duration_s=60, format="short", views=10,
                                synced_at=DT, estimated_revenue=Decimal("2.5000")),
        YoutubePublicationStats(publication_id=b.id, duration_s=600, format="long", views=50, synced_at=DT),
    ])
    session.commit()
    return a, b, c


def uids(body):
    return [i["uid"] for i in body["items"]]


def test_listagem_ordem_null_por_ultimo(client, token, session, world):
    a, b, c = seed_three(session, world)
    r = client.get("/youtube/metrics/videos", params={"order_by": "views"}, headers=auth(token)).json()
    assert uids(r) == [b.uid, a.uid, c.uid]
    assert r["total"] == 3 and r["limit"] == 50 and r["offset"] == 0
    r = client.get("/youtube/metrics/videos", params={"order_by": "views", "order": "asc"}, headers=auth(token)).json()
    assert uids(r) == [a.uid, b.uid, c.uid]
    r = client.get("/youtube/metrics/videos", params={"order_by": "estimated_revenue"}, headers=auth(token)).json()
    assert uids(r)[0] == a.uid and uids(r)[-1] in (b.uid, c.uid)
    assert r["items"][0]["metrics"]["estimated_revenue"] == 2.5


def test_listagem_filtros(client, token, session, world):
    a, b, c = seed_three(session, world)
    r = client.get("/youtube/metrics/videos", params={"format": "short"}, headers=auth(token)).json()
    assert uids(r) == [a.uid] and r["total"] == 1
    r = client.get("/youtube/metrics/videos", params={"channel": world["account"].id}, headers=auth(token)).json()
    assert r["total"] == 3
    r = client.get("/youtube/metrics/videos", params={"channel": 999999999}, headers=auth(token)).json()
    assert r["total"] == 0
    r = client.get("/youtube/metrics/videos", params={"published_from": "2026-01-15T00:00:00Z",
                                                      "published_to": "2026-02-15T00:00:00Z"}, headers=auth(token)).json()
    assert uids(r) == [c.uid]


def test_listagem_paginacao_e_422(client, token, session, world):
    a, b, c = seed_three(session, world)
    r = client.get("/youtube/metrics/videos", params={"order_by": "views", "limit": 1, "offset": 1},
                   headers=auth(token)).json()
    assert uids(r) == [a.uid] and r["total"] == 3 and r["limit"] == 1 and r["offset"] == 1
    assert client.get("/youtube/metrics/videos", params={"order_by": "uid"}, headers=auth(token)).status_code == 422
    assert client.get("/youtube/metrics/videos", params={"limit": 201}, headers=auth(token)).status_code == 422


def test_listagem_so_publicados_da_marca(client, token, session, world):
    a, b, c = seed_three(session, world)
    b.status = "scheduled"
    session.commit()
    r = client.get("/youtube/metrics/videos", headers=auth(token)).json()
    assert r["total"] == 2 and b.uid not in uids(r)


def test_detalhe_com_breakdowns_e_404(client, token, session, world):
    a, b, c = seed_three(session, world)
    r = client.get(f"/youtube/metrics/videos/{a.uid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["breakdowns"] is None and r.json()["metrics"]["views"] == 10
    s = stats(session, a)
    s.breakdowns = {"retention": [{"ratio": 0.5}]}
    session.commit()
    r = client.get(f"/youtube/metrics/videos/{a.uid}", headers=auth(token)).json()
    assert r["breakdowns"] == {"retention": [{"ratio": 0.5}]}
    assert client.get(f"/youtube/metrics/videos/{ULID()}", headers=auth(token)).status_code == 404
    other_acc = YoutubeAccount(brand_id=OTHER_BRAND_ID, channel_id=f"UC{ULID()}", access_token=crypto.encrypt("a"),
                               refresh_token=crypto.encrypt("r"), token_expires_at=state.utcnow(), is_active=True)
    session.add(other_acc)
    session.commit()
    other = make_pub(session, world, "lO", account=other_acc)
    assert client.get(f"/youtube/metrics/videos/{other.uid}", headers=auth(token)).status_code == 404
