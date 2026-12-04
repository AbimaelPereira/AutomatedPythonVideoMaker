from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session

from app.brands.models import Brand
from app.brands.theme import BrandTheme, check_theme


def set_theme(session: Session, brand: Brand, theme: BrandTheme) -> dict:
    """Valida o que depende da marca/storage e grava (sem `id`; os tokens ficam como vieram)."""
    if errors := check_theme(theme, brand.slug):
        raise RequestValidationError(errors)
    data = theme.model_dump(mode="json", exclude_unset=True)
    brand.theme = data
    session.commit()
    return data
