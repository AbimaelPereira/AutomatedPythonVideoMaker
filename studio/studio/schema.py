"""Schema do `resolved` (cópia própria do studio; `extra="forbid"`).

Segue `api/app/contents/resolved.py` + contratos 2026-11-27-audio-ducking-sfx (3.2) e
2026-11-27-studio-v1 (3.4: subtitle.style / max_words). Recursos fora da V1 são aceitos aqui
e recusados depois por `check_supported` (erro 5), não por validação (erro 2).
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .errors import InvalidInput, Unsupported

Percent = Annotated[str, Field(pattern=r"^(100(\.0+)?|[1-9]?[0-9](\.[0-9]+)?)%$")]
Px = Annotated[int, Field(ge=0)]
AnchorX = Literal["left", "center", "right"] | Percent | Px
AnchorY = Literal["top", "center", "bottom"] | Percent | Px
Size = Percent | Annotated[int, Field(gt=0)]

SUPPORTED_MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down")


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VisualPlacement(_S):
    anchor: tuple[AnchorX, AnchorY] | None = None
    width: Size | None = None


class SubtitlePlacement(_S):
    anchor: tuple[AnchorX, AnchorY] | None = None
    region: Size | None = None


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
    style: Literal["classic", "karaoke"] = "classic"
    max_words: int = Field(3, ge=1, le=12)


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
    scope: Literal["scene", "chapter", "content"] | None = None
    group: str | None = None
    strategy: Literal["loop", "playlist"] | None = None
    tracks: list[str] | None = None


class RSegment(_S):
    key: str = Field(min_length=1)
    kind: Literal["video", "image"]
    start_ms: int = Field(0, ge=0)
    duration_ms: int = Field(gt=0)
    loop: bool = False
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)


class RBackgroundVisual(_S):
    type: Literal["color", "image", "video", "ai", "remote_asset", "directory"]
    color: str | None = None
    key: str | None = None
    source: str | None = None
    segments: list[RSegment] | None = None
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    duration_ms: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _shape(self):
        if self.type == "color":
            if not self.color or self.key is not None or self.segments:
                raise ValueError("background.visual type=color exige `color` e não tem `key`")
        elif self.type == "directory":
            if not self.segments or self.key is not None:
                raise ValueError("background.visual type=directory exige `segments` e não tem `key`")
        else:
            if not self.key or self.segments:
                raise ValueError(f"background.visual type={self.type} exige `key`")
        return self


class RBackground(_S):
    audio: RBackgroundAudio | None = None
    visual: RBackgroundVisual | None = None


class RDucking(_S):
    enabled: bool = False
    amount_db: float = Field(10, ge=0, le=40)
    attack_ms: int = Field(150, ge=0)
    release_ms: int = Field(400, ge=0)
    merge_gap_ms: int = Field(300, ge=0)


class RAudio(_S):
    ducking: RDucking = RDucking()
    music_crossfade_ms: int = Field(500, ge=0)


class RVideoSettings(_S):
    tts: dict[str, Any] | None = None
    subtitle: RSubtitle
    transitions: RTransitions
    placement: RPlacement
    background: RBackground
    audio: RAudio | None = None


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


class RSfx(_S):
    key: str = Field(min_length=1)
    volume: float = Field(1.0, ge=0, le=1)
    start_ms: int
    anchor: Literal["ms", "word", "transition_in", "transition_out"]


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


class _DirFields(_S):
    type: Literal["directory"]
    source: str | None = None
    segments: list[RSegment] = Field(min_length=1)


class ResolvedMediaElement(_MediaFields, _Timing, _ElBase):
    pass


class ResolvedTextBox(_TextFields, _Timing, _ElBase):
    pass


class ResolvedDirectoryElement(_DirFields, _Timing, _ElBase):
    pass


class ResolvedImageMediaElement(_MediaFields, _ElBase):
    pass


class ResolvedImageTextBox(_TextFields, _ElBase):
    pass


class ResolvedImageDirectoryElement(_DirFields, _ElBase):
    pass


class RMotion(_S):
    type: str
    intensity: float | None = None


class ResolvedVideoSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    duration_ms: int = Field(gt=0)
    narration: RNarration | None = None
    visual_elements: list[
        Annotated[
            ResolvedMediaElement | ResolvedTextBox | ResolvedDirectoryElement,
            Field(discriminator="type"),
        ]
    ]
    motion: RMotion | None = None
    filters: list[str] | None = None
    sfx: list[RSfx] = []


class ResolvedImageSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    visual_elements: list[
        Annotated[
            ResolvedImageMediaElement | ResolvedImageTextBox | ResolvedImageDirectoryElement,
            Field(discriminator="type"),
        ]
    ]


class ResolvedVideoScene(_S):
    version: Literal[2] = 2
    output: ROutput
    settings: RVideoSettings
    scene: ResolvedVideoSceneBody


class ResolvedImageScene(_S):
    version: Literal[2] = 2
    output: ROutput
    settings: RImageSettings
    scene: ResolvedImageSceneBody


Resolved = ResolvedVideoScene | ResolvedImageScene


def detect_kind(data: dict[str, Any]) -> str:
    scene = data.get("scene") if isinstance(data, dict) else None
    settings = data.get("settings") if isinstance(data, dict) else None
    if isinstance(scene, dict) and "duration_ms" in scene:
        return "video"
    if isinstance(settings, dict) and ("subtitle" in settings or "tts" in settings):
        return "video"
    return "image"


def parse_resolved(data: Any, kind: str | None = None) -> Resolved:
    if not isinstance(data, dict):
        raise InvalidInput("resolved deve ser um objeto JSON")
    kind = kind or detect_kind(data)
    model = ResolvedImageScene if kind == "image" else ResolvedVideoScene
    try:
        return model.model_validate(data)
    except ValidationError as e:
        errs = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6]
        )
        raise InvalidInput(f"resolved inválido: {errs}") from e


def check_supported(r: Resolved) -> None:
    """Recursos fora da V1 (contrato 3.5) -> erro 5."""
    for el in r.scene.visual_elements:
        if el.type != "image":
            raise Unsupported(f"visual_element type={el.type} (V2)")
        if getattr(el, "animation", None) is not None:
            raise Unsupported("visual_element.animation (V2)")
    if isinstance(r, ResolvedVideoScene):
        if r.scene.filters:
            raise Unsupported("scene.filters (V2)")
        t = r.settings.transitions
        if t.enabled and t.type != "fade":
            raise Unsupported(f"transitions.type={t.type} (V2)")
        m = r.scene.motion
        if m is not None and m.type not in SUPPORTED_MOTIONS:
            raise Unsupported(f"motion.type={m.type}")
