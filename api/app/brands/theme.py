"""Tema visual da marca (`app_brands.theme`).

`BrandTheme` valida forma, formato e contraste; `check_theme` valida o que depende do storage, da marca
e dos tokens (fontes, logos, extras). Tokens e contraste espelham `templates/` (mesma sintaxe).
"""

import re
import struct
from typing import Annotated, Any

from pydantic import AfterValidator, Field, TypeAdapter, ValidationError, ValidationInfo, field_validator, model_validator

from app.contents.catalogs import EASINGS
from app.contents.schemas import AssetKey, Strict, SubtitleStyle, VisualElement
from app.core.storage import LocalStorage
from app.core.validation import printable

BRAND_H = 120  # faixa do topo da safe area reservada aos extras do tema
MIN_CONTRAST = 4.5
CONTRAST_PAIRS = {"fg": "bg", "on_accent": "accent"}  # texto -> fundo
ALERT_AGAINST = ("bg", "surface")  # papéis opcionais alert/warn: contraste contra estes
EXTRA_TYPES = ("text_box", "icon", "image", "html")
EXTRA_META = ("id", "allow_overlap", "bleed", "when", "html_file", "only")  # não vão ao request
FONT_PREFIX = "assets/fonts/"
LOGO_SIZES = {"symbol": (1024, 1024), "full": (2048, 512)}
TOKEN = re.compile(r"\{\{\s*([a-z]+)\.([a-z0-9_]+)\s*\}\}")


# ---------- contraste (WCAG) ----------


def luminance(color: str) -> float:
    """Luminância relativa de `#RRGGBB`."""

    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(int(color[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ---------- schema ----------

HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


def _font_prefix(v: str) -> str:
    if not v.startswith(FONT_PREFIX):
        raise ValueError(f"fonte deve estar em `{FONT_PREFIX}`")
    return v


FontKey = Annotated[AssetKey, AfterValidator(_font_prefix)]


def _easing(v: str) -> str:
    if v not in EASINGS:
        raise ValueError(f"easing `{v}` fora do catálogo")
    return v


Easing = Annotated[str, AfterValidator(_easing)]
Duration = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class ThemeColors(Strict):
    # a ordem importa: o contraste é checado no texto (`fg`, `on_accent`, `alert`, `warn`) contra o fundo já validado
    bg: HexColor
    surface: HexColor
    fg: HexColor
    muted: HexColor
    accent: HexColor
    on_accent: HexColor
    alert: HexColor | None = None  # ausente = accent
    warn: HexColor | None = None  # ausente = accent

    @field_validator("fg", "on_accent")
    @classmethod
    def _contrast(cls, v: str, info: ValidationInfo) -> str:
        against = CONTRAST_PAIRS[info.field_name]
        if against in info.data and (ratio := contrast_ratio(v, info.data[against])) < MIN_CONTRAST:
            raise ValueError(f"contraste {info.field_name}/{against} {ratio:.2f} (mín. {MIN_CONTRAST})")
        return v

    @field_validator("alert", "warn")
    @classmethod
    def _contrast_optional(cls, v: str | None, info: ValidationInfo) -> str | None:
        """Papel opcional (ausente = accent): precisa ler bem sobre `bg` e `surface`."""
        if v is None:
            return v
        for against in ALERT_AGAINST:
            if against in info.data and (ratio := contrast_ratio(v, info.data[against])) < MIN_CONTRAST:
                raise ValueError(f"contraste {info.field_name}/{against} {ratio:.2f} (mín. {MIN_CONTRAST})")
        return v


class ThemeFonts(Strict):
    title: FontKey
    body: FontKey
    label: FontKey
    mono: FontKey | None = None  # ausente = fonts.body


class ThemeSubtitle(Strict):
    font: FontKey
    font_size: int = Field(gt=0)
    color: HexColor
    highlight_color: HexColor
    stroke_color: HexColor
    stroke_width: int = Field(ge=0)
    style: SubtitleStyle
    max_words: int = Field(ge=1, le=12)  # teto do `settings.subtitle` do pedido


class LogoPair(Strict):
    light: AssetKey  # para fundo claro
    dark: AssetKey  # para fundo escuro


class ThemeLogos(Strict):
    symbol: LogoPair
    full: LogoPair | None = None


class ThemeValues(Strict):
    ease: Easing
    ease_exit: Easing
    ease_move: Easing
    dur_fast: Duration
    dur_normal: Duration
    dur_slow: Duration
    handle: str = Field(min_length=1, max_length=40)


class BrandTheme(Strict):
    colors: ThemeColors
    fonts: ThemeFonts
    subtitle: ThemeSubtitle
    logos: ThemeLogos | None = None
    values: ThemeValues
    extras: list[dict[str, Any]]

    @model_validator(mode="before")
    @classmethod
    def _drop_id(cls, data):
        """`id` dos arquivos de tema é aceito e descartado."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k != "id"}
        return data


# ---------- tokens ----------


class TokenError(ValueError):
    def __init__(self, path: tuple, message: str):
        super().__init__(message)
        self.path = path


def token_scope(theme: BrandTheme) -> dict[str, dict[str, Any]]:
    logos = {}
    if theme.logos is not None:
        for kind in LOGO_SIZES:
            pair = getattr(theme.logos, kind)
            if pair is not None:
                logos |= {f"{kind}_light": pair.light, f"{kind}_dark": pair.dark}
    colors = theme.colors.model_dump()
    colors["alert"] = colors["alert"] or colors["accent"]
    colors["warn"] = colors["warn"] or colors["accent"]
    fonts = theme.fonts.model_dump()
    fonts["mono"] = fonts["mono"] or fonts["body"]
    return {"colors": colors, "fonts": fonts,
            "theme": theme.values.model_dump(), "logos": logos}


def resolve_tokens(value: Any, scope: dict, path: tuple = ()) -> Any:
    """Troca `{{grupo.nome}}`; string que é só o token preserva o tipo do valor."""
    if isinstance(value, dict):
        return {k: resolve_tokens(v, scope, (*path, k)) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_tokens(v, scope, (*path, i)) for i, v in enumerate(value)]
    if not isinstance(value, str):
        return value

    def get(m: re.Match):
        group, name = m.group(1), m.group(2)
        if name not in scope.get(group, {}):
            raise TokenError(path, f"token sem valor no tema: {m.group(0)}")
        return scope[group][name]

    whole = TOKEN.fullmatch(value)
    return get(whole) if whole else TOKEN.sub(lambda m: str(get(m)), value)


# ---------- checagens com contexto (storage, marca, tokens) ----------

_element = TypeAdapter(VisualElement)


def _error(loc: tuple, msg: str) -> dict:
    return {"type": "value_error", "loc": ("body", *loc), "msg": msg}


def _is_file(storage: LocalStorage, key: str) -> bool:
    try:
        return storage.local_path(key).is_file()
    except (OSError, ValueError):  # nome longo demais, byte nulo
        return False


def _png_problem(storage: LocalStorage, key: str, size: tuple[int, int]) -> str | None:
    """Lê só o cabeçalho (assinatura + IHDR)."""
    if not _is_file(storage, key):
        return f"arquivo não encontrado: {key}"
    with storage.local_path(key).open("rb") as f:
        head = f.read(33)
    if len(head) < 33 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return f"não é um PNG: {key}"
    width, height, _, color_type = struct.unpack(">IIBB", head[16:26])
    if color_type not in (4, 6):  # cinza+alfa, RGBA
        return f"PNG sem canal alfa: {key}"
    if (width, height) != size:
        return f"dimensão {width}x{height} (esperado {size[0]}x{size[1]}): {key}"
    return None


def _logo_errors(theme: BrandTheme, brand_slug: str, storage: LocalStorage) -> list[dict]:
    if theme.logos is None:
        return []
    prefix = f"assets/images/brands/{brand_slug}/"
    errors = []
    for kind, size in LOGO_SIZES.items():
        pair = getattr(theme.logos, kind)
        if pair is None:
            continue
        for tone in ("light", "dark"):
            key = getattr(pair, tone)
            problem = (_png_problem(storage, key, size) if key.startswith(prefix)
                       else f"logo deve estar em `{prefix}`")
            if problem:
                errors.append(_error(("logos", kind, tone), problem))
    return errors


def _band_errors(el: dict, loc: tuple) -> list[dict]:
    """O extra precisa caber na faixa 0..BRAND_H do topo da safe area (só dá para checar em px)."""
    anchor = (el.get("placement") or {}).get("anchor")
    y = anchor[1] if anchor else None
    if not isinstance(y, int) or not 0 <= y <= BRAND_H:
        return [_error((*loc, "placement", "anchor", 1), f"y obrigatório, em px, entre 0 e {BRAND_H}")]
    height = el.get("max_height")
    if height is not None and (not isinstance(height, int) or y + height > BRAND_H):
        return [_error((*loc, "max_height"), f"em px, com `y + max_height <= {BRAND_H}`")]
    return []


def _extra_errors(raw: dict, scope: dict, loc: tuple) -> list[dict]:
    if raw.get("type") not in EXTRA_TYPES:
        return [_error((*loc, "type"), f"`type` deve ser um de: {', '.join(EXTRA_TYPES)}")]
    try:
        el = resolve_tokens({k: v for k, v in raw.items() if k not in EXTRA_META}, scope)
    except TokenError as e:
        return [_error((*loc, *e.path), str(e))]
    try:
        _element.validate_python(el)
    except ValidationError as e:
        # err["loc"][0] é a tag da união discriminada (o `type`)
        return [_error((*loc, *err["loc"][1:]), err["msg"]) for err in e.errors()]
    return _band_errors(el, loc)


def _text_errors(value: Any, loc: tuple) -> list[dict]:
    """Surrogate solto passa no JSON, mas não grava nem volta na resposta."""
    if isinstance(value, dict):
        return [e for k, v in value.items() for e in _text_errors(k, (*loc, k)) + _text_errors(v, (*loc, k))]
    if isinstance(value, list):
        return [e for i, v in enumerate(value) for e in _text_errors(v, (*loc, i))]
    if isinstance(value, str) and printable(value) != value:
        return [_error(loc, "texto com caractere Unicode inválido")]
    return []


def check_theme(theme: BrandTheme, brand_slug: str) -> list[dict]:
    """Erros no formato do 422 do FastAPI (lista vazia = ok)."""
    if errors := _text_errors(theme.model_dump(), ()):
        return errors
    storage = LocalStorage()
    fonts = {("fonts", name): key for name, key in theme.fonts.model_dump().items() if key is not None}
    fonts[("subtitle", "font")] = theme.subtitle.font
    errors = [_error(loc, f"fonte não encontrada: {key}") for loc, key in fonts.items() if not _is_file(storage, key)]
    errors += _logo_errors(theme, brand_slug, storage)
    scope = token_scope(theme)
    for i, raw in enumerate(theme.extras):
        errors += _extra_errors(raw, scope, ("extras", i))
    return errors
