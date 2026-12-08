"""Pedidos e respostas das métricas do YouTube. Datetimes saem em UTC (sufixo Z)."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, PlainSerializer

from app.publications.schemas import _utc_iso

UtcOut = Annotated[datetime | None, PlainSerializer(_utc_iso, return_type=str | None)]

Format = Literal["short", "long"]
Order = Literal["asc", "desc"]


class SyncCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: int | None = None  # None = todas as contas ativas da marca


class SyncOut(BaseModel):
    uid: str
    status: str
    account_id: int | None
    total: int | None
    processed: int
    errors: int
    error: str | None
    started_at: UtcOut
    finished_at: UtcOut
    created_at: UtcOut


class Metrics(BaseModel):
    views: int | None = None
    engaged_views: int | None = None
    red_views: int | None = None
    likes: int | None = None
    dislikes: int | None = None
    comments: int | None = None
    shares: int | None = None
    estimated_minutes_watched: float | None = None
    average_view_duration_s: float | None = None
    average_view_percentage: float | None = None
    subscribers_gained: int | None = None
    subscribers_lost: int | None = None
    videos_added_to_playlists: int | None = None
    estimated_revenue: float | None = None
    estimated_ad_revenue: float | None = None
    gross_revenue: float | None = None
    cpm: float | None = None
    playback_based_cpm: float | None = None
    ad_impressions: int | None = None
    monetized_playbacks: int | None = None


class VideoOut(BaseModel):
    uid: str
    content_uid: str | None  # NULL = importado
    source: str  # api | imported
    account_id: int
    title: str
    external_id: str | None
    external_url: str | None
    published_at: UtcOut
    format: str | None
    duration_s: int | None
    metrics: Metrics
    synced_at: UtcOut
    sync_error: str | None


class VideoDetailOut(VideoOut):
    breakdowns: dict[str, Any] | None


class VideoList(BaseModel):
    items: list[VideoOut]
    total: int
    limit: int
    offset: int


def naive_utc(v: datetime | None) -> datetime | None:
    """Filtro de data: aware vira UTC naive; naive já é lido como UTC."""
    if v is None or v.tzinfo is None:
        return v
    return v.astimezone(UTC).replace(tzinfo=None)
