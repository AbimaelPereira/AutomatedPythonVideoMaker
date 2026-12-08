from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_NOW = text("CURRENT_TIMESTAMP(3)")


class YoutubePublicationStats(Base):
    """Última sincronização de uma publicação (1 linha por publicação; sempre UPDATE)."""

    __tablename__ = "app_brand_account_youtube_publication_stats"

    id: Mapped[int] = mapped_column(primary_key=True)
    publication_id: Mapped[int] = mapped_column(ForeignKey("app_brand_account_youtube_publications.id"))
    duration_s: Mapped[int | None]
    format: Mapped[str | None] = mapped_column(String(10))  # short | long | NULL = nunca sincronizado
    views: Mapped[int | None] = mapped_column(BigInteger)
    engaged_views: Mapped[int | None] = mapped_column(BigInteger)
    red_views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    dislikes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)
    shares: Mapped[int | None] = mapped_column(BigInteger)
    estimated_minutes_watched: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    average_view_duration_s: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    average_view_percentage: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    subscribers_gained: Mapped[int | None]
    subscribers_lost: Mapped[int | None]
    videos_added_to_playlists: Mapped[int | None]
    estimated_revenue: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    estimated_ad_revenue: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    gross_revenue: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    cpm: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    playback_based_cpm: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    ad_impressions: Mapped[int | None] = mapped_column(BigInteger)
    monetized_playbacks: Mapped[int | None] = mapped_column(BigInteger)
    breakdowns: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    synced_at: Mapped[datetime | None]  # UTC; última sincronização bem-sucedida
    sync_error: Mapped[str | None] = mapped_column(Text)  # última tentativa; NULL = ok
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class YoutubeMetricsSync(Base):
    """Execução manual de sincronização de métricas por marca."""

    __tablename__ = "app_youtube_metrics_syncs"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(26))
    brand_id: Mapped[int] = mapped_column(ForeignKey("app_brands.id"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("app_brand_account_youtube.id"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    total: Mapped[int | None]
    processed: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    errors: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    last_publication_id: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
