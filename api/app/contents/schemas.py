"""Pedido de conteúdo (docs/content-request.md). `extra="forbid"` em tudo."""

from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator, AliasChoices, BaseModel, BeforeValidator, ConfigDict, Discriminator, Field, Tag, field_validator,
    model_validator,
)

from app.contents import motion as motion_mod
from app.contents.catalogs import EASINGS, SCENE_MOTION_TYPES, TRANSITION_EDGE_TYPES, TRANSITION_TYPES
from app.contents.defaults import VOICE_LAYERS_MAX
from app.publications.rules import format_error
from app.publications.schemas import PublicationSummary, PublishBlock


def _check_asset_key(v: str) -> str:
    if (
        not v.startswith("assets/")
        or ".." in v.split("/")
        or "./" in v
        or "\\" in v
        or v.rstrip("/") == "assets"
    ):
        raise ValueError("chave de asset inválida (esperado `assets/...`, sem `..`, `./` ou caminho absoluto)")
    return v


AssetKey = Annotated[str, AfterValidator(_check_asset_key)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- placement ----------
# Formato do placement:
#   anchor: [x, y]  x: left|center|right|"70%"|px  •  y: top|center|bottom|"50%"|px
#   width:  "70%" | px   (só visual; é ALVO: amplia/reduz o elemento até essa largura, limitado à safe area, proporção mantida)
#   region: "30%" | px   (só legenda; largura da faixa, começa onde anchor[0] indica)
#   safe_area: px        (só em settings.placement; substitui padding_top/bottom/side)

Percent = Annotated[str, Field(pattern=r"^(100(\.0+)?|[1-9]?[0-9](\.[0-9]+)?)%$")]
Px = Annotated[int, Field(ge=0)]
AnchorX = Literal["left", "center", "right"] | Percent | Px
AnchorY = Literal["top", "center", "bottom"] | Percent | Px
Size = Percent | Annotated[int, Field(gt=0)]


class SafeArea(Strict):
    top: Px | None = None
    bottom: Px | None = None
    side: Px | None = None


class GlobalPlacement(Strict):
    safe_area: SafeArea | None = None


class VisualPlacement(Strict):
    anchor: tuple[AnchorX, AnchorY] | None = None
    width: Size | None = None


class SubtitlePlacement(Strict):
    anchor: tuple[AnchorX, AnchorY] | None = None
    region: Size | None = None


# ---------- tts ----------


class TtsEdge(Strict):
    provider: Literal["edge"]
    voice: str
    rate: str | None = None
    pitch: str | None = None
    volume: str | None = None


class TtsGoogle(Strict):
    provider: Literal["google"]
    voice: str
    language_code: str | None = None
    speaking_rate: float | None = Field(None, gt=0)
    pitch: float | None = None
    keep_caps: list[str] | None = None  # Chirp3-HD: palavras em caixa alta preservadas (siglas)


class TtsPolly(Strict):
    provider: Literal["polly"]
    voice: str
    engine: Literal["standard", "neural", "long-form", "generative"] | None = None


class TtsKokoro(Strict):
    provider: Literal["kokoro"]
    voice: str
    speed: float | None = Field(None, gt=0)


class TtsLocalFile(Strict):
    provider: Literal["local_file"]
    audio_file: AssetKey


Tts = Annotated[TtsEdge | TtsGoogle | TtsPolly | TtsKokoro | TtsLocalFile, Field(discriminator="provider")]


# ---------- legenda, fundo, transições ----------


class SubtitleShadow(Strict):
    """Sombra da legenda. Campos parciais são mesclados com o que vem de cima; `shadow: null` remove."""

    color: str | None = None
    opacity: float | None = Field(None, ge=0, le=1)
    blur: int | None = Field(None, ge=0)
    offset: tuple[int, int] | None = None


SubtitleStyle = Literal["classic", "karaoke"]


class Subtitle(Strict):
    enabled: bool | None = None
    font: AssetKey | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    highlight_color: str | None = None
    stroke_color: str | None = None
    stroke_width: int | None = Field(None, ge=0)
    style: SubtitleStyle | None = None
    max_words: int | None = Field(None, ge=1, le=12)
    placement: SubtitlePlacement | None = None
    shadow: SubtitleShadow | None = None
    italic: bool | None = None


class BackgroundAudio(Strict):
    type: Literal["file", "directory"]
    source: AssetKey
    volume: float | None = Field(None, ge=0, le=1)
    strategy: Literal["loop", "playlist"] | None = None  # só directory (default loop)

    @model_validator(mode="after")
    def _strategy(self):
        if self.strategy is not None and self.type != "directory":
            raise ValueError("`strategy` só vale para type=directory")
        return self


class Ducking(Strict):
    enabled: bool | None = None
    amount_db: float | None = Field(None, ge=0, le=40)
    attack_ms: int | None = Field(None, ge=0)
    release_ms: int | None = Field(None, ge=0)
    merge_gap_ms: int | None = Field(None, ge=0)


class AudioSettings(Strict):
    """`sfx_volume`: volume dos SFX (cena, ações de motion, counter) sem `volume` explícito. Ausente = 1.0."""

    ducking: Ducking | None = None
    music_crossfade_ms: int | None = Field(None, ge=0)
    sfx_volume: float | None = Field(None, ge=0, le=1)


class Fill(Strict):
    """Plano de preenchimento de `directory` visual (fundo e elemento)."""

    strategy: Literal["prefer_single", "concat", "single"] | None = None
    no_repeat_window: int | None = Field(None, ge=0)
    image_duration_ms: int | None = Field(None, gt=0)
    max_clips: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _max_clips(self):
        if self.max_clips is not None and self.strategy not in (None, "concat"):
            raise ValueError("`max_clips` só vale com strategy=concat")
        return self


AiContentType = Literal["image", "video"]
AI_IMAGE_PROVIDERS = ("pollinations", "gemini", "modelscope")
AI_VIDEO_PROVIDERS = ("pollinations", "gemini")


def _check_ai(provider: str | None, content_type: str) -> None:
    ok = AI_IMAGE_PROVIDERS if content_type == "image" else AI_VIDEO_PROVIDERS
    if provider is not None and provider not in ok:
        raise ValueError(f"provider `{provider}` inválido para ai {content_type} (use {', '.join(ok)})")


ParentAsset = Literal["background", "element"]


def _check_parent_ref(asset: str | None, index: int | None) -> None:
    if (asset == "element") != (index is not None):
        raise ValueError("`index` é obrigatório com asset=element e só vale nele")


FOCUS_TYPES = {"image", "video", "ai", "remote_asset", "directory"}


class BackgroundVisual(Strict):
    type: Literal["color", "image", "video", "directory", "remote_asset", "ai", "parent", "html"]
    color: str | None = None
    html: str | None = None  # html: quadro inteiro
    template: str | None = None  # html
    data: dict[str, Any] | None = None  # html
    animated: bool | None = None  # html: vira mp4 sincronizado com a narração
    sync: dict[str, Any] | None = None  # html animado
    fps: int | None = Field(None, ge=1, le=60)  # html animado
    source: AssetKey | None = None
    slug: str | None = None  # remote_asset
    prompt: str | None = None  # ai
    content_type: AiContentType | None = None  # ai (default image)
    provider: str | None = None  # ai
    params: dict[str, Any] | None = None  # ai
    fill: Fill | None = None  # directory
    scene: int | None = Field(None, ge=1)  # parent (só em thumb)
    asset: ParentAsset | None = None  # parent
    index: int | None = Field(None, ge=0)  # parent, asset=element
    at: float | None = Field(None, ge=0)  # parent, quando o asset é vídeo
    focus: Literal["center", "face"] | None = None  # crop: None = center; face = rosto detectado no prepare

    @model_validator(mode="after")
    def _by_type(self):
        if self.fill is not None and self.type != "directory":
            raise ValueError("`fill` só vale para type=directory")
        if self.focus is not None and self.type not in FOCUS_TYPES:
            raise ValueError(f"`focus` não vale para type={self.type}")
        need = {"color": "color", "image": "source", "video": "source", "directory": "source",
                "remote_asset": "slug", "ai": "prompt", "parent": "scene", "html": None}[self.type]
        if need and getattr(self, need) is None:
            raise ValueError(f"`{need}` é obrigatório para type={self.type}")
        if self.type == "html":
            if (self.html is None) == (self.template is None):
                raise ValueError("informe `html` ou `template`")
            if not self.animated and (self.sync is not None or self.fps is not None):
                raise ValueError("`sync`/`fps` só valem com animated=true")
        else:
            for f in ("html", "template", "data", "animated", "sync", "fps"):
                if getattr(self, f) is not None:
                    raise ValueError(f"`{f}` só vale para type=html")
        if self.type == "parent":
            if self.asset is None:
                raise ValueError("`asset` é obrigatório para type=parent")
            _check_parent_ref(self.asset, self.index)
        else:
            for f in ("scene", "asset", "index", "at"):
                if f in self.model_fields_set and getattr(self, f) is not None:
                    raise ValueError(f"`{f}` só vale para type=parent")
        if self.type != "ai":
            for f in ("content_type", "provider", "params"):
                if getattr(self, f) is not None:
                    raise ValueError(f"`{f}` só vale para type=ai")
        else:
            _check_ai(self.provider, self.content_type or "image")
        return self


class Background(Strict):
    audio: BackgroundAudio | None = None
    visual: BackgroundVisual | None = None


class TransitionEdge(Strict):
    """Intro (início da 1ª cena) ou outro (fim da última) contra cor."""

    type: str | None = None
    duration: float | None = Field(None, ge=0, le=2)
    color: str | None = None  # nome ffmpeg ou #RRGGBB

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v is not None and v not in TRANSITION_EDGE_TYPES:
            raise ValueError(f"`type` de intro/outro fora do catálogo ({', '.join(TRANSITION_EDGE_TYPES)}): {v}")
        return v


class Transitions(Strict):
    """Mistura entre cenas + intro/outro. `duration`/`flash_frames`/`intro`/`outro` só no nível do conteúdo; `type` governa N -> N+1."""

    type: str | None = None
    duration: float | None = Field(None, ge=0, le=2)
    flash_frames: int | None = Field(None, ge=0, le=2)  # quadros brancos nas transições de câmera
    intro: TransitionEdge | None = None
    outro: TransitionEdge | None = None

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v is not None and v != "none" and v not in TRANSITION_TYPES:
            raise ValueError(f"`type` fora do catálogo: {v}")
        return v


class SilenceRemoval(Strict):
    preset: Literal["tight", "normal", "relaxed"] | None = None
    threshold_db: float | None = Field(None, ge=-90, le=0)
    min_silence_ms: int | None = Field(None, ge=100)
    keep_silence_ms: int | None = Field(None, ge=0)


class Compressor(Strict):
    threshold_db: float | None = Field(None, ge=-60, le=0)
    ratio: float | None = Field(None, ge=1, le=20)
    attack_ms: float | None = Field(None, gt=0)
    release_ms: float | None = Field(None, gt=0)
    makeup_db: float | None = Field(None, ge=0, le=24)


class VoiceLayer(Strict):
    """Cópia da narração (já cortada) mixada à principal. `gain` obrigatório (>0..2.0)."""

    pitch_shift: float = Field(1.0, ge=0.5, le=2.0)
    gain: float = Field(..., gt=0, le=2.0)


class VoiceFx(Strict):
    pitch_shift: float | None = Field(None, ge=0.5, le=2.0)  # só na voz principal
    compressor: Annotated[float, Field(ge=1, le=20)] | Compressor | None = None  # número = ratio
    layers: list[VoiceLayer] | None = Field(None, max_length=VOICE_LAYERS_MAX)  # null/[] = desligado


class NarrationFx(Strict):
    """Pós-processamento da narração (só vídeo). `null` em qualquer camada desliga."""

    silence_removal: SilenceRemoval | None = None
    voice_fx: VoiceFx | None = None


class Settings(Strict):
    tts: Tts | None = None
    subtitle: Subtitle | None = None
    background: Background | None = None
    transitions: Transitions | None = None
    placement: GlobalPlacement | None = None
    audio: AudioSettings | None = None
    narration_fx: NarrationFx | None = None


# ---------- elementos visuais ----------


def _motion_check(fn, *a, **kw) -> None:
    try:
        fn(*a, **kw)
    except motion_mod.MotionError as e:
        raise ValueError(str(e)) from None


class MotionPreset(Strict):
    """Preset de cena/elemento `{type, intensity}` (os 6 do studio)."""

    type: str
    intensity: float | None = Field(None, ge=0)

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in SCENE_MOTION_TYPES:
            raise ValueError(f"`type` fora do catálogo ({', '.join(SCENE_MOTION_TYPES)}): {v}")
        return v


class MotionAnchor(Strict):
    """Âncora de tempo: exatamente um entre word(+nth), word_index, phrase, sentence, after/at_end_of."""

    word: str | None = Field(None, min_length=1)
    nth: int | None = Field(None, ge=1)
    word_index: int | None = Field(None, ge=0)
    phrase: str | None = Field(None, min_length=1)
    sentence: int | None = Field(None, ge=1)
    after: str | None = None
    at_end_of: str | None = None
    offset: float | None = None
    align: Literal["start", "center", "end"] | None = None

    @model_validator(mode="after")
    def _one(self):
        _motion_check(motion_mod.validate_anchor, self.model_dump(exclude_unset=True), "anchor")
        return self


MotionTime = Annotated[float, Field(ge=0)] | MotionAnchor


class ActionSfxObj(Strict):
    source: AssetKey
    volume: float | None = Field(None, ge=0, le=1)
    offset: float = 0.0


ActionSfx = AssetKey | ActionSfxObj | Literal[False]


class MotionAction(Strict):
    name: str | None = Field(None, min_length=1)
    at: MotionTime | None = None
    until: MotionTime | None = None
    duration: float | None = Field(None, ge=0)
    ease: str | None = None
    preset: str | None = None
    tracks: dict[str, Any] | None = None
    hold: bool = True
    loop: bool = False
    sfx: ActionSfx | None = None

    @model_validator(mode="after")
    def _check(self):
        _motion_check(motion_mod.validate_action, self.model_dump(mode="json", exclude_unset=True, by_alias=True),
                      "action")
        return self


class MotionVisible(Strict):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: MotionTime | None = Field(None, alias="from")
    to: MotionTime | None = None


class MotionActions(Strict):
    """Motion por ações com keyframes. `stagger` só na cena; `stagger_group`/`visible` só em elemento."""

    default_ease: str | None = None
    default_duration: float | None = Field(None, ge=0)
    on_missing: Literal["strict", "proportional", "start", "skip"] | None = None
    visible: MotionVisible | None = None
    stagger_group: str | None = Field(None, min_length=1)
    stagger: float | None = Field(None, ge=0)
    actions: list[MotionAction] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self):
        d = self.model_dump(mode="json", exclude_unset=True, by_alias=True)
        _motion_check(motion_mod.validate_motion, d, "motion", background=False)
        return self


def _motion_shorthand(v):
    return {"actions": v} if isinstance(v, list) else v


def _motion_kind(v) -> str:
    if isinstance(v, dict):
        return "preset" if "type" in v else "actions"
    return "preset" if isinstance(v, MotionPreset) else "actions"


Motion = Annotated[
    Annotated[Annotated[MotionPreset, Tag("preset")] | Annotated[MotionActions, Tag("actions")],
              Discriminator(_motion_kind)],
    BeforeValidator(_motion_shorthand),
]


class Animation(Strict):
    """Animação de elemento (objeto). `in`/`out`: nome do catálogo do motor; `duration` em segundos."""

    in_: str | None = Field(None, alias="in")
    out: str | None = None
    duration: float | None = Field(None, gt=0)


class _VisualBase(Strict):
    placement: VisualPlacement | None = None
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, ge=0)
    animation: str | Animation | None = None  # string = atalho para {"in": string}
    motion: Motion | None = None

    @model_validator(mode="after")
    def _motion_scope(self):
        if isinstance(self.motion, MotionActions) and self.motion.stagger is not None:
            raise ValueError("`motion.stagger` só existe na cena (o elemento usa `stagger_group`)")
        return self


MaxLines = Annotated[int, Field(ge=1, le=20)]
MinFontSize = Annotated[int, Field(ge=6, le=500)]


def check_min_font_size(el) -> None:
    if el.min_font_size is not None and el.font_size is not None and el.min_font_size > el.font_size:
        raise ValueError("`min_font_size` não pode ser maior que `font_size`")


class _MinFont(_VisualBase):
    """Piso da redução automática de fonte; sem o campo, o motor não acusa estouro."""

    min_font_size: MinFontSize | None = None

    @model_validator(mode="after")
    def _min_font(self):
        check_min_font_size(self)
        return self


class _TextLimits(_MinFont):
    max_lines: MaxLines | None = None
    max_height: Size | None = None  # caixa final (com padding): "30%" da safe area ou px


class VisualTextBox(_TextLimits):
    type: Literal["text_box"]
    text: str
    font: AssetKey | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    background_color: str | None = None
    padding: int | None = Field(None, ge=0)
    radius: int | None = Field(None, ge=0)
    align: Literal["left", "center", "right"] | None = None
    stroke_color: str | None = None
    stroke_width: int | None = Field(None, ge=0)
    italic: bool | None = None


class TextRevealShadow(Strict):
    color: str = "#00000080"
    blur: int = Field(6, ge=0, le=50)
    dx: int = 0
    dy: int = 4


TEXT_REVEAL_MAX_UNITS = 400


class VisualTextReveal(_TextLimits):
    """Texto revelado por letra/palavra (fade + blur + subida). Defaults por `unit` são aplicados no prepare."""

    type: Literal["text_reveal"]
    text: str = Field(min_length=1)
    unit: Literal["letter", "word"] = "word"
    reveal_start: MotionTime | None = None
    stagger_frames: float | None = Field(None, ge=0)
    unit_duration_frames: int | None = Field(None, ge=1, le=30)
    blur_from: float | None = Field(None, ge=0, le=40)
    rise_px: float | None = Field(None, ge=-200, le=200)
    ease: str | None = None
    shadow: TextRevealShadow | None = None
    font: AssetKey | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    align: Literal["left", "center", "right"] | None = None
    stroke_color: str | None = None
    stroke_width: int | None = Field(None, ge=0)
    italic: bool | None = None

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v is not None and v not in EASINGS:
            raise ValueError(f"easing `{v}` fora do catálogo")
        return v

    @model_validator(mode="after")
    def _units(self):
        n = sum(1 for c in self.text if not c.isspace()) if self.unit == "letter" else len(self.text.split())
        if n == 0:
            raise ValueError("`text` sem conteúdo visível")
        if n > TEXT_REVEAL_MAX_UNITS:
            raise ValueError(f"`text_reveal` com {n} unidades (máximo {TEXT_REVEAL_MAX_UNITS})")
        return self


class VisualHighlight(_VisualBase):
    """Retângulo marca-texto (cor sólida, borda suave); revelado por `reveal_x` (preset `highlight_wipe`)."""

    type: Literal["highlight"]
    color: str
    padding: int | None = Field(None, ge=0, le=200)
    rotation: float | None = Field(None, ge=-5, le=5)
    softness: float | None = Field(None, ge=0, le=10)
    radius: int | None = Field(None, ge=0, le=100)
    opacity: float | None = Field(None, ge=0, le=1)
    text: str | None = Field(None, min_length=1)  # texto que o marca-texto cobre (caixa medida pela fonte)
    font: str | None = None
    font_size: int | None = Field(None, gt=0)
    italic: bool | None = None  # só no modo texto (com `text`)


class PercentStyle(Strict):
    """Porcentagem do `progress_bar`; campos omitidos são completados no prepare."""

    font: AssetKey | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    position: Literal["right", "left", "above", "inside"] | None = None
    gap: int | None = Field(None, ge=0, le=200)


class VisualProgressBar(_VisualBase):
    """Barra que enche de `from` a `to`. `start` = início do enchimento (segundos ou âncora de fala)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type: Literal["progress_bar"]
    from_: float = Field(0.0, alias="from", ge=0, le=1)
    to: float = Field(1.0, ge=0, le=1)
    start: MotionTime | None = None
    duration: float | None = Field(None, ge=0.05, le=30)
    ease: str | None = None
    height: int | None = Field(None, ge=2, le=200)
    radius: int | None = Field(None, ge=0)
    color: str | None = None
    track_color: str | None = None  # omitido = default; null = sem trilho
    percent: bool = False
    percent_style: PercentStyle | None = None

    @model_validator(mode="before")
    @classmethod
    def _ignore_placement_height(cls, data):
        if isinstance(data, dict) and isinstance(data.get("placement"), dict) and "height" in data["placement"]:
            data = {**data, "placement": {k: v for k, v in data["placement"].items() if k != "height"}}
        return data

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v is not None and v not in EASINGS:
            raise ValueError(f"easing `{v}` fora do catálogo")
        return v

    @model_validator(mode="after")
    def _range(self):
        if self.from_ > self.to:
            raise ValueError("`from` não pode ser maior que `to`")
        return self


class VisualHtml(_VisualBase):
    type: Literal["html"]
    html: str | None = None
    template: str | None = None
    data: dict[str, Any] | None = None
    animated: bool = False  # mp4/mov sincronizado com a narração (renderizado no prepare)
    sync: dict[str, Any] | None = None  # nome -> âncora ("start"|"end"|"50%"|segundos|{"word": ".."})
    fps: int | None = Field(None, ge=1, le=60)
    transparent: bool | None = None  # animated: false = opaco (mp4)

    @model_validator(mode="after")
    def _one(self):
        if (self.html is None) == (self.template is None):
            raise ValueError("informe `html` ou `template`")
        if not self.animated and (self.sync is not None or self.fps is not None):
            raise ValueError("`sync`/`fps` só valem com animated=true")
        return self


class VisualIcon(_VisualBase):
    type: Literal["icon"]
    name: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*$")  # Iconify `prefixo:nome`
    color: str | None = None
    size: int | None = Field(None, gt=0)


Aspect = Annotated[str, Field(pattern=r"^[1-9]\d*:[1-9]\d*$")]  # "W:H"


class _CropBase(_VisualBase):
    """Recorte por proporção (image, ai imagem, remote_asset). `focus` exige `aspect`."""

    aspect: Aspect | None = None
    focus: Literal["center", "face"] | None = None

    @model_validator(mode="after")
    def _crop_scope(self):
        if self.focus is not None and self.aspect is None:
            raise ValueError("`focus` exige `aspect`")
        return self


class VisualImage(_CropBase):
    type: Literal["image"]
    source: AssetKey


class VisualDirectory(_VisualBase):
    type: Literal["directory"]
    source: AssetKey
    fill: Fill | None = None


class VisualRemoteAsset(_CropBase):
    type: Literal["remote_asset"]
    slug: str = Field(min_length=1)


class VisualAi(_CropBase):
    type: Literal["ai"]
    prompt: str
    content_type: AiContentType = "image"
    provider: str | None = None
    params: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _provider(self):
        _check_ai(self.provider, self.content_type)
        if self.aspect is not None and self.content_type != "image":
            raise ValueError("`aspect` só vale para ai com content_type=image")
        return self


class VisualParent(_VisualBase):
    """Asset de uma cena do conteúdo pai (só em thumb). Vira imagem comum no prepare."""

    type: Literal["parent"]
    scene: int = Field(ge=1)
    asset: ParentAsset
    index: int | None = Field(None, ge=0)
    at: float | None = Field(None, ge=0)

    @model_validator(mode="after")
    def _ref(self):
        _check_parent_ref(self.asset, self.index)
        return self


class CounterFormat(Strict):
    prefix: str | None = None
    suffix: str | None = None
    decimals: int | None = Field(None, ge=0, le=6)
    decimal: str | None = None
    thousands: str | None = None


class CounterSfx(Strict):
    source: AssetKey
    on: Literal["start", "each"] = "start"
    volume: float | None = Field(None, ge=0, le=1)


class VisualCounter(_MinFont):
    """Número animado from -> to (valores calculados no prepare; o studio só desenha)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type: Literal["counter"]
    from_: float = Field(alias="from")
    to: float
    count_start: MotionTime | None = None
    duration: float | None = Field(None, ge=0)
    ease: str | None = Field(None, validation_alias=AliasChoices("ease", "easing"))
    steps: int | None = Field(None, ge=1, le=60)
    format: CounterFormat | None = None
    sfx: AssetKey | CounterSfx | Literal[False] | None = None
    font: AssetKey | None = None
    font_size: int | None = Field(None, gt=0)
    color: str | None = None
    background_color: str | None = None
    padding: int | None = Field(None, ge=0)
    radius: int | None = Field(None, ge=0)
    italic: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _root_motion(cls, data):
        if isinstance(data, dict) and ("visible" in data or "actions" in data):
            if data.get("motion") is not None:
                raise ValueError("`visible`/`actions` na raiz e `motion` juntos: use só um")
            data = dict(data)
            m = {k: data.pop(k) for k in ("visible", "actions") if k in data}
            data["motion"] = m
        return data

    @field_validator("ease")
    @classmethod
    def _ease(cls, v):
        if v is not None and v not in EASINGS:
            raise ValueError(f"easing `{v}` fora do catálogo")
        return v


VisualElement = Annotated[
    VisualTextBox | VisualHtml | VisualIcon | VisualImage | VisualDirectory | VisualRemoteAsset | VisualAi
    | VisualCounter | VisualTextReveal | VisualHighlight | VisualProgressBar | VisualParent,
    Field(discriminator="type"),
]


# ---------- cena, capítulo, pedido ----------


class SfxAt(Strict):
    """Momento do SFX: exatamente um entre `ms`, `word_index` e `transition`."""

    ms: int | None = Field(None, ge=0)
    word_index: int | None = Field(None, ge=0)
    transition: Literal["in", "out"] | None = None

    @model_validator(mode="after")
    def _one(self):
        if sum(v is not None for v in (self.ms, self.word_index, self.transition)) != 1:
            raise ValueError("`at` exige exatamente um de `ms`, `word_index`, `transition`")
        return self


class Sfx(Strict):
    type: Literal["file", "directory"]
    source: AssetKey
    volume: float | None = Field(None, ge=0, le=1)
    at: SfxAt
    offset_ms: int = 0


class Scene(Settings):
    narration: str | None = None
    duration: float | None = Field(None, gt=0)
    visual_elements: list[VisualElement] | None = None
    motion: Motion | None = None
    filters: list[str] | None = None
    sfx: list[Sfx] | None = None

    @model_validator(mode="after")
    def _narration_or_duration(self):
        if (self.narration or "").strip() and self.duration is not None:
            raise ValueError("cena com `narration` não aceita `duration` (a duração vem da fala)")
        if isinstance(self.motion, MotionActions):
            if self.motion.stagger_group is not None:
                raise ValueError("`motion.stagger_group` só existe em elemento (a cena usa `stagger`)")
            _motion_check(motion_mod.validate_motion, self.motion.model_dump(mode="json", exclude_unset=True,
                                                                             by_alias=True), "motion", background=True)
        return self


class Chapter(Strict):
    title: str
    settings: Settings | None = None
    scenes: list[Scene] = Field(min_length=1)


class Output(Strict):
    ratio: Literal["9:16", "16:9", "1:1", "4:5", "2:3"] = "9:16"
    quality: Literal["low", "medium", "high"] = "high"


_IMAGE_FORBIDDEN_SETTINGS = ("tts", "subtitle", "transitions", "audio", "narration_fx")
_IMAGE_FORBIDDEN_SCENE = ("narration", "motion", "duration", "sfx")


def transitions_scope_errors(obj: Settings, where: str) -> list[str]:
    """`duration`/`flash_frames`/`intro`/`outro` só valem no nível do conteúdo (capítulo e cena só trocam `type`)."""
    tr = obj.transitions
    if tr is None:
        return []
    return [f"{where}: `transitions.{f}` só existe no nível do conteúdo (settings)"
            for f in ("duration", "flash_frames", "intro", "outro") if getattr(tr, f) is not None]


def image_errors(obj: Settings, where: str, scene: bool) -> list[str]:
    """Campos proibidos em type=image (settings, capítulo ou cena)."""
    errs = []
    names = _IMAGE_FORBIDDEN_SETTINGS + (_IMAGE_FORBIDDEN_SCENE if scene else ())
    for n in names:
        if getattr(obj, n, None) is not None:
            errs.append(f"{where}: `{n}` não é permitido em type=image")
    if obj.background is not None and obj.background.audio is not None:
        errs.append(f"{where}: `background.audio` não é permitido em type=image")
    bg = obj.background.visual if obj.background is not None else None
    if bg is not None and bg.type == "ai" and bg.content_type == "video":
        errs.append(f"{where}: `background.visual.content_type=video` não é permitido em type=image")
    if bg is not None and bg.type == "html" and bg.animated:
        errs.append(f"{where}: `background.visual.animated` não é permitido em type=image")
    if scene:
        for i, el in enumerate(getattr(obj, "visual_elements", None) or []):
            if el.type == "html" and el.animated:
                errs.append(f"{where}.visual_elements[{i}]: `animated` não é permitido em type=image")
            if el.type == "ai" and el.content_type == "video":
                errs.append(f"{where}.visual_elements[{i}]: `content_type=video` não é permitido em type=image")
            if el.type in ("counter", "text_reveal", "progress_bar"):
                errs.append(f"{where}.visual_elements[{i}]: `{el.type}` não é permitido em type=image")
            if el.start is not None or el.end is not None or el.animation is not None or el.motion is not None:
                errs.append(f"{where}.visual_elements[{i}]: tempo/animação/motion não são permitidos em type=image")
    return errs


def parent_ref_fields(obj: Settings, where: str) -> list[str]:
    """Onde `type=parent` aparece em settings, capítulo ou cena."""
    found = []
    if obj.background is not None and obj.background.visual is not None and obj.background.visual.type == "parent":
        found.append(f"{where}.background.visual")
    for i, el in enumerate(getattr(obj, "visual_elements", None) or []):
        if el.type == "parent":
            found.append(f"{where}.visual_elements[{i}]")
    return found


class Thumbnail(Strict):
    """Thumb criada junto com o vídeo: conteúdo `image` filho, de 1 cena."""

    output: Output | None = None  # default: o do vídeo
    settings: Settings | None = None
    scenes: list[Scene] = Field(min_length=1, max_length=1)


class ContentRequest(Strict):
    title: str = Field(min_length=1, max_length=255)
    type: Literal["video", "image"] = "video"
    preview: Literal["none", "auto", "approve"] = "auto"
    output: Output = Field(default_factory=Output)
    settings: Settings | None = None
    scenes: list[Scene] | None = Field(None, min_length=1)
    chapters: list[Chapter] | None = Field(None, min_length=1)
    parent_uid: str | None = None  # thumb de um vídeo existente (só type=image)
    thumbnail: Thumbnail | None = None  # só type=video
    publish: PublishBlock | None = None

    def _family_errors(self) -> list[str]:
        errs: list[str] = []
        if self.parent_uid is not None:
            if self.type != "image":
                errs.append("`parent_uid` só vale para type=image")
            elif len(self.all_scenes()) != 1:
                errs.append("type=image com `parent_uid` exige exatamente 1 cena")
        else:
            refs = parent_ref_fields(self.settings, "settings") if self.settings else []
            for ci, ch in enumerate(self.chapters or []):
                if ch.settings:
                    refs += parent_ref_fields(ch.settings, f"chapters[{ci}].settings")
            for pos, sc in enumerate(self.all_scenes(), 1):
                refs += parent_ref_fields(sc, f"scene {pos}")
            errs += [f"{r}: `type=parent` só vale em thumb (com `parent_uid` ou dentro de `thumbnail`)" for r in refs]
        if self.thumbnail is not None:
            if self.type != "video":
                errs.append("`thumbnail` só vale para type=video")
            if self.thumbnail.settings:
                errs += image_errors(self.thumbnail.settings, "thumbnail.settings", False)
            errs += image_errors(self.thumbnail.scenes[0], "thumbnail.scene 1", True)
        if self.publish is not None:
            n = len(self.all_scenes())
            if self.publish.youtube and (msg := format_error("youtube", None, self.type, n)):
                errs.append(msg)
            ig = self.publish.instagram
            if ig and (msg := format_error("instagram", ig.media_type, self.type, n)):
                errs.append(msg)
        return errs

    @model_validator(mode="after")
    def _shape(self):
        if (self.scenes is None) == (self.chapters is None):
            raise ValueError("informe exatamente um de `scenes` ou `chapters`")
        jerrs: list[str] = []
        for ci, ch in enumerate(self.chapters or []):
            if ch.settings:
                jerrs += transitions_scope_errors(ch.settings, f"chapters[{ci}].settings")
        for pos, sc in enumerate(self.all_scenes(), 1):
            jerrs += transitions_scope_errors(sc, f"scene {pos}")
        jerrs += self._family_errors()
        if jerrs:
            raise ValueError("; ".join(jerrs))
        if self.type == "image":
            errs: list[str] = []
            if "preview" in self.model_fields_set:
                errs.append("`preview` não é permitido em type=image")
            if self.settings:
                errs += image_errors(self.settings, "settings", False)
            for ci, ch in enumerate(self.chapters or []):
                if ch.settings:
                    errs += image_errors(ch.settings, f"chapters[{ci}].settings", False)
            for pos, sc in enumerate(self.all_scenes(), 1):
                errs += image_errors(sc, f"scene {pos}", True)
            if errs:
                raise ValueError("; ".join(errs))
        return self

    def all_scenes(self) -> list[Scene]:
        if self.scenes is not None:
            return self.scenes
        return [s for ch in self.chapters or [] for s in ch.scenes]


# ---------- respostas ----------


class ContentCreated(BaseModel):
    uid: str
    status: str
    scenes: int
    jobs: int
    thumbnail_uid: str | None = None


class Progress(BaseModel):
    done: int
    total: int


class StepStatus(BaseModel):
    step: str
    status: str
    done: int
    total: int


class SceneStatus(BaseModel):
    model_config = ConfigDict(extra="allow")  # um campo por etapa de cena (prepare, preview, ...)

    position: int
    chapter: int | None
    status: str
    preview_key: str | None = None
    preview_keys: list[str] | None = None
    output_key: str | None = None
    error: str | None = None
    approved_at: str | None = None


class ContentStatus(BaseModel):
    uid: str
    type: str
    title: str
    status: str
    preview_mode: str = "auto"
    progress: Progress
    steps: list[StepStatus]
    scenes: list[SceneStatus]
    video_key: str | None = None
    audio_key: str | None = None
    output_key: str | None = None
    error: str | None = None
    replanned: bool | None = None
    replanned_positions: list[int] = Field(default_factory=list)  # posições finais das cenas replanejadas
    parent_uid: str | None = None
    children: list[str] = Field(default_factory=list)
    publications: list[PublicationSummary] = Field(default_factory=list)


class ContentEdit(Strict):
    """PATCH /contents/{uid}. `settings` é merge patch (RFC 7396) sobre a config gravada: validado depois do merge.
    Fica `dict` (não `Settings`) porque o `tts` exige `provider` e um patch `{"tts": {"voice": ...}}` seria recusado."""

    title: str | None = Field(None, min_length=1, max_length=255)
    output: Output | None = None  # substitui settings.output inteiro
    settings: dict[str, Any] | None = None
    force: bool = False  # replaneja todas as cenas do conteúdo

    @model_validator(mode="after")
    def _title_not_null(self):
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("`title` não aceita null")
        if self.settings is not None and "output" in self.settings:
            raise ValueError("`output` não vai em settings: use o campo `output`")
        return self


class SceneRedo(Strict):
    request: Scene | None = None
    force: bool = False

    @model_validator(mode="after")
    def _transitions(self):
        if self.request is not None:
            errs = transitions_scope_errors(self.request, "request")
            if errs:
                raise ValueError("; ".join(errs))
        return self
