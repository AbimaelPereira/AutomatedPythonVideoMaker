"""Pedidos e respostas de publicação."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer, model_validator

Privacy = Literal["public", "unlisted", "private"]
MediaType = Literal["reels", "image", "carousel", "story"]
Approval = Literal["required", "auto"]


def _no_angle(v: str) -> str:
    if "<" in v or ">" in v:
        raise ValueError("o YouTube não aceita `<` nem `>`")
    return v


def _tags(v: list[str]) -> list[str]:
    if any(not t.strip() for t in v) or sum(len(t) + 1 for t in v) > 500:
        raise ValueError("tags vazias ou acima de 500 caracteres no total")
    return v


Title = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(_no_angle)]
Description = Annotated[str, Field(max_length=5000), AfterValidator(_no_angle)]
Tags = Annotated[list[str], AfterValidator(_tags)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class YoutubeSpec(_Strict):
    account_id: int | None = None
    scheduled_at: AwareDatetime | None = None
    title: Title | None = None  # default: título do conteúdo
    description: Description | None = None
    tags: Tags | None = None
    category_id: str | None = Field(None, max_length=10)
    privacy: Privacy | None = None  # default: da conta
    made_for_kids: bool = False
    synthetic_media: bool = False
    language: str | None = Field(None, max_length=10)
    playlist_id: str | None = Field(None, max_length=64)
    notify_subscribers: bool = True
    thumbnail: str | None = "auto"  # "auto" | uid de filho image | null


class InstagramSpec(_Strict):
    account_id: int | None = None
    media_type: MediaType
    caption: str | None = Field(None, max_length=2200)
    scheduled_at: AwareDatetime | None = None
    share_to_feed: bool = True
    cover_offset_ms: int | None = Field(None, ge=0)


class PublishBlock(_Strict):
    approval: Approval = "required"
    youtube: YoutubeSpec | None = None
    instagram: InstagramSpec | None = None

    @model_validator(mode="after")
    def _some(self):
        if self.youtube is None and self.instagram is None:
            raise ValueError("informe `youtube` e/ou `instagram`")
        return self


class YoutubeCreate(YoutubeSpec):
    approval: Approval = "required"


class InstagramCreate(InstagramSpec):
    approval: Approval = "required"


class _Patch(_Strict):
    _NOT_NULL: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _nulls(self):
        bad = [f for f in self.model_fields_set if f in self._NOT_NULL and getattr(self, f) is None]
        if bad:
            raise ValueError(f"campos que não aceitam null: {', '.join(sorted(bad))}")
        return self


class YoutubePatch(_Patch):
    _NOT_NULL = ("account_id", "title", "privacy", "made_for_kids", "synthetic_media", "notify_subscribers")

    account_id: int | None = None
    scheduled_at: AwareDatetime | None = None
    title: Title | None = None
    description: Description | None = None
    tags: Tags | None = None
    category_id: str | None = Field(None, max_length=10)
    privacy: Privacy | None = None
    made_for_kids: bool | None = None
    synthetic_media: bool | None = None
    language: str | None = Field(None, max_length=10)
    playlist_id: str | None = Field(None, max_length=64)
    notify_subscribers: bool | None = None
    thumbnail: str | None = None


class InstagramPatch(_Patch):
    _NOT_NULL = ("account_id", "media_type", "share_to_feed")

    account_id: int | None = None
    media_type: MediaType | None = None
    caption: str | None = Field(None, max_length=2200)
    scheduled_at: AwareDatetime | None = None
    share_to_feed: bool | None = None
    cover_offset_ms: int | None = Field(None, ge=0)


class Release(_Strict):
    publications: list[str] | None = None  # vazio = todas


def _utc_iso(v: datetime | None) -> str | None:
    return None if v is None else v.replace(tzinfo=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


UtcOut = Annotated[datetime | None, PlainSerializer(_utc_iso, return_type=str | None)]


class _PublicationOut(BaseModel):
    uid: str
    network: str
    account_id: int
    content_uid: str | None  # NULL = vídeo importado (YouTube, source=imported)
    thumbnail_uid: str | None
    status: str
    approval: str
    scheduled_at: UtcOut
    approved_at: UtcOut
    published_at: UtcOut
    external_id: str | None
    external_url: str | None
    attempts: int
    error: str | None


class YoutubeOut(_PublicationOut):
    title: str
    description: str | None
    tags: list[str] | None
    category_id: str | None
    privacy: str
    made_for_kids: bool
    synthetic_media: bool
    language: str | None
    playlist_id: str | None
    notify_subscribers: bool
    thumbnail_set_at: UtcOut


class InstagramOut(_PublicationOut):
    media_type: str
    caption: str | None
    share_to_feed: bool
    cover_offset_ms: int | None
    media_urls: list[str] | None
    sent_at: UtcOut


class PublicationList(BaseModel):
    youtube: list[YoutubeOut]
    instagram: list[InstagramOut]


class PublicationSummary(BaseModel):
    network: str
    uid: str
    status: str
