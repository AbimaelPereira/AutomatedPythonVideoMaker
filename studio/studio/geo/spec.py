"""Especificação de uma cena de mapa (globo 3D). Usada pelo elemento `map` e por `studio map`.

Tempos em segundos, relativos ao início do clipe. Cores `#rrggbb` ou `#rrggbbaa`.
Regiões: id de país ISO A3 ("BRA", "USA") ou A2 ("BR"), estado ISO 3166-2 ("BR-SP", "US-CA"),
todos os estados de um país ("BR-*") ou o nome em português ("São Paulo", "Estados Unidos").
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_HEX = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
Color = str
LatLon = tuple[float, float]


def _color(v: str | None) -> str | None:
    if v is not None and not _HEX.match(v):
        raise ValueError(f"cor inválida: {v!r} (use #rrggbb ou #rrggbbaa)")
    return v


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MapKey(_S):
    """Keyframe de câmera. `fit` enquadra regiões; `lat`/`lon` fixam o centro; `zoom` 1 = globo inteiro.
    O que faltar herda do keyframe anterior."""

    t: float = Field(ge=0)
    fit: list[str] | None = None
    lat: float | None = Field(None, ge=-85, le=85)
    lon: float | None = Field(None, ge=-180, le=180)
    zoom: float | None = Field(None, ge=0.5, le=60)
    padding: float = Field(0.12, ge=0, le=0.45)
    y: float = Field(0.5, ge=0.1, le=0.9)  # altura do foco na tela (fração)
    ease: str = "in_out_cubic"
    hop: bool = True  # afasta a câmera no meio de deslocamentos longos


class MapRegion(_S):
    ids: list[str] = Field(min_length=1)
    color: Color
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, ge=0)
    effect: Literal["solid", "fade", "blink", "pulse"] = "fade"
    fade: float = Field(0.35, ge=0, le=5)
    count: int = Field(3, ge=1, le=20)  # blink: quantas piscadas antes de fixar
    period: float = Field(0.5, gt=0.05, le=5)  # blink/pulse: duração de um ciclo
    opacity: float = Field(0.9, ge=0, le=1)
    outline: Color | None = None  # default: a própria cor, clareada

    @field_validator("color", "outline")
    @classmethod
    def check_color(cls, v):
        return _color(v)


class MapRoute(_S):
    points: list[LatLon | str] = Field(min_length=2, max_length=24)  # [lat, lon] ou id de região
    color: Color = "#ff5c8a"
    start: float = Field(0.0, ge=0)
    duration: float = Field(2.0, gt=0)
    ease: str = "in_out_cubic"
    width: float = Field(6.0, gt=0, le=40)  # px numa tela de 1080 de largura
    height: float = Field(0.2, ge=0, le=0.6)  # altura do arco: 0.03 + height * ângulo (rad), em raios
    arrow: bool = True
    arrow_color: Color = "#ffffff"
    flow: bool = True  # setas correndo pela rota depois de desenhada

    @field_validator("color", "arrow_color")
    @classmethod
    def check_color(cls, v):
        return _color(v)


class MapMarker(_S):
    at: LatLon | str
    label: str | None = Field(None, max_length=60)
    color: Color = "#ff5c8a"
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, ge=0)
    pulse: bool = True

    @field_validator("color")
    @classmethod
    def check_color(cls, v):
        return _color(v)


class MapStyle(_S):
    background: tuple[Color, Color] = ("#0d2c4d", "#030c18")  # centro, borda
    ocean: Color = "#0a2647"
    land: Color = "#2b5d8c"
    border: Color = "#86b9e3"  # contorno de países e costa
    state_border: Color = "#5d8fbf"
    atmosphere: Color = "#8fd3ff"
    label_bg: Color = "#061a2ecc"
    label_text: Color = "#ffffff"
    stars: bool = True
    shading: bool = True
    state_borders: list[str] = ["BRA"]  # países (ISO A3) com divisas estaduais desenhadas
    font: str | None = None  # chave do storage (.ttf) para rótulos; sem ela, fonte padrão do Pillow
    line_scale: float = Field(1.0, gt=0, le=4)

    @field_validator("background")
    @classmethod
    def check_bg(cls, v):
        for c in v:
            _color(c)
        return v

    @model_validator(mode="after")
    def check_colors(self):
        for k in ("ocean", "land", "border", "state_border", "atmosphere", "label_bg", "label_text"):
            _color(getattr(self, k))
        return self


class MapScene(_S):
    """Conteúdo do mapa, sem tamanho/tempo (o elemento `map` herda os da cena)."""

    pack: str = "assets/geo/world.npz"  # chave do storage
    camera: list[MapKey] = Field(min_length=1, max_length=32)
    regions: list[MapRegion] = []
    routes: list[MapRoute] = []
    markers: list[MapMarker] = []
    style: MapStyle = MapStyle()

    @model_validator(mode="after")
    def check_keys(self):
        ts = [k.t for k in self.camera]
        if any(b <= a for a, b in zip(ts, ts[1:])):
            raise ValueError("camera: t deve ser estritamente crescente")
        first = self.camera[0]
        if first.fit is None and (first.lat is None or first.lon is None):
            raise ValueError("camera[0] precisa de fit ou de lat+lon")
        return self

    def settle_t(self) -> float:
        """Instante em que tudo já entrou e parou (quadro de uma cena de imagem)."""
        ts = [self.camera[-1].t]
        for rg in self.regions:
            ts.append(rg.start + (rg.count * rg.period if rg.effect == "blink" else 0) + rg.fade)
        ts += [rt.start + rt.duration for rt in self.routes]
        ts += [mk.start + 0.3 for mk in self.markers]
        return max(ts) + 0.01


class MapSpec(MapScene):
    width: int = Field(1080, ge=64, le=4096)
    height: int = Field(1920, ge=64, le=4096)
    fps: int = Field(30, ge=1, le=60)
    duration: float = Field(gt=0, le=120)
