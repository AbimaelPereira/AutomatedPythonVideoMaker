from typing import Any

from pydantic import BaseModel


class ThemeOut(BaseModel):
    theme: dict[str, Any] | None  # formato `BrandTheme` (app/brands/theme.py), como foi gravado
