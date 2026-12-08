"""Sincronização de métricas do YouTube: `tick(session)` processa uma volta do run ativo mais antigo.

Uma volta = até 50 publicações (cursor `last_publication_id`), tudo numa transação com o run travado
(`FOR UPDATE SKIP LOCKED`). Erro de um vídeo vira `sync_error` e segue; erro de conta (403 no Analytics,
conta desconectada) ou da Data API marca o run `failed`, sem tocar nos vídeos."""

import logging
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clients
from app.core.external import AuthRevoked, ExternalError
from app.publications.models import YoutubeAccount, YoutubePublication
from app.publications.state import RECONNECT, utcnow
from app.youtube_metrics.analytics import collect
from app.youtube_metrics.imports import import_recent
from app.youtube_metrics.models import YoutubeMetricsSync, YoutubePublicationStats
from worker import publish_youtube

log = logging.getLogger(__name__)

BATCH = 50
ACTIVE = ("pending", "running")
FLOOR = date(2005, 1, 1)  # início da janela só se faltar published_at (não deveria acontecer)


def _claim(session: Session) -> YoutubeMetricsSync | None:
    q = (select(YoutubeMetricsSync).where(YoutubeMetricsSync.status.in_(ACTIVE))
         .order_by(YoutubeMetricsSync.created_at, YoutubeMetricsSync.id).limit(1)
         .with_for_update(skip_locked=True).execution_options(populate_existing=True))
    return session.scalar(q)


def _eligible(run: YoutubeMetricsSync, *cols):
    q = (select(*cols).select_from(YoutubePublication)
         .join(YoutubeAccount, YoutubeAccount.id == YoutubePublication.account_id)
         .where(YoutubePublication.status == "published", YoutubePublication.external_id.is_not(None),
                YoutubeAccount.brand_id == run.brand_id, YoutubeAccount.is_active.is_(True)))
    if run.account_id is not None:
        q = q.where(YoutubePublication.account_id == run.account_id)
    return q


def _accounts(session: Session, run: YoutubeMetricsSync) -> list[YoutubeAccount]:
    q = select(YoutubeAccount).where(YoutubeAccount.brand_id == run.brand_id, YoutubeAccount.is_active.is_(True))
    if run.account_id is not None:
        q = q.where(YoutubeAccount.id == run.account_id)
    return list(session.scalars(q.order_by(YoutubeAccount.id)).all())


def _import(session: Session, run: YoutubeMetricsSync) -> None:
    """Antes das publicações do run: traz os últimos vídeos de cada conta que a API não publicou."""
    for account in _accounts(session, run):
        import_recent(session, account, publish_youtube.access_token(session, account))


def _stats_row(session: Session, pub: YoutubePublication) -> YoutubePublicationStats:
    row = session.scalar(select(YoutubePublicationStats).where(YoutubePublicationStats.publication_id == pub.id))
    if row is None:
        row = YoutubePublicationStats(publication_id=pub.id)
        session.add(row)
    return row


def _save_ok(session: Session, pub: YoutubePublication, data: dict) -> None:
    row = _stats_row(session, pub)
    for key, value in data.items():
        setattr(row, key, value)
    row.synced_at = utcnow()
    row.sync_error = None


def _save_error(session: Session, pub: YoutubePublication, e: Exception) -> None:
    _stats_row(session, pub).sync_error = f"{type(e).__name__}: {e}"[:2000]


def _process(session: Session, run: YoutubeMetricsSync, batch: list[YoutubePublication]) -> int:
    """Grava os stats do lote; devolve quantos vídeos ficaram com erro."""
    api = clients.youtube()
    today = utcnow().date()
    by_account: dict[int, list[YoutubePublication]] = {}
    for p in batch:
        by_account.setdefault(p.account_id, []).append(p)
    errors = 0
    for account_id, pubs in by_account.items():
        account = session.get(YoutubeAccount, account_id)
        token = publish_youtube.access_token(session, account)
        details = api.video_details(token, [p.external_id for p in pubs])  # lote <= 50
        for p in pubs:
            start = p.published_at.date() if p.published_at else FLOOR
            try:
                detail = details.get(p.external_id)
                if detail is None:
                    raise ExternalError("youtube: vídeo não encontrado na Data API")
                data = collect(api, token, p.external_id, start, today, detail["duration_s"])
            except AuthRevoked:
                raise
            except ExternalError as e:
                if e.status in (401, 403):  # token inválido ou sem escopo de Analytics: a conta inteira falha
                    raise
                _save_error(session, p, e)
                errors += 1
                continue
            except Exception as e:  # noqa: BLE001  (erro deste vídeo só)
                _save_error(session, p, e)
                errors += 1
                continue
            _save_ok(session, p, data)
    return errors


def _fail(session: Session, run_id: int, e: Exception) -> None:
    run = session.get(YoutubeMetricsSync, run_id, populate_existing=True)
    msg = f"{type(e).__name__}: {e}"
    if isinstance(e, AuthRevoked):
        msg = f"{RECONNECT} (youtube-connect): {e}"
    run.status = "failed"
    run.error = msg[:2000]
    run.finished_at = utcnow()
    session.commit()
    log.warning("sincronização de métricas %s falhou: %s", run.uid, msg)


def tick(session: Session) -> bool:
    """Uma volta. True = havia run ativo (há mais trabalho sem esperar). Nunca levanta."""
    run = _claim(session)
    if run is None:
        session.rollback()
        return False
    run_id = run.id
    try:
        if run.status == "pending":
            run.status = "running"
            run.started_at = utcnow()
        if run.total is None:  # primeira volta do run
            _import(session, run)
            run.total = session.scalar(select(func.count()).select_from(_eligible(run, YoutubePublication.id).subquery()))
        cursor = run.last_publication_id or 0
        batch = session.scalars(_eligible(run, YoutubePublication).where(YoutubePublication.id > cursor)
                                .order_by(YoutubePublication.id).limit(BATCH)).all()
        if not batch:
            run.status = "done"
            run.finished_at = utcnow()
        else:
            run.errors += _process(session, run, batch)
            run.processed += len(batch)
            run.last_publication_id = batch[-1].id
        session.commit()
    except Exception as e:  # noqa: BLE001
        session.rollback()
        _fail(session, run_id, e)
    return True
