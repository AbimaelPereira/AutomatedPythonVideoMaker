"""Métricas do YouTube: criar run de sincronização, listar vídeos e detalhar."""

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ulid import ULID

from app.brands.models import Brand
from app.contents.models import Content
from app.core.auth import Principal
from app.publications.models import YoutubeAccount, YoutubePublication
from app.publications.state import utcnow
from app.youtube_metrics.models import YoutubeMetricsSync, YoutubePublicationStats
from app.youtube_metrics.schemas import Metrics, SyncCreate, SyncOut, VideoDetailOut, VideoList, VideoOut, naive_utc

ACTIVE = ("pending", "running")
METRIC_FIELDS = tuple(Metrics.model_fields)
ORDERABLE = {"published_at": YoutubePublication.published_at, "duration_s": YoutubePublicationStats.duration_s,
             **{f: getattr(YoutubePublicationStats, f) for f in METRIC_FIELDS}}


def _422(msg: str) -> HTTPException:
    return HTTPException(422, msg)


def create_sync(session: Session, principal: Principal, body: SyncCreate) -> SyncOut:
    brand_id = principal.brand.id
    # serializa POSTs da mesma marca: trava a linha da marca antes do check do run ativo
    session.execute(select(Brand.id).where(Brand.id == brand_id).with_for_update()).one()
    if body.account_id is not None:
        found = session.scalar(select(YoutubeAccount.id).where(
            YoutubeAccount.id == body.account_id, YoutubeAccount.brand_id == brand_id,
            YoutubeAccount.is_active.is_(True)))
        if found is None:
            raise _422(f"youtube: conta {body.account_id} não existe, está inativa ou é de outra marca")
    if session.scalar(select(YoutubeMetricsSync.id).where(
            YoutubeMetricsSync.brand_id == brand_id, YoutubeMetricsSync.status.in_(ACTIVE))
            .limit(1).with_for_update()) is not None:
        raise HTTPException(409, "Já existe uma sincronização de métricas em andamento para a marca")
    run = YoutubeMetricsSync(uid=str(ULID()), brand_id=brand_id, account_id=body.account_id, status="pending",
                             processed=0, errors=0, created_at=utcnow())
    session.add(run)
    session.commit()
    return sync_out(run)


def sync_out(run: YoutubeMetricsSync) -> SyncOut:
    return SyncOut(uid=run.uid, status=run.status, account_id=run.account_id, total=run.total,
                   processed=run.processed, errors=run.errors, error=run.error, started_at=run.started_at,
                   finished_at=run.finished_at, created_at=run.created_at)


def get_sync(session: Session, principal: Principal, uid: str) -> SyncOut:
    run = session.scalar(select(YoutubeMetricsSync).where(
        YoutubeMetricsSync.uid == uid, YoutubeMetricsSync.brand_id == principal.brand.id))
    if run is None:
        raise HTTPException(404, "Sincronização não encontrada")
    return sync_out(run)


def _scope(cols, brand_id: int):
    """Publicações YouTube `published` da marca, com conteúdo e stats (LEFT: pode nunca ter sincronizado)."""
    return (select(*cols).select_from(YoutubePublication)
            .join(YoutubeAccount, YoutubeAccount.id == YoutubePublication.account_id)
            .outerjoin(Content, Content.id == YoutubePublication.content_id)
            .outerjoin(YoutubePublicationStats, YoutubePublicationStats.publication_id == YoutubePublication.id)
            .where(YoutubeAccount.brand_id == brand_id, YoutubePublication.status == "published",
                   YoutubePublication.external_id.is_not(None)))


def _video_out(pub: YoutubePublication, content_uid: str | None, stats: YoutubePublicationStats | None) -> VideoOut:
    def val(name):
        v = getattr(stats, name, None) if stats else None
        return float(v) if hasattr(v, "as_tuple") else v

    return VideoOut(
        uid=pub.uid, content_uid=content_uid, source=pub.source, account_id=pub.account_id, title=pub.title,
        external_id=pub.external_id, external_url=pub.external_url, published_at=pub.published_at,
        format=stats.format if stats else None, duration_s=stats.duration_s if stats else None,
        metrics=Metrics(**{f: val(f) for f in METRIC_FIELDS}),
        synced_at=stats.synced_at if stats else None, sync_error=stats.sync_error if stats else None)


def list_videos(session: Session, principal: Principal, *, channel: int | None, fmt: str | None,
                published_from: datetime | None, published_to: datetime | None, order_by: str, order: str,
                limit: int, offset: int) -> VideoList:
    if order_by not in ORDERABLE:
        raise _422(f"order_by inválido; use published_at ou uma métrica ({', '.join(ORDERABLE)})")
    conds = []
    if channel is not None:
        conds.append(YoutubePublication.account_id == channel)
    if fmt is not None:
        conds.append(YoutubePublicationStats.format == fmt)
    if (lo := naive_utc(published_from)) is not None:
        conds.append(YoutubePublication.published_at >= lo)
    if (hi := naive_utc(published_to)) is not None:
        conds.append(YoutubePublication.published_at <= hi)

    brand_id = principal.brand.id
    total = session.scalar(_scope([func.count(YoutubePublication.id)], brand_id).where(*conds))
    col = ORDERABLE[order_by]
    desc = order == "desc"
    direction = (lambda c: c.desc()) if desc else (lambda c: c.asc())
    q = (_scope([YoutubePublication, Content.uid, YoutubePublicationStats], brand_id).where(*conds)
         .order_by(col.is_(None).asc(), direction(col), direction(YoutubePublication.id))
         .limit(limit).offset(offset))
    items = [_video_out(p, cuid, s) for p, cuid, s in session.execute(q).all()]
    return VideoList(items=items, total=total or 0, limit=limit, offset=offset)


def get_video(session: Session, principal: Principal, pub_uid: str) -> VideoDetailOut:
    row = session.execute(_scope([YoutubePublication, Content.uid, YoutubePublicationStats], principal.brand.id)
                          .where(YoutubePublication.uid == pub_uid)).first()
    if row is None:
        raise HTTPException(404, "Vídeo não encontrado")
    pub, content_uid, stats = row
    base = _video_out(pub, content_uid, stats)
    return VideoDetailOut(**{f: getattr(base, f) for f in VideoOut.model_fields},
                          breakdowns=stats.breakdowns if stats else None)
