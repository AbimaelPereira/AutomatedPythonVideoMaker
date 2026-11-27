"""Schema estrito do `resolved` por cena (docs/contracts/2026-11-27-prepare-resolved.md, seção 3.2).

Tudo que aponta para arquivo é uma `key` de storage que já existe quando o `resolved` é gravado.
O motor lê só isto: nenhuma decisão (merge, geração, escolha de mídia) fica para depois.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.contents.schemas import SubtitlePlacement, Tts, VisualPlacement

# 2: subtitle.style e subtitle.max_words obrigatórios (A1). resolved v1 não valida mais: re-prepare.
RESOLVED_VERSION = 2


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ROutput(_S):
    ratio: Literal["9:16", "16:9", "1:1", "4:5", "2:3"]
    quality: Literal["low", "medium", "high"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class KeyRef(_S):
    key: str = Field(min_length=1)


class RShadow(_S):
    color: str
    opacity: float = Field(ge=0, le=1)
    blur: int = Field(ge=0)
    offset: tuple[int, int]


class RSubtitle(_S):
    enabled: bool
    font: KeyRef
    font_size: int = Field(gt=0)
    color: str
    highlight_color: str
    stroke_color: str
    stroke_width: int = Field(ge=0)
    style: Literal["classic", "karaoke"]
    max_words: int = Field(ge=1, le=12)
    placement: SubtitlePlacement
    shadow: RShadow | None = None


class RTransitions(_S):
    enabled: bool
    type: str
    duration: float = Field(ge=0)
    # Lados em que a transição de cor vale (false = coberto por emenda). Só emitidos com junction ligada.
    in_: bool = Field(True, alias="in")
    out: bool = True


class RJunction(_S):
    """Emenda da cena: `type` = emenda de saída (N -> N+1); `*_frames` = overlap efetivo de cada lado (0 ou `frames`)."""

    type: str
    frames: int = Field(ge=0)
    in_frames: int = Field(ge=0)
    out_frames: int = Field(ge=0)


class RSafeArea(_S):
    top: int = Field(ge=0)
    bottom: int = Field(ge=0)
    side: int = Field(ge=0)


class RPlacement(_S):
    safe_area: RSafeArea


class RBackgroundAudio(_S):
    key: str = Field(min_length=1)
    volume: float = Field(ge=0, le=1)
    scope: Literal["scene", "chapter", "content"]
    group: str = Field(min_length=1)  # s{position} | c{chapter_position} | content
    strategy: Literal["loop", "playlist"] = "loop"
    tracks: list[str] | None = None  # só playlist; tracks[0] == key

    @model_validator(mode="after")
    def _tracks(self):
        if self.strategy == "playlist":
            if not self.tracks or self.tracks[0] != self.key:
                raise ValueError("background.audio playlist exige `tracks` começando por `key`")
        elif self.tracks is not None:
            raise ValueError("`tracks` só existe em strategy=playlist")
        return self


class RDucking(_S):
    enabled: bool
    amount_db: float = Field(ge=0, le=40)
    attack_ms: int = Field(ge=0)
    release_ms: int = Field(ge=0)
    merge_gap_ms: int = Field(ge=0)


class RAudio(_S):
    ducking: RDucking
    music_crossfade_ms: int = Field(ge=0)


class RSegment(_S):
    key: str = Field(min_length=1)
    kind: Literal["video", "image"]
    start_ms: int = Field(ge=0)  # ponto de entrada no arquivo (0 para imagem)
    duration_ms: int = Field(gt=0)  # tempo na cena
    loop: bool = False  # arquivo curto repetido até duration_ms
    width: int = Field(gt=0)
    height: int = Field(gt=0)


def segments_total(segments: list[RSegment]) -> int:
    return sum(s.duration_ms for s in segments)


def element_target_ms(start: float, end: float | None, duration_ms: int) -> int:
    """Janela de um elemento na cena (ms): `(end ou duração da cena) - start`."""
    return int(round((end * 1000 if end is not None else duration_ms) - start * 1000))


class RBackgroundVisual(_S):
    type: Literal["color", "image", "video", "ai", "remote_asset", "directory"]
    color: str | None = None
    key: str | None = None
    source: str | None = None  # directory: pasta de origem
    segments: list[RSegment] | None = None  # directory
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    duration_ms: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _shape(self):
        if self.type == "color":
            if not self.color or self.key is not None:
                raise ValueError("background.visual type=color exige `color` e não tem `key`")
        elif self.type == "directory":
            if not self.segments or not self.source or self.key is not None:
                raise ValueError("background.visual type=directory exige `source` e `segments`, sem `key`")
        elif not self.key:
            raise ValueError(f"background.visual type={self.type} exige `key`")
        if self.type != "directory" and (self.segments is not None or self.source is not None):
            raise ValueError("`segments`/`source` só existem em type=directory")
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
    audio: RAudio
    junction: RJunction | None = None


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


class RAnimation(_S):
    """`in`/`out`: nome do catálogo do motor (ex.: fade, zoom, pop, slide_up) ou null."""

    in_: str | None = Field(None, alias="in")
    out: str | None = None
    duration_ms: int = Field(gt=0)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RMotion(_S):
    type: str
    intensity: float | None = None


class _Timing(_S):
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, ge=0)
    animation: RAnimation | None = None
    motion: RMotion | None = None


class _MediaFields(_S):
    type: Literal["image", "video"]
    source_type: Literal["image", "html", "icon", "ai", "remote_asset", "directory"]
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
    padding: int = Field(24, ge=0)
    radius: int = Field(16, ge=0)
    align: Literal["left", "center", "right"] = "center"
    stroke_color: str | None = None
    stroke_width: int = Field(0, ge=0)


class ResolvedMediaElement(_MediaFields, _Timing, _ElBase):
    pass


class ResolvedDirectoryElement(_Timing, _ElBase):
    """Elemento `directory` de vídeo: plano de segmentos que cobre a janela do elemento."""

    type: Literal["directory"]
    source: str = Field(min_length=1)
    segments: list[RSegment] = Field(min_length=1)


class ResolvedTextBox(_TextFields, _Timing, _ElBase):
    pass


class ResolvedImageMediaElement(_MediaFields, _ElBase):
    type: Literal["image", "video"]


class ResolvedImageTextBox(_TextFields, _ElBase):
    pass


class RSfx(_S):
    key: str = Field(min_length=1)
    volume: float = Field(ge=0, le=1)
    start_ms: int  # relativo à cena; pode ser < 0 ou > duration_ms
    anchor: Literal["ms", "word", "transition_in", "transition_out"]


class ResolvedVideoSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    duration_ms: int = Field(gt=0)
    narration: RNarration | None = None
    visual_elements: list[ResolvedMediaElement | ResolvedDirectoryElement | ResolvedTextBox]
    sfx: list[RSfx] = Field(default_factory=list)
    motion: RMotion | None = None
    filters: list[str] | None = None


class ResolvedImageSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    visual_elements: list[ResolvedImageMediaElement | ResolvedImageTextBox]


class ResolvedVideoScene(_S):
    version: Literal[2] = RESOLVED_VERSION
    output: ROutput
    settings: RVideoSettings
    scene: ResolvedVideoSceneBody

    @model_validator(mode="after")
    def _segments_cobrem(self):
        dur = self.scene.duration_ms
        v = self.settings.background.visual
        if v is not None and v.type == "directory" and segments_total(v.segments) != dur:
            raise ValueError(f"background.visual.segments soma {segments_total(v.segments)} ms, esperado {dur}")
        for i, el in enumerate(self.scene.visual_elements):
            if el.type == "directory":
                want = element_target_ms(el.start, el.end, dur)
                if segments_total(el.segments) != want:
                    raise ValueError(
                        f"visual_elements[{i}].segments soma {segments_total(el.segments)} ms, esperado {want}")
        return self


class ResolvedImageScene(_S):
    version: Literal[2] = RESOLVED_VERSION
    output: ROutput
    settings: RImageSettings
    scene: ResolvedImageSceneBody


def validate_resolved(data: dict[str, Any], content_type: str) -> dict[str, Any]:
    """Valida e devolve o dict normalizado (JSON puro). Levanta `ValidationError` se inválido."""
    model = ResolvedImageScene if content_type == "image" else ResolvedVideoScene
    return model.model_validate(data).model_dump(mode="json", by_alias=True)


def resolved_keys(data: dict[str, Any]) -> list[str]:
    """Todas as chaves de storage citadas no resolved (para conferir existência)."""
    keys: list[str] = []

    def walk(o: Any, parent: str | None = None):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("key", "audio_key", "timestamps_key") and isinstance(v, str):
                    keys.append(v)
                elif k == "tracks" and isinstance(v, list):
                    keys.extend(t for t in v if isinstance(t, str))
                else:
                    walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, parent)

    walk(data)
    return keys
