"""Schema estrito do `resolved` por cena.

Tudo que aponta para arquivo é uma `key` de storage que já existe quando o `resolved` é gravado.
O motor lê só isto: nenhuma decisão (merge, geração, escolha de mídia) fica para depois.
"""

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    SerializerFunctionWrapHandler,
    Tag,
    field_validator,
    model_serializer,
    model_validator,
)

from app.contents.catalogs import EASINGS, MOTION_MAX_KEYS, MOTION_PROPS, SCENE_MOTION_TYPES
from app.contents.schemas import (
    MaxLines, MinFontSize, Size, SubtitlePlacement, Tts, VisualPlacement, check_min_font_size,
)

# 3: transitions unificado (frames/out_frames/intro/outro; sem junction).
# 4: motion por keyframes (`RMotion` = preset | tracks), elemento `counter`, `RSfx.anchor` motion/counter.
# 5: transições de câmera (`transitions.flash_frames`), elementos `text_reveal`/`highlight`, tracks `reveal_x`/`reveal_y`.
# `progress_bar` entrou na 5 (só um tipo novo na união).
# Versões antigas não validam mais: re-prepare.
RESOLVED_VERSION = 5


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
    italic: bool


class REdge(_S):
    """Intro (1ª cena) ou outro (última): xfade contra cor, `frames` quadros dentro da cena."""

    type: str
    frames: int = Field(gt=0)
    color: str


class RTransitions(_S):
    """`type` = transição de saída (N -> N+1); `frames` = T do conteúdo; `out_frames` = 0 ou T (o lado de entrada o executor deriva de N-1)."""

    type: str
    frames: int = Field(ge=0)
    out_frames: int = Field(ge=0)
    flash_frames: int = Field(0, ge=0, le=2)  # a API omite quando 0
    intro: REdge | None = None
    outro: REdge | None = None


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


class RFocus(_S):
    x: float = Field(ge=0, le=1)  # centro do rosto, fração da largura da mídia original
    y: float = Field(ge=0, le=1)


def _omit_null_focus(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
    """`focus` ausente (sem rosto / focus != face) sai do JSON, não como null."""
    data = handler(self)
    if isinstance(data, dict) and data.get("focus") is None:
        data.pop("focus", None)
    return data


class RSegment(_S):
    key: str = Field(min_length=1)
    kind: Literal["video", "image"]
    start_ms: int = Field(ge=0)  # ponto de entrada no arquivo (0 para imagem)
    duration_ms: int = Field(gt=0)  # tempo na cena
    loop: bool = False  # arquivo curto repetido até duration_ms
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    focus: RFocus | None = None  # directory: foco do próprio arquivo (só com focus=face e rosto achado)

    _omit_focus = model_serializer(mode="wrap")(_omit_null_focus)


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
    focus: RFocus | None = None  # só com focus=face e rosto detectado; ausente = crop central

    _omit_focus = model_serializer(mode="wrap")(_omit_null_focus)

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
    timestamps_key: str | None = None  # obsoleto: as palavras vêm em `words`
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


class RMotionPreset(_S):
    type: str
    intensity: float | None = None

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in SCENE_MOTION_TYPES:
            raise ValueError(f"motion.type fora do catálogo: {v}")
        return v


class RKey(_S):
    t: float = Field(ge=0)
    v: float | str
    ease: str

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v not in EASINGS:
            raise ValueError(f"easing fora do catálogo: {v}")
        return v


class RLoop(_S):
    period: float = Field(gt=0)
    from_: float = Field(ge=0, alias="from")
    to: float = Field(ge=0)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RTrack(_S):
    keys: list[RKey] = Field(min_length=1, max_length=MOTION_MAX_KEYS)
    loop: RLoop | None = None

    @model_validator(mode="after")
    def _order(self):
        if any(b.t <= a.t for a, b in zip(self.keys, self.keys[1:])):
            raise ValueError("keys: `t` deve ser estritamente crescente")
        return self


class RVisible(_S):
    from_: float = Field(ge=0, alias="from")
    to: float = Field(ge=0)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RMotionTracks(_S):
    tracks: dict[str, RTrack]
    visible: RVisible | None = None

    @field_validator("tracks")
    @classmethod
    def _props(cls, v):
        bad = [k for k in v if k not in MOTION_PROPS]
        if bad:
            raise ValueError(f"propriedades desconhecidas: {bad}")
        return v


def _rmotion_kind(v) -> str:
    if isinstance(v, dict):
        return "preset" if "type" in v else "tracks"
    return "preset" if isinstance(v, RMotionPreset) else "tracks"


RMotion = Annotated[Annotated[RMotionPreset, Tag("preset")] | Annotated[RMotionTracks, Tag("tracks")],
                    Discriminator(_rmotion_kind)]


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


class _MinFont(_S):
    min_font_size: MinFontSize | None = None

    @model_validator(mode="after")
    def _min_font(self):
        check_min_font_size(self)  # aqui `font_size` já é o efetivo (herdado da legenda, se omitido)
        return self


class _TextLimits(_MinFont):
    max_lines: MaxLines | None = None
    max_height: Size | None = None


class _TextFields(_TextLimits):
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
    italic: bool = False


class RCounterValue(_S):
    t: float = Field(ge=0)
    text: str


class ResolvedCounter(_MinFont, _Timing, _ElBase):
    type: Literal["counter"]
    values: list[RCounterValue] = Field(min_length=1, max_length=61)
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    background_color: str | None = None
    padding: int = Field(24, ge=0)
    radius: int = Field(16, ge=0)
    italic: bool = False

    @model_validator(mode="after")
    def _order(self):
        if any(b.t <= a.t for a, b in zip(self.values, self.values[1:])):
            raise ValueError("values: `t` deve ser estritamente crescente")
        return self


class RRevealShadow(_S):
    color: str
    blur: int = Field(ge=0, le=50)
    dx: int
    dy: int


class _RevealFields(_TextLimits):
    type: Literal["text_reveal"]
    text: str = Field(min_length=1)
    unit: Literal["letter", "word"]
    reveal_t: float = Field(ge=0)  # s absolutos da cena (0 <= reveal_t <= duração, conferido no corpo da cena)
    font: KeyRef
    font_size: int = Field(gt=0)
    color: str
    stagger_frames: float = Field(ge=0)
    unit_duration_frames: int = Field(ge=1, le=30)
    blur_from: float = Field(ge=0, le=40)
    rise_px: float = Field(ge=-200, le=200)
    ease: str
    shadow: RRevealShadow | None = None
    align: Literal["left", "center", "right"]
    stroke_color: str | None = None
    stroke_width: int = Field(0, ge=0)
    italic: bool = False

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v not in EASINGS:
            raise ValueError(f"easing fora do catálogo: {v}")
        return v


class _HighlightFields(_S):
    type: Literal["highlight"]
    color: str
    padding: int = Field(8, ge=0, le=200)
    rotation: float = Field(0, ge=-5, le=5)
    softness: float = Field(1, ge=0, le=10)
    radius: int = Field(0, ge=0, le=100)
    opacity: float = Field(1, ge=0, le=1)
    text: str | None = Field(None, min_length=1)
    font: KeyRef | None = None
    font_size: int | None = Field(None, gt=0)
    italic: bool = False

    @model_validator(mode="after")
    def _text_com_fonte(self):
        if self.text is not None and (self.font is None or self.font_size is None):
            raise ValueError("highlight com `text` exige `font` e `font_size`")
        return self


class RPercent(_S):
    font: KeyRef
    font_size: int = Field(gt=0)
    color: str
    position: Literal["right", "left", "above", "inside"]
    gap: int = Field(ge=0, le=200)


class _ProgressFields(_S):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type: Literal["progress_bar"]
    from_: float = Field(alias="from", ge=0, le=1)
    to: float = Field(ge=0, le=1)
    start_t: float = Field(ge=0)  # s absolutos da cena (0 <= start_t <= duração, conferido no corpo da cena)
    duration: float = Field(ge=0.05, le=30)
    ease: str
    height: int = Field(ge=2, le=200)
    radius: float = Field(ge=0, le=100)
    color: str
    track_color: str | None
    percent: RPercent | None

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v not in EASINGS:
            raise ValueError(f"easing fora do catálogo: {v}")
        return v

    @model_validator(mode="after")
    def _range(self):
        if self.from_ > self.to:
            raise ValueError("progress_bar: `from` maior que `to`")
        if self.radius > self.height / 2:
            raise ValueError("progress_bar: `radius` maior que height/2")
        return self


class ResolvedProgressBar(_ProgressFields, _Timing, _ElBase):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ResolvedTextReveal(_RevealFields, _Timing, _ElBase):
    pass


class ResolvedHighlight(_HighlightFields, _Timing, _ElBase):
    pass


class ResolvedImageHighlight(_HighlightFields, _ElBase):
    pass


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
    anchor: Literal["ms", "word", "transition_in", "transition_out", "motion", "counter"]


class ResolvedVideoSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    duration_ms: int = Field(gt=0)
    narration: RNarration | None = None
    visual_elements: list[ResolvedMediaElement | ResolvedDirectoryElement | ResolvedTextBox | ResolvedCounter
                          | ResolvedTextReveal | ResolvedHighlight | ResolvedProgressBar]
    sfx: list[RSfx] = Field(default_factory=list)
    motion: RMotion | None = None
    filters: list[str] | None = None


class ResolvedImageSceneBody(_S):
    position: int = Field(ge=1)
    chapter_position: int | None = Field(None, ge=1)
    visual_elements: list[ResolvedImageMediaElement | ResolvedImageTextBox | ResolvedImageHighlight]


class ResolvedVideoScene(_S):
    version: Literal[5] = RESOLVED_VERSION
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
            if el.type == "text_reveal" and el.reveal_t > dur / 1000:
                raise ValueError(f"visual_elements[{i}].reveal_t ({el.reveal_t}) maior que a duração da cena")
            if el.type == "progress_bar" and el.start_t > dur / 1000:
                raise ValueError(f"visual_elements[{i}].start_t ({el.start_t}) maior que a duração da cena")
            if el.type == "directory":
                want = element_target_ms(el.start, el.end, dur)
                if segments_total(el.segments) != want:
                    raise ValueError(
                        f"visual_elements[{i}].segments soma {segments_total(el.segments)} ms, esperado {want}")
        return self


class ResolvedImageScene(_S):
    version: Literal[5] = RESOLVED_VERSION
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
                if k in ("key", "audio_key") and isinstance(v, str):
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
