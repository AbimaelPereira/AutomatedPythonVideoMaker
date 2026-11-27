import json
from pathlib import Path

from sqlalchemy import select

from app.brands.models import Brand
from app.core.security import generate_token
from app.users.models import ApiToken, BrandUser, User

FIXTURES = Path(__file__).parent / "fixtures" / "requests"
REAL_ASSETS = Path(__file__).resolve().parents[2] / "storage" / "assets"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def default_brand(session) -> Brand:
    return session.scalar(select(Brand).where(Brand.slug == "default"))


def token_for(session, brand: Brand | None = None, email: str = "contents@example.com") -> str:
    """Token de teste. Marca padrão: `default` (seed)."""
    brand = brand or default_brand(session)
    user = User(email=email)
    session.add(user)
    session.flush()
    session.add(BrandUser(brand_id=brand.id, user_id=user.id))
    session.flush()
    token, prefix, digest = generate_token()
    session.add(ApiToken(user_id=user.id, brand_id=brand.id, prefix=prefix, token_hash=digest))
    session.flush()
    return token


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
