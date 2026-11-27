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
