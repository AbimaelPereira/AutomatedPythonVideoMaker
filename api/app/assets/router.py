from fastapi import APIRouter

from app.assets import service
from app.assets.schemas import Asset, AssetKind
from app.core.auth import CurrentPrincipal

router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("", response_model=list[Asset])
def list_assets(_: CurrentPrincipal, kind: AssetKind | None = None, q: str | None = None) -> list[Asset]:
    """Lista arquivos de `storage/assets/`. `kind` filtra pela pasta; `q` busca no caminho."""
    return service.list_assets(kind, q)
