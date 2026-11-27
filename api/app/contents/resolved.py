"""Schema estrito do `resolved` por cena (docs/contracts/2026-11-27-prepare-resolved.md, seção 3.2).

Tudo que aponta para arquivo é uma `key` de storage que já existe quando o `resolved` é gravado.
O motor lê só isto: nenhuma decisão (merge, geração, escolha de mídia) fica para depois.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.contents.schemas import SubtitlePlacement, Tts, VisualPlacement

RESOLVED_VERSION = 1


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ROutput(_S):
    ratio: Literal["9:16", "16:9", "1:1", "4:5", "2:3"]
    quality: Literal["low", "medium", "high"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class KeyRef(_S):
    key: str = Field(min_length=1)


class RSubtitle(_S):
    enabled: bool
    font: KeyRef
    font_size: int = Field(gt=0)
    color: str
    highlight_color: str
    stroke_color: str
    stroke_width: int = Field(ge=0)
    placement: SubtitlePlacement


class RTransitions(_S):
    enabled: bool
    type: str
    duration: float = Field(ge=0)


class RSafeArea(_S):
    top: int = Field(ge=0)
    bottom: int = Field(ge=0)
    side: int = Field(ge=0)


class RPlacement(_S):
    safe_area: RSafeArea


class RBackgroundAudio(_S):
    key: str = Field(min_length=1)
    volume: float = Field(ge=0, le=1)


class RBackgroundVisual(_S):
    type: Literal["color", "image", "video", "ai", "remote_asset"]
    color: str | None = None
    key: str | None = None
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    duration_ms: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _shape(self):
        if self.type == "color":
            if not self.color or self.key is not None:
                raise ValueError("background.visual type=color exige `color` e não tem `key`")
        elif not self.key:
            raise ValueError(f"background.visual type={self.type} exige `key`")
        return self


class RBackground(_S):
    audio: RBackgroundAudio | None = None
    visual: RBackgroundVisual | None = None


class RVideoSettings(_S):
    tts: Tts | None = None
    subtitle: RSubtitle
    transitions: RTransitions
    placement: RPlacement
    background: RBackground


class RImageSettings(_S):
    placement: RPlacement
    background: RBackground

    @model_validator(mode="after")
    def _no_audio(self):
        if self.background.audio is not None:
            raise ValueError("background.audio não existe em type=image")
        return self


class Word(_S):
    word: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _order(self):
        if self.end_ms < self.start_ms:
            raise ValueError("word.end_ms < start_ms")
        return self


class RNarration(_S):
    text: str
    audio_key: str = Field(min_length=1)
    timestamps_key: str = Field(min_length=1)
    timestamps_source: Literal["native", "whisper"]
    words: list[Word]


class _ElBase(_S):
    placement: VisualPlacement | None = None


class _Timing(_S):
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, ge=0)
    animation: str | None = None


class _MediaFields(_S):
    type: Literal["image", "video"]
    source_type: Literal["image", "html", "icon", "ai", "remote_asset"]
    key: str = Field(min_length=1)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class _TextFields(_S):
    type: Literal["text_box"]
    text: str
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    background_color: str | None = None


class ResolvedMediaElement(_MediaFields, _Timing, _ElBase):
    pass


class ResolvedTextBox(_TextFields, _Timing, _ElBase):
    pass


class ResolvedImageMediaElement(_MediaFields, _ElBase):
    type: Literal["image", "video"]


class ResolvedImageTextBox(_TextFields, _ElBase):
    pass


class RMotion(_S):
    type: str
    intensity: float | None = None


class ResolvedVideoSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    duration_ms: int = Field(gt=0)
    narration: RNarration | None = None
    visual_elements: list[ResolvedMediaElement | ResolvedTextBox]
    motion: RMotion | None = None
    filters: list[str] | None = None


class ResolvedImageSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    visual_elements: list[ResolvedImageMediaElement | ResolvedImageTextBox]


class ResolvedVideoScene(_S):
    version: Literal[1] = RESOLVED_VERSION
    output: ROutput
    settings: RVideoSettings
    scene: ResolvedVideoSceneBody


class ResolvedImageScene(_S):
    version: Literal[1] = RESOLVED_VERSION
    output: ROutput
    settings: RImageSettings
    scene: ResolvedImageSceneBody


def validate_resolved(data: dict[str, Any], content_type: str) -> dict[str, Any]:
    """Valida e devolve o dict normalizado (JSON puro). Levanta `ValidationError` se inválido."""
    model = ResolvedImageScene if content_type == "image" else ResolvedVideoScene
    return model.model_validate(data).model_dump(mode="json")


def resolved_keys(data: dict[str, Any]) -> list[str]:
    """Todas as chaves de storage citadas no resolved (para conferir existência)."""
    keys: list[str] = []

    def walk(o: Any, parent: str | None = None):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("key", "audio_key", "timestamps_key") and isinstance(v, str):
                    keys.append(v)
                else:
                    walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, parent)

    walk(data)
    return keys
