from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.contents import delete as delete_service
from app.contents import service
from app.contents.schemas import ContentCreated, ContentEdit, ContentRequest, ContentStatus, SceneRedo
from app.core.auth import CurrentPrincipal
from app.core.db import get_session

router = APIRouter(prefix="/contents", tags=["contents"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("", response_model=ContentCreated, status_code=201)
def create(body: ContentRequest, principal: CurrentPrincipal, session: SessionDep) -> ContentCreated:
    return service.create_content(session, principal, body)


@router.get("/{uid}", response_model=ContentStatus, response_model_exclude_none=False)
def get(uid: str, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.get_status(session, principal, uid)


@router.put("/{uid}", response_model=ContentStatus)
def replace(uid: str, body: ContentRequest, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.replace_content(session, principal, uid, body)


@router.patch("/{uid}", response_model=ContentStatus)
def edit(uid: str, body: ContentEdit, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.edit_content(session, principal, uid, body)


@router.post("/{uid}/redo", response_model=ContentStatus)
def redo(uid: str, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.redo_content(session, principal, uid)


@router.put("/{uid}/scenes/{position}", response_model=ContentStatus)
def redo_scene(uid: str, position: int, body: SceneRedo, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.redo_scene(session, principal, uid, position, body.request, body.force)


@router.post("/{uid}/approve", response_model=ContentStatus)
def approve(uid: str, principal: CurrentPrincipal, session: SessionDep) -> ContentStatus:
    return service.approve(session, principal, uid)


@router.delete("/{uid}", status_code=204)
def delete(uid: str, principal: CurrentPrincipal, session: SessionDep) -> Response:
    delete_service.delete_content(session, principal, uid)
    return Response(status_code=204)
