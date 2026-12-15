"""Merge de settings: system_defaults -> brand.defaults -> request.settings -> chapter.settings -> cena."""

import copy
import hashlib
import json
from typing import Any

from app.brands.models import Brand
from app.contents.defaults import DEFAULT_TTS_PROVIDER, TTS_DEFAULTS, system_defaults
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


def merge_patch(base: Any, patch: Any) -> Any:
    """RFC 7396: objeto mescla chave a chave, `null` remove a chave, lista e escalar substituem."""
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    out = copy.deepcopy(base) if isinstance(base, dict) else {}
    for k, v in patch.items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = merge_patch(out.get(k), v)
    return out


class InvalidBrandDefaults(Exception):
    """O merge deu um Settings inválido (defaults da marca ruins): erro do servidor, não do cliente."""


def brand_settings(brand: Brand, request: ContentRequest) -> dict[str, Any]:
    """`deep_merge(brand.defaults, request.settings)`, revalidado com `Settings`."""
    req = request.settings.model_dump(mode="json", exclude_unset=True, by_alias=True) if request.settings else None
    merged = deep_merge(brand.defaults, req)
    try:
        Settings.model_validate(merged)
    except Exception as e:  # pydantic ValidationError
        raise InvalidBrandDefaults(str(e)) from e
    return merged


# Campos da cena que são configuração (mesma forma de `Settings`); o resto é conteúdo da cena.
SETTINGS_KEYS = ("tts", "subtitle", "background", "transitions", "placement", "audio", "narration_fx")


def _merge_tts(layers: list[dict[str, Any] | None]) -> dict[str, Any] | None:
    """tts entre camadas: trocar de `provider` substitui (não herda campos de outro provedor)."""
    out: dict[str, Any] = {}
    for tts in layers:
        if not tts:
            continue
        if out and tts.get("provider") and tts["provider"] != out.get("provider"):
            out = {}
        out = _merge(out, tts)
    return out or None


def effective(
    content_settings: dict[str, Any] | None,
    output: dict[str, Any],
    chapter_settings: dict[str, Any] | None,
    scene_request: dict[str, Any] | None,
    content_type: str = "video",
    chapter_position: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Função pura: `system_defaults -> content(brand+request) -> capítulo -> cena`.

    Devolve `(settings, scene, audio_scope)`: config efetiva da cena (tts, subtitle, background,
    transitions, placement, audio), o restante da cena (narration, duration, visual_elements, motion,
    filters, sfx) e o escopo do sorteio da música: `scene` (a cena define `background.audio`),
    senão `chapter` (a cena tem capítulo), senão `content`.
    """
    content = {k: v for k, v in (content_settings or {}).items() if k != "output"}
    scene_request = scene_request or {}
    scene_cfg = {k: scene_request[k] for k in SETTINGS_KEYS if k in scene_request}
    scene = {k: v for k, v in scene_request.items() if k not in SETTINGS_KEYS}

    bg_audio = (scene_cfg.get("background") or {}).get("audio")
    audio_scope = "scene" if bg_audio else ("chapter" if chapter_position is not None else "content")

    layers = [content, chapter_settings, scene_cfg]
    base = system_defaults(output, content_type)
    base.pop("tts", None)
    merged = deep_merge(base, *[{k: v for k, v in (lay or {}).items() if k != "tts"} for lay in layers])

    if content_type != "image":
        tts = _merge_tts([(lay or {}).get("tts") for lay in layers])
        explicit_null = any(lay and "tts" in lay and lay["tts"] is None for lay in layers)
        if tts is not None or not explicit_null:
            tts = tts or {}
            provider = tts.get("provider") or DEFAULT_TTS_PROVIDER
            merged["tts"] = deep_merge(TTS_DEFAULTS[provider], tts, {"provider": provider})
    return merged, scene, audio_scope


def input_hash(
    content_settings: dict[str, Any] | None,
    output: dict[str, Any],
    chapter_settings: dict[str, Any] | None,
    scene_request: dict[str, Any] | None,
    content_type: str = "video",
    chapter_position: int | None = None,
) -> str:
    """Fingerprint da cena: sha256 do JSON ordenado da config efetiva (`effective`) + tipo + posição do capítulo.
    Mesmo fingerprint = mesma entrada do prepare/render, então as saídas podem ser reaproveitadas."""
    settings, scene, scope = effective(content_settings, output, chapter_settings, scene_request, content_type,
                                       chapter_position)
    raw = json.dumps({"settings": settings, "output": output, "scene": scene, "scope": scope,
                      "type": content_type, "chapter_position": chapter_position}, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()
