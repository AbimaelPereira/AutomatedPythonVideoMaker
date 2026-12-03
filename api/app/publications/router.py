from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import CurrentPrincipal
from app.core.db import get_session
from app.publications import service
from app.publications.schemas import (
    InstagramCreate, InstagramOut, InstagramPatch, InstagramSpec, PublicationList, Release, YoutubeCreate, YoutubeOut,
    YoutubePatch, YoutubeSpec,
)

router = APIRouter(prefix="/contents", tags=["publications"])
SessionDep = Annotated[Session, Depends(get_session)]


def _spec(cls, body):
    return cls.model_validate(body.model_dump(exclude={"approval"}, exclude_unset=True))


@router.post("/{uid}/publications/youtube", response_model=YoutubeOut, status_code=201)
def create_youtube(uid: str, body: YoutubeCreate, principal: CurrentPrincipal, session: SessionDep):
    return service.create(session, principal, uid, "youtube", _spec(YoutubeSpec, body), body.approval)


@router.post("/{uid}/publications/instagram", response_model=InstagramOut, status_code=201)
def create_instagram(uid: str, body: InstagramCreate, principal: CurrentPrincipal, session: SessionDep):
    return service.create(session, principal, uid, "instagram", _spec(InstagramSpec, body), body.approval)


@router.get("/{uid}/publications", response_model=PublicationList)
def list_publications(uid: str, principal: CurrentPrincipal, session: SessionDep):
    return service.list_publications(session, principal, uid)


@router.patch("/{uid}/publications/youtube/{pub_uid}", response_model=YoutubeOut)
def patch_youtube(uid: str, pub_uid: str, body: YoutubePatch, principal: CurrentPrincipal, session: SessionDep):
    return service.patch(session, principal, uid, "youtube", pub_uid, body)


@router.patch("/{uid}/publications/instagram/{pub_uid}", response_model=InstagramOut)
def patch_instagram(uid: str, pub_uid: str, body: InstagramPatch, principal: CurrentPrincipal, session: SessionDep):
    return service.patch(session, principal, uid, "instagram", pub_uid, body)


@router.post("/{uid}/publications/{network}/{pub_uid}/cancel", response_model=YoutubeOut | InstagramOut)
def cancel(uid: str, network: Literal["youtube", "instagram"], pub_uid: str, principal: CurrentPrincipal,
           session: SessionDep):
    return service.cancel(session, principal, uid, network, pub_uid)


@router.post("/{uid}/release", response_model=PublicationList)
def release(uid: str, principal: CurrentPrincipal, session: SessionDep, body: Release | None = None):
    return service.release(session, principal, uid, body.publications if body else None)
