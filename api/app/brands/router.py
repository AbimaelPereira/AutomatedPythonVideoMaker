from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.brands import service
from app.brands.schemas import ThemeOut
from app.brands.theme import BrandTheme
from app.core.auth import CurrentPrincipal
from app.core.db import get_session

router = APIRouter(prefix="/brand", tags=["brand"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/theme", response_model=ThemeOut)
def get_theme(principal: CurrentPrincipal):
    return {"theme": principal.brand.theme}


@router.put("/theme", response_model=ThemeOut)
def put_theme(body: BrandTheme, principal: CurrentPrincipal, session: SessionDep):
    return {"theme": service.set_theme(session, principal.brand, body)}
