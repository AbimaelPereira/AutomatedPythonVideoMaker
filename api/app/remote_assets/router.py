"""Rotas do CRUD de remote assets. Sem auth e sem escopo de marca (ver `docs/api-remote-assets.md`)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.remote_assets import service
from app.remote_assets.schemas import AssetDetail, AssetIn, AssetOut, AssetPatch, MediaIn, MediaOut, MediaPatch

router = APIRouter(prefix="/remote-assets", tags=["remote-assets"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[AssetOut])
def list_assets(session: SessionDep, q: Annotated[str | None, Query()] = None) -> list[AssetOut]:
    return service.list_assets(session, q)


@router.post("", response_model=AssetDetail, status_code=201)
def create_asset(body: AssetIn, session: SessionDep) -> AssetDetail:
    return service.create_asset(session, body)


@router.get("/{slug}", response_model=AssetDetail)
def get_asset(slug: str, session: SessionDep) -> AssetDetail:
    return service.get_asset(session, slug)


@router.patch("/{slug}", response_model=AssetDetail)
def update_asset(slug: str, body: AssetPatch, session: SessionDep) -> AssetDetail:
    return service.update_asset(session, slug, body)


@router.delete("/{slug}", status_code=204)
def delete_asset(slug: str, session: SessionDep) -> None:
    service.delete_asset(session, slug)


@router.get("/{slug}/media", response_model=list[MediaOut])
def list_media(slug: str, session: SessionDep) -> list[MediaOut]:
    return service.list_media(session, slug)


@router.post("/{slug}/media", response_model=MediaOut, status_code=201)
def create_media(slug: str, body: MediaIn, session: SessionDep) -> MediaOut:
    return service.create_media(session, slug, body)


@router.get("/{slug}/media/{media_id}", response_model=MediaOut)
def get_media(slug: str, media_id: int, session: SessionDep) -> MediaOut:
    return service.get_media(session, slug, media_id)


@router.patch("/{slug}/media/{media_id}", response_model=MediaOut)
def update_media(slug: str, media_id: int, body: MediaPatch, session: SessionDep) -> MediaOut:
    return service.update_media(session, slug, media_id, body)


@router.delete("/{slug}/media/{media_id}", status_code=204)
def delete_media(slug: str, media_id: int, session: SessionDep) -> None:
    service.delete_media(session, slug, media_id)
