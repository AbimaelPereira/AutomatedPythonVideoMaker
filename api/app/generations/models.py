from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, ForeignKey, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AiGeneration(Base):
    """Chamada de IA: avulsa (`origin='avulsa'`, fila do worker) ou de conteúdo (`origin='content'`, registro)."""

    __tablename__ = "app_ai_generations"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(26))
    brand_id: Mapped[int] = mapped_column(ForeignKey("app_brands.id"))
    requested_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"))
    origin: Mapped[str] = mapped_column(String(20))
    content_id: Mapped[int | None] = mapped_column(ForeignKey("app_contents.id"))
    kind: Mapped[str] = mapped_column(String(10))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(100))
    model_used: Mapped[str | None] = mapped_column(String(100))
    prompt: Mapped[str] = mapped_column(Text)
    width: Mapped[int]
    height: Mapped[int]
    aspect_ratio: Mapped[str | None] = mapped_column(String(10))
    resolution: Mapped[str | None] = mapped_column(String(20))
    duration_ms: Mapped[int | None]
    params: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    storage_key: Mapped[str | None] = mapped_column(String(500))
    mime: Mapped[str | None] = mapped_column(String(60))
    size_bytes: Mapped[int | None]
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    expired_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("CURRENT_TIMESTAMP(3)"))
    updated_at: Mapped[datetime] = mapped_column(server_default=text("CURRENT_TIMESTAMP(3)"))


class AiGenerationQuota(Base):
    """Limite diário por (marca, modelo). Sem linha = sem limite; `daily_limit = 0` bloqueia."""

    __tablename__ = "app_ai_generation_quotas"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("app_brands.id"))
    model: Mapped[str] = mapped_column(String(100))
    daily_limit: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=text("CURRENT_TIMESTAMP(3)"))
    updated_at: Mapped[datetime] = mapped_column(server_default=text("CURRENT_TIMESTAMP(3)"))
