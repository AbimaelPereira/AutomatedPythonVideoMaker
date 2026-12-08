from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_NOW = text("CURRENT_TIMESTAMP(3)")


class YoutubeAccount(Base):
    __tablename__ = "app_brand_account_youtube"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("app_brands.id"))
    channel_id: Mapped[str] = mapped_column(String(64))
    channel_title: Mapped[str | None] = mapped_column(String(255))
    access_token: Mapped[str | None] = mapped_column(Text)  # Fernet
    refresh_token: Mapped[str | None] = mapped_column(Text)  # Fernet
    token_expires_at: Mapped[datetime | None]  # UTC
    default_privacy: Mapped[str] = mapped_column(String(20), server_default=text("'private'"))
    default_category_id: Mapped[str | None] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class InstagramAccount(Base):
    __tablename__ = "app_brand_account_instagram"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("app_brands.id"))
    ig_user_id: Mapped[str] = mapped_column(String(64))
    username: Mapped[str | None] = mapped_column(String(255))
    access_token: Mapped[str | None] = mapped_column(Text)  # Fernet
    token_expires_at: Mapped[datetime | None]  # UTC
    token_refreshed_at: Mapped[datetime | None]  # UTC
    publisher_synced_at: Mapped[datetime | None]  # UTC
    is_active: Mapped[bool] = mapped_column(server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class _PublicationColumns:
    """Colunas comuns. Todos os datetimes são UTC sem fuso."""

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(26))
    content_id: Mapped[int] = mapped_column(ForeignKey("app_contents.id"))
    thumbnail_content_id: Mapped[int | None] = mapped_column(ForeignKey("app_contents.id"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'waiting_content'"))
    approval: Mapped[str] = mapped_column(String(10), server_default=text("'required'"))  # required | auto
    scheduled_at: Mapped[datetime | None]
    approved_at: Mapped[datetime | None]
    published_at: Mapped[datetime | None]
    external_id: Mapped[str | None] = mapped_column(String(64))
    external_url: Mapped[str | None] = mapped_column(String(512))
    attempts: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    next_attempt_at: Mapped[datetime | None]  # backoff; em `uploading` é a trava do worker
    error: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class YoutubePublication(_PublicationColumns, Base):
    __tablename__ = "app_brand_account_youtube_publications"
    network = "youtube"

    content_id: Mapped[int | None] = mapped_column(ForeignKey("app_contents.id"))  # NULL = importado
    source: Mapped[str] = mapped_column(String(10), server_default=text("'api'"))  # api | imported
    account_id: Mapped[int] = mapped_column(ForeignKey("app_brand_account_youtube.id"))
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))
    category_id: Mapped[str | None] = mapped_column(String(10))
    privacy: Mapped[str] = mapped_column(String(10))
    made_for_kids: Mapped[bool] = mapped_column(server_default=text("0"))
    synthetic_media: Mapped[bool] = mapped_column(server_default=text("0"))
    language: Mapped[str | None] = mapped_column(String(10))
    playlist_id: Mapped[str | None] = mapped_column(String(64))
    notify_subscribers: Mapped[bool] = mapped_column(server_default=text("1"))
    upload_session_url: Mapped[str | None] = mapped_column(Text)  # prefixo `final:` = último bloco já enviado
    thumbnail_set_at: Mapped[datetime | None]


class InstagramPublication(_PublicationColumns, Base):
    __tablename__ = "app_brand_account_instagram_publications"
    network = "instagram"

    account_id: Mapped[int] = mapped_column(ForeignKey("app_brand_account_instagram.id"))
    media_type: Mapped[str] = mapped_column(String(10))
    caption: Mapped[str | None] = mapped_column(String(2200))
    share_to_feed: Mapped[bool] = mapped_column(server_default=text("1"))
    cover_offset_ms: Mapped[int | None]
    media_urls: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))
    remote_id: Mapped[str | None] = mapped_column(String(64))  # preenchido antes do POST /posts: pode estar lá
    sent_at: Mapped[datetime | None]  # POST /posts confirmado


MODELS = {"youtube": YoutubePublication, "instagram": InstagramPublication}
ACCOUNTS = {"youtube": YoutubeAccount, "instagram": InstagramAccount}
