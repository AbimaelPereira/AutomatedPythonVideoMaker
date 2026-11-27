"""Acesso às tabelas `app_remote_assets*` (seleção da mídia menos usada)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.remote_assets.models import RemoteAsset, RemoteAssetMedia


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

    def candidates(self, slug: str) -> list[Media]:
        """Mídias válidas, a menos usada primeiro (nunca usadas antes)."""
        q = _valid(slug).order_by(RemoteAssetMedia.last_used.asc(), RemoteAssetMedia.id.asc())
        return [Media(m.id, m.url, m.type, m.extension) for m in self.session.scalars(q)]

    def mark_invalid(self, media_id: int) -> None:
        m = self.session.get(RemoteAssetMedia, media_id)
        if m:
            m.is_invalid = True
            self.session.flush()

    def touch(self, media_id: int) -> None:
        m = self.session.get(RemoteAssetMedia, media_id)
        if m:
            m.last_used = datetime.now()
            self.session.flush()
