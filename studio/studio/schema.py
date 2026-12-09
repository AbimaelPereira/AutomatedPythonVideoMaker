"""Schema do `resolved` (cópia própria do studio; `extra="forbid"`).

Espelha `api/app/contents/resolved.py`. Recursos não suportados são aceitos aqui
e recusados depois por `check_supported` (erro 5), não por validação (erro 2).
"""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .errors import InvalidInput, Unsupported
from .geo.spec import MapScene

Percent = Annotated[str, Field(pattern=r"^(100(\.0+)?|[1-9]?[0-9](\.[0-9]+)?)%$")]
Px = Annotated[int, Field(ge=0)]
AnchorX = Literal["left", "center", "right"] | Percent | Px
AnchorY = Literal["top", "center", "bottom"] | Percent | Px
Size = Percent | Annotated[int, Field(gt=0)]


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


class RShadow(_S):
    color: str
    opacity: float = Field(ge=0, le=1)
    blur: float = Field(ge=0)
    offset: tuple[int, int]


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
    shadow: RShadow | None = None


class RTransitionEdge(_S):
    """Intro/outro contra cor."""
    type: str = "fade"
    frames: int = Field(ge=0)
    color: str = Field("black", pattern=r"^(#[0-9a-fA-F]{6}|[a-zA-Z]+)$")


class RTransitions(_S):
    """`type` governa a saída (N -> N+1); `out_frames` 0 ou T. O lado de entrada vem do executor."""
    type: str = "fade"
    frames: int = Field(0, ge=0)
    out_frames: int = Field(0, ge=0)
    flash_frames: int = Field(0, ge=0, le=2)
    intro: RTransitionEdge | None = None
    outro: RTransitionEdge | None = None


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


class RFocus(_S):
    x: float = Field(ge=0, le=1)  # centro do rosto, fração da largura da mídia original
    y: float = Field(ge=0, le=1)


class RSegment(_S):
    key: str = Field(min_length=1)
    kind: Literal["video", "image"]
    start_ms: int = Field(0, ge=0)
    duration_ms: int = Field(gt=0)
    loop: bool = False
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    focus: RFocus | None = None


class RBackgroundVisual(_S):
    type: Literal["color", "image", "video", "ai", "remote_asset", "directory"]
    color: str | None = None
    key: str | None = None
    source: str | None = None
    segments: list[RSegment] | None = None
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    duration_ms: int | None = Field(None, gt=0)
    focus: RFocus | None = None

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
    timestamps_key: str | None = None  # obsoleto: aceito e ignorado (palavras em `words`)
    timestamps_source: Literal["native", "whisper"]
    words: list[Word]


class RSfx(_S):
    key: str = Field(min_length=1)
    volume: float = Field(1.0, ge=0, le=1)
    start_ms: int
    anchor: Literal["ms", "word", "transition_in", "transition_out", "motion", "counter"]


class _ElBase(_S):
    placement: VisualPlacement | None = None


class RElAnimation(_S):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    in_: str | None = Field(None, alias="in")
    out: str | None = None
    duration_ms: int = Field(400, ge=0)


class RMotionPreset(_S):
    type: str
    intensity: float | None = None


_UNIT_RE = re.compile(r"^-?\d+(\.\d+)?(px|%|vw|vh)$")


class RKey(_S):
    t: float = Field(ge=0)
    v: float | str
    ease: str = "linear"

    @field_validator("v")
    @classmethod
    def _v(cls, v):
        if isinstance(v, str) and not _UNIT_RE.match(v):
            raise ValueError(f"valor de keyframe mal formado: {v!r}")
        return v


class RLoop(_S):
    period: float = Field(gt=0)
    from_: float = Field(0.0, ge=0, alias="from")
    to: float = Field(ge=0)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RTrack(_S):
    keys: list[RKey] = Field(min_length=1, max_length=24)
    loop: RLoop | None = None

    @model_validator(mode="after")
    def _order(self):
        ts = [k.t for k in self.keys]
        if any(b <= a for a, b in zip(ts, ts[1:])):
            raise ValueError("keyframes: t deve ser estritamente crescente")
        return self


class RTracks(_S):
    x: RTrack | None = None
    y: RTrack | None = None
    scale: RTrack | None = None
    zoom: RTrack | None = None
    rotation: RTrack | None = None
    opacity: RTrack | None = None
    blur: RTrack | None = None
    reveal_x: RTrack | None = None
    reveal_y: RTrack | None = None


class RVisible(_S):
    from_: float = Field(0.0, ge=0, alias="from")
    to: float = Field(ge=0)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RMotionTracks(_S):
    tracks: RTracks = RTracks()
    visible: RVisible | None = None


RMotion = RMotionPreset | RMotionTracks


class _Timing(_S):
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, ge=0)
    animation: RElAnimation | None = None
    motion: RMotion | None = None


class _MediaFields(_S):
    type: Literal["image", "video"]
    source_type: Literal["image", "html", "icon", "ai", "remote_asset"]
    key: str = Field(min_length=1)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


def _check_min_font(el):
    if el.min_font_size is not None and el.font_size is not None and el.min_font_size > el.font_size:
        raise ValueError("min_font_size > font_size")
    return el


MaxLines = Annotated[int, Field(ge=1, le=20)]
MinFontSize = Annotated[int, Field(ge=6, le=500)]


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
    max_lines: MaxLines | None = None
    min_font_size: MinFontSize | None = None
    max_height: Size | None = None  # % da safe area ou px

    _min_font = model_validator(mode="after")(_check_min_font)


class RCounterValue(_S):
    t: float = Field(ge=0)
    text: str


class _CounterFields(_S):
    type: Literal["counter"]
    values: list[RCounterValue] = Field(min_length=1, max_length=61)
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    background_color: str | None = None
    padding: int = Field(24, ge=0)
    radius: int = Field(16, ge=0)
    min_font_size: MinFontSize | None = None

    _min_font = model_validator(mode="after")(_check_min_font)

    @model_validator(mode="after")
    def _order(self):
        ts = [v.t for v in self.values]
        if any(b <= a for a, b in zip(ts, ts[1:])):
            raise ValueError("counter.values: t deve ser estritamente crescente")
        return self


class RRevealShadow(_S):
    color: str
    blur: float = Field(0.0, ge=0, le=50)
    dx: float = 0.0
    dy: float = 0.0


class _TextRevealFields(_S):
    """`text_reveal`: letra/palavra com fade + blur + subida; `reveal_t` = s absolutos da cena."""
    type: Literal["text_reveal"]
    text: str
    unit: Literal["letter", "word"] = "word"
    reveal_t: float = Field(0.0, ge=0)
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    stagger_frames: float | None = Field(None, ge=0)  # None: 1 (letra) / 2 (palavra)
    unit_duration_frames: int | None = Field(None, ge=1, le=30)  # None: 4 (letra) / 3 (palavra)
    blur_from: float = Field(6.0, ge=0, le=40)
    rise_px: float = Field(20.0, ge=-200, le=200)
    ease: str = "out_cubic"
    shadow: RRevealShadow | None = None
    align: Literal["left", "center", "right"] = "center"
    stroke_color: str | None = None
    stroke_width: int = Field(0, ge=0)
    max_lines: MaxLines | None = None
    min_font_size: MinFontSize | None = None
    max_height: Size | None = None  # % da safe area ou px

    _min_font = model_validator(mode="after")(_check_min_font)


class _HighlightFields(_S):
    """Retângulo marca-texto (cor sólida); revelado por `reveal_x`."""
    type: Literal["highlight"]
    color: str
    padding: int = Field(8, ge=0, le=200)
    rotation: float = Field(0.0, ge=-5, le=5)
    softness: float = Field(1.0, ge=0, le=10)
    radius: int = Field(0, ge=0, le=100)
    opacity: float = Field(1.0, ge=0, le=1)
    text: str | None = None  # texto que o marca-texto cobre (mede a caixa; exige font/font_size)
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)


class RProgressPercent(_S):
    font: KeyRef
    font_size: int = Field(gt=0)
    color: str
    position: Literal["right", "left", "above", "inside"] = "right"
    gap: int = Field(12, ge=0, le=200)


class _ProgressBarFields(_S):
    """`progress_bar`: trilho + preenchimento `from` -> `to`; `start_t` = s absolutos da cena."""
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    type: Literal["progress_bar"]
    from_: float = Field(0.0, ge=0, le=1, alias="from")
    to: float = Field(1.0, ge=0, le=1)
    start_t: float = Field(0.0, ge=0)
    duration: float = Field(2.2, ge=0.05, le=30)
    ease: str = "in_out_cubic"
    height: int = Field(18, ge=2, le=200)
    radius: float = Field(ge=0)  # já resolvido; acima de height/2 é limitado
    color: str = "#0E0D0F"
    track_color: str | None = "#E6E6E8"
    percent: RProgressPercent | None = None

    @model_validator(mode="after")
    def _range(self):
        if self.from_ > self.to:
            raise ValueError("progress_bar: from > to")
        return self


class _DirFields(_S):
    type: Literal["directory"]
    source: str | None = None
    segments: list[RSegment] = Field(min_length=1)


class _MapFields(_S):
    type: Literal["map"]
    map: MapScene


class ResolvedMediaElement(_MediaFields, _Timing, _ElBase):
    pass


class ResolvedTextBox(_TextFields, _Timing, _ElBase):
    pass


class ResolvedDirectoryElement(_DirFields, _Timing, _ElBase):
    pass


class ResolvedCounter(_CounterFields, _Timing, _ElBase):
    pass


class ResolvedTextReveal(_TextRevealFields, _Timing, _ElBase):
    pass


class ResolvedHighlight(_HighlightFields, _Timing, _ElBase):
    pass


class ResolvedProgressBar(_ProgressBarFields, _Timing, _ElBase):
    pass


class ResolvedMap(_MapFields, _Timing, _ElBase):
    pass


class ResolvedImageMap(_MapFields, _ElBase):
    pass


class ResolvedImageHighlight(_HighlightFields, _ElBase):
    pass


class ResolvedImageCounter(_CounterFields, _ElBase):
    pass


class ResolvedImageMediaElement(_MediaFields, _ElBase):
    pass


class ResolvedImageTextBox(_TextFields, _ElBase):
    pass


class ResolvedImageDirectoryElement(_DirFields, _ElBase):
    pass


class ResolvedVideoSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    duration_ms: int = Field(gt=0)
    narration: RNarration | None = None
    visual_elements: list[
        Annotated[
            ResolvedMediaElement | ResolvedTextBox | ResolvedDirectoryElement | ResolvedCounter
            | ResolvedTextReveal | ResolvedHighlight | ResolvedProgressBar | ResolvedMap,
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
            ResolvedImageMediaElement | ResolvedImageTextBox | ResolvedImageDirectoryElement | ResolvedImageCounter
            | ResolvedImageHighlight | ResolvedImageMap,
            Field(discriminator="type"),
        ]
    ]


class ResolvedVideoScene(_S):
    version: Literal[3, 4, 5] = 5
    output: ROutput
    settings: RVideoSettings
    scene: ResolvedVideoSceneBody


class ResolvedImageScene(_S):
    version: Literal[3, 4, 5] = 5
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
    """Recursos que o studio ainda não renderiza -> erro 5 (D9: nome fora do catálogo também).

    Consulta o registro de elementos (`elements.REGISTRY`) e os catálogos de `fx/*`.
    """
    from . import ass
    from .elements import REGISTRY
    from .fx import animation, easing, filters, motion, transitions

    D = r.scene.duration_ms / 1000 if isinstance(r, ResolvedVideoScene) else None
    for el in r.scene.visual_elements:
        if el.type == "counter" and not isinstance(r, ResolvedVideoScene):
            raise Unsupported("counter em cena de imagem")
        spec = REGISTRY.get(el.type)
        if spec is None:
            raise Unsupported(f"visual_element type={el.type}")
        if spec.check:
            spec.check(el)
        animation.check(getattr(el, "animation", None))
        emo = getattr(el, "motion", None)
        if emo is not None:
            motion.check(emo, D=D, background=False)
            if not motion.element_supported(emo):
                raise Unsupported("visual_element.motion")
        if el.type == "text_reveal":
            if el.ease not in easing.CATALOG:
                raise Unsupported(f"easing={el.ease}")
            if D is not None and el.reveal_t > D + 1e-6:
                raise InvalidInput("text_reveal.reveal_t fora de [0, D]")
        if el.type == "progress_bar" and D is not None and el.start_t > D + 1e-6:
            raise InvalidInput("progress_bar.start_t fora de [0, D]")
        if el.type == "counter":
            for v in el.values:
                if D is not None and v.t > D:
                    raise InvalidInput("counter.values: t fora de [0, D]")
    if isinstance(r, ResolvedVideoScene):
        filters.check(r.scene.filters)
        tr = r.settings.transitions
        if tr.out_frames > 0:
            transitions.check(tr.type)
        for edge in (tr.intro, tr.outro):
            if edge is not None:
                transitions.check_edge(edge.type)
        motion.check(r.scene.motion, D=D, background=True)
        ass.check_subtitle(r.settings.subtitle)
