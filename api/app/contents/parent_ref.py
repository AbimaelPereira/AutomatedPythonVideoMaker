"""Referência da thumb ao conteúdo pai (`{"type":"parent","scene":N,"asset":...}`, contrato 2026-12-03, 3.3/3.4).

No POST valida contra o pedido do pai; no prepare troca a referência por imagem comum apontando para o
arquivo do `resolved` do pai (vídeo -> quadro extraído). O studio não conhece a referência."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.models import Chapter, Content, Scene
from app.contents.settings import effective
from app.core import ffmpeg
from app.core.storage import LocalStorage

# elementos sem arquivo próprio (ou que são, eles mesmos, referência)
_NO_FILE = {"text_box", "highlight", "text_reveal", "progress_bar", "counter", "parent"}
_VIDEO_EXT = {"mp4", "mov", "webm", "mkv", "avi"}
_REF_FIELDS = {"type", "scene", "asset", "index", "at"}

SceneInfo = tuple[dict[str, Any], dict[str, Any]]  # (settings efetivos, campos da cena)


class ParentNotReady(Exception):
    """A cena do pai ainda não tem `resolved`: o prepare da thumb espera, sem contar tentativa."""


def scene_info(content_settings: dict, chapter_settings: dict | None, scene_request: dict,
               content_type: str) -> SceneInfo:
    output = (content_settings or {}).get("output") or {"ratio": "9:16", "quality": "high"}
    st, sc, _ = effective(content_settings, output, chapter_settings, scene_request, content_type)
    return st, sc


def _stored_info(session: Session, content: Content, scene: Scene) -> SceneInfo:
    chapter = session.get(Chapter, scene.chapter_id) if scene.chapter_id else None
    return scene_info(content.settings, chapter.settings if chapter else None, scene.request, content.type)


def content_infos(session: Session, content: Content) -> list[SceneInfo]:
    scenes = session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position))
    return [_stored_info(session, content, s) for s in scenes]


def refs(info: SceneInfo) -> list[tuple[str, dict]]:
    """(`bg` | `el_NN`, referência) de uma cena de thumb."""
    st, sc = info
    out = []
    bg = (st.get("background") or {}).get("visual")
    if bg and bg.get("type") == "parent":
        out.append(("bg", bg))
    out += [(f"el_{i:02d}", el) for i, el in enumerate(sc.get("visual_elements") or []) if el["type"] == "parent"]
    return out


def _ref_error(ref: dict, parents: list[SceneInfo]) -> str | None:
    n = ref["scene"]
    if not 1 <= n <= len(parents):
        return f"o pai não tem a cena {n}"
    st, sc = parents[n - 1]
    if ref["asset"] == "background":
        bg = (st.get("background") or {}).get("visual")
        if not bg or bg["type"] in ("color", "parent"):
            return f"o fundo da cena {n} do pai não é um arquivo ({bg['type'] if bg else 'sem fundo'})"
        return None
    elements = sc.get("visual_elements") or []
    i = ref.get("index")
    if i is None or i >= len(elements):
        return f"a cena {n} do pai não tem o elemento {i}"
    if elements[i]["type"] in _NO_FILE:
        return f"elemento {i} da cena {n} do pai é `{elements[i]['type']}` (sem arquivo)"
    return None


def ref_errors(thumb: SceneInfo, parents: list[SceneInfo]) -> list[str]:
    return [f"{slot}: {msg}" for slot, ref in refs(thumb) if (msg := _ref_error(ref, parents))]


def _parent_resolved(session: Session, parent_id: int, position: int) -> dict | None:
    return session.scalar(select(Scene.resolved).where(Scene.content_id == parent_id, Scene.position == position))


def is_ready(session: Session, content: Content, scene: Scene) -> bool:
    """Todas as cenas do pai citadas pela thumb já têm `resolved`. Cena inexistente -> pronto (o prepare falha)."""
    for _, ref in refs(_stored_info(session, content, scene)):
        exists = session.scalar(select(Scene.id).where(Scene.content_id == content.parent_id,
                                                       Scene.position == ref["scene"]))
        if exists and not _parent_resolved(session, content.parent_id, ref["scene"]):
            return False
    return True


def _source(resolved: dict, ref: dict) -> str:
    """Chave do arquivo do pai apontado pela referência."""
    if ref["asset"] == "background":
        item = (resolved["settings"].get("background") or {}).get("visual")
    else:
        elements = resolved["scene"]["visual_elements"]
        item = elements[ref["index"]] if ref["index"] < len(elements) else None
    if item and item.get("segments"):  # directory: o 1º arquivo sorteado do pai
        return item["segments"][0]["key"]
    if item and item.get("key"):
        return item["key"]
    raise ValueError(f"cena {ref['scene']} do pai: {ref['asset']} {ref.get('index', '')} não é um arquivo")


def substitute(session: Session, storage: LocalStorage, content: Content, settings: dict,
               scene: dict) -> SceneInfo:
    """Troca as referências por `{"type":"image","source":key}` (mantém placement etc.)."""
    found = dict(refs((settings, scene)))
    if not found:
        return settings, scene
    if content.parent_id is None:
        raise ValueError("referência `parent` em conteúdo sem pai")
    parents = content_infos(session, session.get(Content, content.parent_id, populate_existing=True))
    if errors := ref_errors((settings, scene), parents):
        raise ValueError("; ".join(errors))
    frames = f"contents/{content.uid}/thumb_frames"
    storage.delete_tree(frames)

    def image(slot: str) -> dict:
        ref = found[slot]
        resolved = _parent_resolved(session, content.parent_id, ref["scene"])
        if not resolved:
            raise ParentNotReady(f"cena {ref['scene']} do pai ainda sem material")
        key = _source(resolved, ref)
        if not storage.exists(key):
            raise FileNotFoundError(f"arquivo do pai sumiu: {key}")
        if key.rsplit(".", 1)[-1].lower() in _VIDEO_EXT:
            out = f"{frames}/{slot}.png"
            ffmpeg.extract_frame(storage.local_path(key), float(ref.get("at") or 0), storage.local_path(out))
            key = out
        kept = {k: v for k, v in ref.items() if slot != "bg" and k not in _REF_FIELDS}
        return {**kept, "type": "image", "source": key}

    if "bg" in found:
        settings = {**settings, "background": {**settings["background"], "visual": image("bg")}}
    elements = scene.get("visual_elements")
    if elements:
        scene = {**scene, "visual_elements": [image(f"el_{i:02d}") if el["type"] == "parent" else el
                                              for i, el in enumerate(elements)]}
    return settings, scene
