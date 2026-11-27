from enum import StrEnum

from pydantic import BaseModel


class AssetKind(StrEnum):
    """Primeira pasta dentro de `storage/assets/`."""

    fonts = "fonts"
    music = "music"
    sfx = "sfx"
    images = "images"
    videos = "videos"
    narrations = "narrations"


class Asset(BaseModel):
    key: str  # chave usada nos JSONs de conteúdo, ex.: assets/fonts/Inter/Inter-Bold.ttf
    kind: AssetKind
    size_bytes: int
