"""Schemas do CRUD de remote assets (`/remote-assets`). Sem auth e sem escopo de marca."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

SLUG_PATTERN = r"^[a-z0-9]+(?:_[a-z0-9]+)*$"
Slug = Annotated[str, StringConstraints(pattern=SLUG_PATTERN, max_length=255)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=255)]
Url = Annotated[str, StringConstraints(pattern=r"^https?://\S+$", max_length=2000)]
MediaType = Literal["image", "video"]


def _lower(value: Any) -> Any:
    return value.lower() if isinstance(value, str) else value


Extension = Annotated[
    str,
    BeforeValidator(_lower),
    StringConstraints(pattern=r"^[a-z0-9]{1,10}$"),
]


def _reject_null(model: BaseModel, fields: tuple[str, ...]) -> None:
    for f in fields:
        if f in model.model_fields_set and getattr(model, f) is None:
            raise ValueError(f"{f} não aceita null")


class AssetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Slug
    name: Name
    description: str | None = None


class AssetPatch(BaseModel):
    """`slug` é imutável: enviá-lo no body é 422 (extra=forbid)."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    description: str | None = None

    @model_validator(mode="after")
    def _not_null(self):
        _reject_null(self, ("name",))
        return self


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    media_count: int
    media_valid: int


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_slug: str
    url: str
    type: str
    extension: str | None
    is_invalid: bool
    last_used: datetime | None
    created_at: datetime


class AssetDetail(AssetOut):
    media: list[MediaOut]


class MediaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: Url
    type: MediaType = "image"
    extension: Extension | None = None


class MediaPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: Url | None = None
    type: MediaType | None = None
    extension: Extension | None = None
    is_invalid: bool | None = None

    @model_validator(mode="after")
    def _not_null(self):
        _reject_null(self, ("url", "type", "is_invalid"))
        return self
