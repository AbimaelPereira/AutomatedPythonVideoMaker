"""Merge de settings: brand.defaults -> request.settings -> chapter.settings -> cena."""

import copy
from typing import Any

from app.brands.models import Brand
from app.contents.schemas import ContentRequest, Settings


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)  # null explícito remove a chave herdada
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif isinstance(v, dict):
            out[k] = _merge({}, v)
        else:
            out[k] = copy.deepcopy(v)  # lista substitui inteira
    return out


def deep_merge(*layers: dict[str, Any] | None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for layer in layers:
        if layer:
            result = _merge(result, layer)
    return result


class InvalidBrandDefaults(Exception):
    """O merge deu um Settings inválido (defaults da marca ruins): erro do servidor, não do cliente."""


def brand_settings(brand: Brand, request: ContentRequest) -> dict[str, Any]:
    """`deep_merge(brand.defaults, request.settings)`, revalidado com `Settings`."""
    req = request.settings.model_dump(mode="json", exclude_unset=True) if request.settings else None
    merged = deep_merge(brand.defaults, req)
    try:
        Settings.model_validate(merged)
    except Exception as e:  # pydantic ValidationError
        raise InvalidBrandDefaults(str(e)) from e
    return merged
