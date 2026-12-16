from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.assets.router import router as assets_router
from app.brands.router import router as brands_router
from app.brands.schemas import BrandOut
from app.contents.router import router as contents_router
from app.core.auth import CurrentPrincipal
from app.core.db import get_session
from app.core.validation import validation_handler
from app.generations.router import router as generations_router
from app.publications.router import router as publications_router
from app.remote_assets.router import router as remote_assets_router
from app.youtube_metrics.router import router as youtube_metrics_router

app = FastAPI(title="AutomatedPythonVideoMaker API")
app.add_exception_handler(RequestValidationError, validation_handler)
app.include_router(assets_router)
app.include_router(brands_router)
app.include_router(contents_router)
app.include_router(generations_router)
app.include_router(publications_router)
app.include_router(remote_assets_router)
app.include_router(youtube_metrics_router)


@app.get("/health")
def health(session: Session = Depends(get_session)) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/me")
def me(principal: CurrentPrincipal) -> dict:
    return {
        "user": {"id": principal.user.id, "email": principal.user.email, "name": principal.user.name},
        "brand": BrandOut.model_validate(principal.brand),
    }
