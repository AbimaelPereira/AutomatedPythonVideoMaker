"""Acesso às tabelas `app_remote_assets*` (seleção da mídia menos usada)."""

from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.remote_assets.models import RemoteAsset, RemoteAssetMedia
from app.remote_assets.schemas import AssetDetail, AssetIn, AssetOut, AssetPatch, MediaIn, MediaOut, MediaPatch


@dataclass
class Media:
    id: int
    url: str
    type: str
    extension: str | None


def _valid(slug: str):
    return (
        select(RemoteAssetMedia)
        .join(RemoteAsset, RemoteAsset.id == RemoteAssetMedia.id_asset)
        .where(RemoteAsset.slug == slug, RemoteAssetMedia.is_invalid.is_(False))
    )


def slug_has_media(session: Session, slug: str) -> bool:
    return session.scalars(_valid(slug).limit(1)).first() is not None


class SqlRemoteAssets:
    """Repositório usado por `generators.remote_asset` (o gerador não conhece Session)."""

    def __init__(self, session: Session):
        self.session = session

    def candidates(self, slug: str, exclude: frozenset[int] = frozenset()) -> list[Media]:
        """Mídias válidas, a menos usada primeiro (nunca usadas antes). Ids em `exclude` vão para o fim."""
        q = _valid(slug).order_by(RemoteAssetMedia.last_used.asc(), RemoteAssetMedia.id.asc())
        medias = [Media(m.id, m.url, m.type, m.extension) for m in self.session.scalars(q)]
        return [m for m in medias if m.id not in exclude] + [m for m in medias if m.id in exclude]

    def _write(self, media_id: int, **values) -> None:
        """Commit independente do job: sobrevive ao rollback do worker quando o prepare falha
        (senão o retry tentaria de novo as mesmas URLs quebradas). Em produção o bind é o engine
        (transação própria); em teste é a conexão do teste (savepoint)."""
        with Session(bind=self.session.get_bind(), join_transaction_mode="create_savepoint") as s:
            m = s.get(RemoteAssetMedia, media_id)
            if m:
                for k, v in values.items():
                    setattr(m, k, v)
                s.commit()

    def mark_invalid(self, media_id: int) -> None:
        self._write(media_id, is_invalid=True)

    def touch(self, media_id: int) -> None:
        self._write(media_id, last_used=datetime.now())


# ---------------------------------------------------------------- CRUD (`/remote-assets`)


def _counts(session: Session, asset_ids: list[int]) -> dict[int, tuple[int, int]]:
    """id_asset -> (mídias total, mídias válidas)."""
    if not asset_ids:
        return {}
    q = (
        select(
            RemoteAssetMedia.id_asset,
            func.count(RemoteAssetMedia.id),
            func.sum(case((RemoteAssetMedia.is_invalid.is_(False), 1), else_=0)),
        )
        .where(RemoteAssetMedia.id_asset.in_(asset_ids))
        .group_by(RemoteAssetMedia.id_asset)
    )
    return {aid: (int(total), int(valid or 0)) for aid, total, valid in session.execute(q)}


def _asset_out(asset: RemoteAsset, counts: tuple[int, int] = (0, 0)) -> AssetOut:
    return AssetOut(
        id=asset.id,
        slug=asset.slug,
        name=asset.name,
        description=asset.description,
        created_at=asset.created_at,
        updated_at=asset.updated_at,
        media_count=counts[0],
        media_valid=counts[1],
    )


def _media_out(media: RemoteAssetMedia, slug: str) -> MediaOut:
    return MediaOut(
        id=media.id,
        asset_slug=slug,
        url=media.url,
        type=media.type,
        extension=media.extension,
        is_invalid=media.is_invalid,
        last_used=media.last_used,
        created_at=media.created_at,
    )


def _get_asset_row(session: Session, slug: str) -> RemoteAsset:
    asset = session.scalars(select(RemoteAsset).where(RemoteAsset.slug == slug)).first()
    if asset is None:
        raise HTTPException(404, "Remote asset não encontrado")
    return asset


def _get_media_row(session: Session, asset: RemoteAsset, media_id: int) -> RemoteAssetMedia:
    media = session.get(RemoteAssetMedia, media_id)
    if media is None or media.id_asset != asset.id:
        raise HTTPException(404, "Mídia não encontrada")
    return media


def _touch(asset: RemoteAsset) -> None:
    asset.updated_at = datetime.now()


def _commit(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Slug já existe")


def list_assets(session: Session, q: str | None = None) -> list[AssetOut]:
    stmt = select(RemoteAsset).order_by(RemoteAsset.slug.asc())
    if q:
        stmt = stmt.where(RemoteAsset.slug.contains(q, autoescape=True) | RemoteAsset.name.contains(q, autoescape=True))
    assets = list(session.scalars(stmt))
    counts = _counts(session, [a.id for a in assets])
    return [_asset_out(a, counts.get(a.id, (0, 0))) for a in assets]


def _detail(session: Session, asset: RemoteAsset) -> AssetDetail:
    counts = _counts(session, [asset.id])
    media = list(session.scalars(select(RemoteAssetMedia).where(RemoteAssetMedia.id_asset == asset.id).order_by(RemoteAssetMedia.id)))
    return AssetDetail(**_asset_out(asset, counts.get(asset.id, (0, 0))).model_dump(), media=[_media_out(m, asset.slug) for m in media])


def create_asset(session: Session, body: AssetIn) -> AssetDetail:
    if session.scalars(select(RemoteAsset.id).where(RemoteAsset.slug == body.slug)).first() is not None:
        raise HTTPException(409, "Slug já existe")
    now = datetime.now()
    asset = RemoteAsset(slug=body.slug, name=body.name, description=body.description, created_at=now, updated_at=now)
    session.add(asset)
    _commit(session)
    return _detail(session, asset)


def get_asset(session: Session, slug: str) -> AssetDetail:
    return _detail(session, _get_asset_row(session, slug))


def update_asset(session: Session, slug: str, body: AssetPatch) -> AssetDetail:
    asset = _get_asset_row(session, slug)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(asset, k, v)
    _touch(asset)
    _commit(session)
    return _detail(session, asset)


def delete_asset(session: Session, slug: str) -> None:
    asset = _get_asset_row(session, slug)
    session.delete(asset)  # mídias saem por ON DELETE CASCADE
    session.commit()


def list_media(session: Session, slug: str) -> list[MediaOut]:
    asset = _get_asset_row(session, slug)
    rows = session.scalars(select(RemoteAssetMedia).where(RemoteAssetMedia.id_asset == asset.id).order_by(RemoteAssetMedia.id))
    return [_media_out(m, asset.slug) for m in rows]


def create_media(session: Session, slug: str, body: MediaIn) -> MediaOut:
    asset = _get_asset_row(session, slug)
    media = RemoteAssetMedia(
        id_asset=asset.id,
        url=body.url,
        type=body.type,
        extension=body.extension,
        is_invalid=False,
        last_used=None,
        created_at=datetime.now(),
    )
    session.add(media)
    _touch(asset)
    session.commit()
    return _media_out(media, asset.slug)


def get_media(session: Session, slug: str, media_id: int) -> MediaOut:
    asset = _get_asset_row(session, slug)
    return _media_out(_get_media_row(session, asset, media_id), asset.slug)


def update_media(session: Session, slug: str, media_id: int, body: MediaPatch) -> MediaOut:
    asset = _get_asset_row(session, slug)
    media = _get_media_row(session, asset, media_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(media, k, v)
    _touch(asset)
    session.commit()
    return _media_out(media, asset.slug)


def delete_media(session: Session, slug: str, media_id: int) -> None:
    asset = _get_asset_row(session, slug)
    media = _get_media_row(session, asset, media_id)
    session.delete(media)
    _touch(asset)
    session.commit()
