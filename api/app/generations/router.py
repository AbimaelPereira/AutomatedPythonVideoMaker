from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.core.auth import CurrentPrincipal
from app.core.db import get_session
from app.core.storage import LocalStorage
from app.generations import service
from app.generations.schemas import GenerationIn, GenerationList, GenerationOut

router = APIRouter(prefix="/generations", tags=["generations"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("", response_model=GenerationOut, status_code=201)
def create(body: GenerationIn, principal: CurrentPrincipal, session: SessionDep):
    try:
        row = service.create(session, principal, body)
    except service.QuotaExceeded as e:
        return JSONResponse(status_code=429, content={
            "detail": "Quota diária atingida para este modelo", "limit": e.limit, "used": e.used, "model": e.model,
        })
    return service.to_out(row, None)


@router.get("", response_model=GenerationList)
def list_(
    principal: CurrentPrincipal, session: SessionDep,
    kind: Annotated[str | None, Query(pattern="^(image|video)$")] = None,
    status: Annotated[str | None, Query(pattern="^(pending|running|done|failed|expired)$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> GenerationList:
    return service.list_generations(session, principal, kind, status, limit, offset)


@router.get("/{uid}", response_model=GenerationOut)
def get(uid: str, principal: CurrentPrincipal, session: SessionDep) -> GenerationOut:
    return service.get(session, principal, uid)


@router.get("/{uid}/file")
def file(uid: str, principal: CurrentPrincipal, session: SessionDep) -> FileResponse:
    path, mime = service.file_path(session, principal, uid, LocalStorage())
    return FileResponse(path, media_type=mime)
