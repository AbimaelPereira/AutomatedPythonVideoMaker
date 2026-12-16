"""Geração IA avulsa (`/generations`). Contrato: docs/api-generations.md."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.contents.schemas import AI_IMAGE_PROVIDERS, AI_VIDEO_PROVIDERS

GenKind = Literal["image", "video"]
GenStatus = Literal["pending", "running", "done", "failed", "expired"]
DEFAULT_PROVIDER = {"image": "pollinations", "video": "pollinations"}
PROVIDERS = {"image": AI_IMAGE_PROVIDERS, "video": AI_VIDEO_PROVIDERS}


class GenerationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: GenKind
    provider: str | None = None
    prompt: str = Field(min_length=1, max_length=4000)
    width: int = Field(ge=16, le=4096)
    height: int = Field(ge=16, le=4096)
    params: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _provider(self):
        ok = PROVIDERS[self.kind]
        if self.provider is None:
            self.provider = DEFAULT_PROVIDER[self.kind]
        elif self.provider not in ok:
            raise ValueError(f"provider `{self.provider}` inválido para {self.kind} (use {', '.join(ok)})")
        if not self.prompt.strip():
            raise ValueError("prompt vazio")
        return self


class GenerationOut(BaseModel):
    uid: str
    origin: Literal["avulsa", "content"]
    content_uid: str | None
    kind: GenKind
    provider: str
    model: str | None
    model_used: str | None
    prompt: str
    width: int
    height: int
    duration_ms: int | None
    status: GenStatus
    error: str | None
    cost_usd: Decimal | None
    file_url: str | None
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    expired_at: datetime | None


class GenerationList(BaseModel):
    items: list[GenerationOut]
    total: int
    limit: int
    offset: int
