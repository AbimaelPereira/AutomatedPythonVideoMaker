from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class BrandOut(BaseModel):
    """Todas as colunas de `app_brands`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str | None
    defaults: dict[str, Any] | None
    theme: dict[str, Any] | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ThemeOut(BaseModel):
    theme: dict[str, Any] | None  # formato `BrandTheme` (app/brands/theme.py), como foi gravado
