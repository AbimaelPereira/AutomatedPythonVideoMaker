import hashlib
import json
import logging
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ulid import ULID

from app.assets.service import resolve_key
from app.contents import status as status_mod
from app.contents.models import Chapter, Content, Scene
from app.contents.schemas import ContentCreated, ContentRequest, ContentStatus, Scene as SceneSchema, image_errors
from app.contents.settings import InvalidBrandDefaults, brand_settings, effective
from app.core.auth import Principal
from app.jobs.plan import SceneBusy, build_plan, current_jobs, replan_scene
from app.remote_assets.service import slug_has_media

log = logging.getLogger(__name__)

_ASSET_FIELDS = {"source", "font", "audio_file"}


def request_hash(scene_request: dict[str, Any]) -> str:
    raw = json.dumps(scene_request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _dump(model) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_unset=True, by_alias=True)


def find_missing_assets(data: Any, loc: tuple = ()) -> list[dict]:
    """Chaves de asset (campos `source`, `font`, `audio_file`) que não existem no storage."""
    errs: list[dict] = []
    if isinstance(data, dict):
        for k, v in data.items():
            if (k in _ASSET_FIELDS or k == "sfx") and isinstance(v, str):
                path = resolve_key(v)
                is_dir = data.get("type") == "directory" and k == "source"
                # sfx de ação/counter (`"sfx": "assets/..."` ou `{source}` sem `type`): arquivo ou pasta
                either = k == "sfx" or (k == "source" and "type" not in data)
                ok = path is not None and (path.exists() if either else path.is_dir() if is_dir else path.is_file())
                if not ok:
                    errs.append({"loc": [*loc, k], "msg": "asset not found", "type": "value_error", "input": v})
            else:
                errs += find_missing_assets(v, (*loc, k))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            errs += find_missing_assets(v, (*loc, i))
    return errs


def find_missing_slugs(session: Session, data: Any, loc: tuple = ()) -> list[dict]:
    """`remote_asset.slug` inexistente ou sem mídia válida em `app_remote_assets_midia`."""
    errs: list[dict] = []
    if isinstance(data, dict):
        if data.get("type") == "remote_asset" and isinstance(data.get("slug"), str):
            if not slug_has_media(session, data["slug"]):
                errs.append({"loc": [*loc, "slug"], "msg": "remote asset slug not found or without valid media",
                             "type": "value_error", "input": data["slug"]})
        for k, v in data.items():
            errs += find_missing_slugs(session, v, (*loc, k))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            errs += find_missing_slugs(session, v, (*loc, i))
    return errs


def voice_error(content_settings: dict, output: dict, chapter_settings: dict | None, scene_req: dict,
                position: int) -> str | None:
    """Cena de vídeo sem voz efetiva e sem `duration` explícita (merge em memória)."""
    st, sc, _ = effective(content_settings, output, chapter_settings, scene_req)
    tts = st.get("tts") or {}
    if tts.get("voice") or tts.get("audio_file") or sc.get("duration") is not None:
        return None
    return f"scene {position}: cena de vídeo precisa de tts.voice ou duration"


def _own_content(session: Session, principal: Principal, uid: str) -> Content:
    c = session.scalar(select(Content).where(Content.uid == uid, Content.brand_id == principal.brand.id))
    if c is None:
        raise HTTPException(404, "Conteúdo não encontrado")
    return c


def create_content(session: Session, principal: Principal, body: ContentRequest) -> ContentCreated:
    errs = find_missing_assets(_dump(body))
    if errs:
        raise HTTPException(422, errs)
    errs = find_missing_slugs(session, _dump(body))
    if errs:
        raise HTTPException(422, errs)
    try:
        merged = brand_settings(principal.brand, body)
    except InvalidBrandDefaults:
        log.exception("defaults da marca %s inválidos", principal.brand.slug)
        raise HTTPException(500, "Defaults da marca inválidos")
    if body.type == "video":
        output = body.output.model_dump(mode="json")
        pos = 0
        groups = [(None, body.scenes)] if body.scenes is not None else [(c.settings, c.scenes) for c in body.chapters]
        for ch_settings, scs in groups:
            for sc in scs:
                pos += 1
                msg = voice_error(merged, output, _dump(ch_settings) if ch_settings else None, _dump(sc), pos)
                if msg:
                    raise HTTPException(422, msg)

    content = Content(
        uid=str(ULID()),
        brand_id=principal.brand.id,
        requested_by_user_id=principal.user.id,
        title=body.title,
        type=body.type,
        preview_mode="none" if body.type == "image" else body.preview,
        status="queued",
        request=_dump(body),
        settings={**merged, "output": body.output.model_dump(mode="json")},
    )
    session.add(content)
    session.flush()

    scenes: list[Scene] = []

    def add_scene(sc: SceneSchema, chapter_id: int | None) -> None:
        req = _dump(sc)
        s = Scene(
            content_id=content.id, chapter_id=chapter_id, position=len(scenes) + 1,
            request=req, request_hash=request_hash(req), status="pending",
        )
        scenes.append(s)
        session.add(s)

    if body.chapters is not None:
        for i, ch in enumerate(body.chapters, 1):
            chapter = Chapter(content_id=content.id, position=i, title=ch.title,
                              settings=_dump(ch.settings) if ch.settings else None)
            session.add(chapter)
            session.flush()
            for sc in ch.scenes:
                add_scene(sc, chapter.id)
    else:
        for sc in body.scenes or []:
            add_scene(sc, None)
    session.flush()

    jobs = build_plan(content, scenes)
    session.add_all(jobs)
    session.commit()
    return ContentCreated(uid=content.uid, status=content.status, scenes=len(scenes), jobs=len(jobs))


def get_status(session: Session, principal: Principal, uid: str) -> ContentStatus:
    return status_mod.build_status(session, _own_content(session, principal, uid))


def redo_scene(
    session: Session, principal: Principal, uid: str, position: int, new_request: SceneSchema | None, force: bool
) -> ContentStatus:
    content = _own_content(session, principal, uid)
    scene = session.scalar(select(Scene).where(Scene.content_id == content.id, Scene.position == position))
    if scene is None:
        raise HTTPException(404, "Cena não encontrada")

    req = _dump(new_request) if new_request is not None else scene.request
    if new_request is not None:
        errs = find_missing_assets(req)
        if content.type == "image":
            errs_img = image_errors(new_request, f"scene {position}", True)
            if errs_img:
                raise HTTPException(422, [{"loc": ["body", "request"], "msg": "; ".join(errs_img), "type": "value_error"}])
        errs += find_missing_slugs(session, req)
        if errs:
            raise HTTPException(422, errs)
        if content.type == "video":
            chapter = session.get(Chapter, scene.chapter_id) if scene.chapter_id else None
            msg = voice_error(content.settings, content.settings.get("output", {}), chapter.settings if chapter else None,
                              req, position)
            if msg:
                raise HTTPException(422, msg)
    new_hash = request_hash(req)
    if new_hash == scene.request_hash and not force:
        out = status_mod.build_status(session, content)
        out.replanned = False
        return out

    try:
        replan_scene(session, content, scene)
    except SceneBusy:
        session.rollback()
        raise HTTPException(409, "Há jobs em execução para esta cena")

    scene.request = req
    scene.request_hash = new_hash
    scene.resolved = None
    scene.preview_key = None
    scene.output_key = None
    scene.preview_ms = None
    scene.render_ms = None
    scene.error = None
    scene.status = "pending"
    if content.preview_mode == "approve":
        scene.approved_at = None
    if content.type != "image" or scene.position == 1:
        content.output_key = None
    if content.type != "image":
        content.video_key = None
        content.audio_key = None
    content.error = None
    status_mod.refresh_status(session, content)
    session.commit()
    out = status_mod.build_status(session, content)
    out.replanned = True
    return out


def approve(session: Session, principal: Principal, uid: str) -> ContentStatus:
    """Aprova os previews pendentes (tudo ou nada); libera o render_video das cenas."""
    content = _own_content(session, principal, uid)
    if content.preview_mode != "approve":
        raise HTTPException(409, "Conteúdo não usa aprovação")
    targets = list(
        session.scalars(
            select(Scene).where(Scene.content_id == content.id, Scene.approved_at.is_(None)).order_by(Scene.position)
        )
    )
    if not targets:
        raise HTTPException(409, "Nada a aprovar")
    jobs = current_jobs(session, content.id)
    not_ready = [
        s.position for s in targets
        if not any(j.type == "preview" and j.scene_id == s.id and j.status == "done" for j in jobs)
    ]
    if not_ready:
        raise HTTPException(409, f"Preview ainda não pronto: cenas {not_ready}")
    now = datetime.now()
    for s in targets:
        s.approved_at = now
    session.flush()
    status_mod.refresh_status(session, content)
    session.commit()
    return status_mod.build_status(session, content)
