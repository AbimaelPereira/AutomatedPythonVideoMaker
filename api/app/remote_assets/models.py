from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RemoteAsset(Base):
    __tablename__ = "app_remote_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)  # default no banco: setado no insert
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)  # sem default no banco


class RemoteAssetMedia(Base):
    __tablename__ = "app_remote_assets_midia"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_asset: Mapped[int] = mapped_column(ForeignKey("app_remote_assets.id"))
    url: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(20))
    extension: Mapped[str | None] = mapped_column(String(20))
    is_invalid: Mapped[bool]
    last_used: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)  # default no banco: setado no insert
