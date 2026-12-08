from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import CurrentPrincipal
from app.core.db import get_session
from app.youtube_metrics import service
from app.youtube_metrics.schemas import SyncCreate, SyncOut, VideoDetailOut, VideoList

router = APIRouter(prefix="/youtube/metrics", tags=["youtube-metrics"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/syncs", response_model=SyncOut, status_code=201)
def create_sync(body: SyncCreate, principal: CurrentPrincipal, session: SessionDep):
    return service.create_sync(session, principal, body)


@router.get("/syncs/{uid}", response_model=SyncOut)
def get_sync(uid: str, principal: CurrentPrincipal, session: SessionDep):
    return service.get_sync(session, principal, uid)


@router.get("/videos", response_model=VideoList)
def list_videos(
    principal: CurrentPrincipal,
    session: SessionDep,
    channel: int | None = None,
    fmt: Annotated[Literal["short", "long"] | None, Query(alias="format")] = None,
    published_from: datetime | None = None,
    published_to: datetime | None = None,
    order_by: str = "published_at",
    order: Literal["asc", "desc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return service.list_videos(session, principal, channel=channel, fmt=fmt, published_from=published_from,
                               published_to=published_to, order_by=order_by, order=order, limit=limit,
                               offset=offset)


@router.get("/videos/{pub_uid}", response_model=VideoDetailOut)
def get_video(pub_uid: str, principal: CurrentPrincipal, session: SessionDep):
    return service.get_video(session, principal, pub_uid)
