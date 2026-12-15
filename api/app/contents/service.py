import hashlib
import json
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session
from ulid import ULID

from app.assets.service import resolve_key
from app.contents import parent_ref
from app.contents import status as status_mod
from app.contents.models import Chapter, Content, Scene
from app.contents.schemas import (
    ContentCreated, ContentEdit, ContentRequest, ContentStatus, Scene as SceneSchema, Settings, image_errors,
    parent_ref_fields,
)
from app.contents.settings import InvalidBrandDefaults, brand_settings, effective, input_hash, merge_patch
from app.core.auth import Principal
from app.jobs.models import Job
from app.jobs.plan import SceneBusy, build_plan, current_jobs, replan_all, replan_scene, replan_scenes
from app.publications import remote as publication_remote
from app.publications import service as publications
from app.publications import state as publication_state
from app.publications.models import MODELS
from app.remote_assets.service import slug_has_media

log = logging.getLogger(__name__)

_ASSET_FIELDS = {"source", "font", "audio_file"}
_RENUMBER_OFFSET = 100000  # posições provisórias na renumeração (UNIQUE(content_id, position) não aceita swap)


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


def _merged_settings(principal: Principal, body: ContentRequest) -> dict[str, Any]:
    try:
        merged = brand_settings(principal.brand, body)
    except InvalidBrandDefaults:
        log.exception("defaults da marca %s inválidos", principal.brand.slug)
        raise HTTPException(500, "Defaults da marca inválidos")
    return {**merged, "output": body.output.model_dump(mode="json")}


def _scene_requests(body: ContentRequest) -> list[tuple[dict | None, dict]]:
    """(settings do capítulo, pedido da cena) na ordem global."""
    groups = [(None, body.scenes)] if body.scenes is not None else [(c.settings, c.scenes) for c in body.chapters]
    return [(_dump(ch) if ch else None, _dump(sc)) for ch, scs in groups for sc in scs]


def _check_refs(thumb: ContentRequest, thumb_settings: dict, parents: list, where: str) -> None:
    for ch_settings, req in _scene_requests(thumb):
        info = parent_ref.scene_info(thumb_settings, ch_settings, req, "image")
        if errors := parent_ref.ref_errors(info, parents):
            raise HTTPException(422, f"{where}: {'; '.join(errors)}")


def _parent_content(session: Session, principal: Principal, uid: str) -> Content:
    parent = session.scalar(select(Content).where(Content.uid == uid, Content.brand_id == principal.brand.id))
    if parent is None or parent.type != "video" or parent.parent_id is not None:
        raise HTTPException(422, "parent_uid: o pai deve ser um conteúdo type=video da mesma marca, sem pai")
    return parent


def _thumbnail_request(body: ContentRequest) -> ContentRequest:
    """O bloco `thumbnail` como pedido completo de um conteúdo image (`parent_uid` é preenchido na gravação)."""
    data = _dump(body.thumbnail)
    return ContentRequest.model_validate({
        **data,
        "title": f"{body.title[:247]} (thumb)",
        "type": "image",
        "output": data.get("output") or body.output.model_dump(mode="json"),
        "parent_uid": "",
    })


def _insert(session: Session, principal: Principal, body: ContentRequest, settings: dict, stored: dict,
            parent: Content | None) -> tuple[Content, int, int]:
    """Conteúdo + capítulos + cenas + jobs (sem commit)."""
    content = Content(
        uid=str(ULID()),
        brand_id=principal.brand.id,
        parent_id=parent.id if parent else None,
        requested_by_user_id=principal.user.id,
        title=body.title,
        type=body.type,
        preview_mode="none" if body.type == "image" else body.preview,
        status="queued",
        request=stored,
        settings=settings,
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
    session.flush()
    return content, len(scenes), len(jobs)


def create_content(session: Session, principal: Principal, body: ContentRequest) -> ContentCreated:
    errs = find_missing_assets(_dump(body))
    if errs:
        raise HTTPException(422, errs)
    errs = find_missing_slugs(session, _dump(body))
    if errs:
        raise HTTPException(422, errs)
    settings = _merged_settings(principal, body)
    if body.type == "video":
        output = settings["output"]
        for pos, (ch_settings, req) in enumerate(_scene_requests(body), 1):
            msg = voice_error(settings, output, ch_settings, req, pos)
            if msg:
                raise HTTPException(422, msg)

    parent = None
    if body.parent_uid is not None:
        parent = _parent_content(session, principal, body.parent_uid)
        _check_refs(body, settings, parent_ref.content_infos(session, parent), "parent")
    thumb = thumb_settings = None
    if body.thumbnail is not None:
        thumb = _thumbnail_request(body)
        thumb_settings = _merged_settings(principal, thumb)
        own = [parent_ref.scene_info(settings, ch, req, body.type) for ch, req in _scene_requests(body)]
        _check_refs(thumb, thumb_settings, own, "thumbnail")

    # publicações: valida tudo antes de gravar
    specs = {}
    if body.publish is not None:
        for network in ("youtube", "instagram"):
            spec = getattr(body.publish, network)
            if spec is not None:
                specs[network] = publications.prepare_spec(session, principal.brand.id, network, spec)
        yt = body.publish.youtube
        if yt is not None and yt.thumbnail not in (None, "auto"):
            raise HTTPException(422, "publish.youtube.thumbnail: no POST do conteúdo use \"auto\" ou null")
        if yt is not None and "thumbnail" in yt.model_fields_set and yt.thumbnail == "auto" and thumb is None:
            raise HTTPException(422, "publish.youtube.thumbnail=auto exige o campo `thumbnail`")

    content, n_scenes, n_jobs = _insert(session, principal, body, settings, _dump(body), parent)
    child = None
    if thumb is not None:
        stored = {**_dump(thumb), "parent_uid": content.uid}
        child, _, _ = _insert(session, principal, thumb, thumb_settings, stored, content)
    for network, cols in specs.items():
        thumb_id = child.id if child and network == "youtube" and body.publish.youtube.thumbnail == "auto" else None
        publications.add_publication(session, content, network, cols, body.publish.approval, thumb_id)
    session.commit()
    return ContentCreated(uid=content.uid, status=content.status, scenes=n_scenes, jobs=n_jobs,
                          thumbnail_uid=child.uid if child else None)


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
        used = parent_ref_fields(new_request, f"scene {position}")
        if used and content.parent_id is None:
            raise HTTPException(422, f"{'; '.join(used)}: `type=parent` só vale em thumb")
        if content.parent_id is not None:
            chapter = session.get(Chapter, scene.chapter_id) if scene.chapter_id else None
            info = parent_ref.scene_info(content.settings, chapter.settings if chapter else None, req, content.type)
            parent = session.get(Content, content.parent_id)
            if errors := parent_ref.ref_errors(info, parent_ref.content_infos(session, parent)):
                raise HTTPException(422, "; ".join(errors))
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
    scene.preview_keys = None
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
    publication_remote.flush_stale(session, content.id)  # envio ao publisher não confirmado: cancela já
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


# ---------- editar / refazer (PUT, PATCH, redo) ----------


@dataclass
class _Entry:
    """Uma cena na ordem final: pedido, capítulo, fingerprint e a linha existente (None = nova)."""

    req: dict[str, Any]
    ch_pos: int | None
    ch_settings: dict[str, Any] | None
    scene: Scene | None = None
    fp: str = ""
    uses_dir: bool = False


def _lock_own(session: Session, principal: Principal, uid: str) -> Content:
    c = session.scalar(
        select(Content).where(Content.uid == uid, Content.brand_id == principal.brand.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    if c is None:
        raise HTTPException(404, "Conteúdo não encontrado")
    return c


def _ordered_scenes(session: Session, content_id: int) -> list[Scene]:
    return list(session.scalars(select(Scene).where(Scene.content_id == content_id).order_by(Scene.position)))


def _fingerprint(settings: dict[str, Any], e: _Entry, content_type: str) -> tuple[str, bool]:
    """(fingerprint, usa `directory`) da cena com a config dada."""
    output = settings.get("output") or {}
    eff, scene, _ = effective(settings, output, e.ch_settings, e.req, content_type, e.ch_pos)
    fp = input_hash(settings, output, e.ch_settings, e.req, content_type, e.ch_pos)
    bg = ((eff.get("background") or {}).get("visual") or {}).get("type") == "directory"
    elements = any(el.get("type") == "directory" for el in scene.get("visual_elements") or [])
    return fp, bg or elements


def _cascade(entries: list[_Entry], full: set[int]) -> set[int]:
    """Cena com `directory` depois da primeira replanejada entra também (o sorteio depende das anteriores)."""
    if not full:
        return full
    first = min(full)
    return full | {i for i, e in enumerate(entries, 1) if i > first and e.uses_dir}


def _entries(session: Session, content: Content) -> list[_Entry]:
    chapters = {c.id: c for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))}
    out = []
    for s in _ordered_scenes(session, content.id):
        ch = chapters.get(s.chapter_id) if s.chapter_id else None
        out.append(_Entry(req=s.request, ch_pos=ch.position if ch else None,
                          ch_settings=ch.settings if ch else None, scene=s))
    return out


def _request_entries(body: ContentRequest) -> tuple[list[_Entry], list[tuple[str, dict | None]]]:
    """Cenas (ordem final) e capítulos (título, settings) do pedido PUT."""
    if body.chapters is None:
        return [_Entry(req=_dump(sc), ch_pos=None, ch_settings=None) for sc in body.scenes or []], []
    entries: list[_Entry] = []
    specs: list[tuple[str, dict | None]] = []
    for ci, ch in enumerate(body.chapters, 1):
        cs = _dump(ch.settings) if ch.settings else None
        specs.append((ch.title, cs))
        entries += [_Entry(req=_dump(sc), ch_pos=ci, ch_settings=cs) for sc in ch.scenes]
    return entries, specs


def _validate_final(session: Session, content: Content, settings: dict[str, Any],
                    chapter_settings: list[dict | None], scenes: list[_Entry]) -> None:
    """Validação do resultado final (PUT e PATCH): nada é gravado se falhar."""
    base = {k: v for k, v in settings.items() if k != "output"}
    output = settings.get("output") or {}
    errs: list[dict] = find_missing_assets({"settings": base, "chapters": chapter_settings,
                                            "scenes": [e.req for e in scenes]})
    errs += find_missing_slugs(session, {"settings": base, "chapters": chapter_settings,
                                         "scenes": [e.req for e in scenes]})
    try:
        st = Settings.model_validate(base)
    except ValidationError as e:
        errs += [{"loc": ["settings", *map(str, x["loc"])], "msg": x["msg"], "type": x["type"]}
                 for x in e.errors()]
    if errs:
        raise HTTPException(422, errs)

    msgs: list[str] = []
    if content.type == "image":
        msgs += image_errors(st, "settings", False)
        for i, ch in enumerate(chapter_settings, 1):
            if ch:
                msgs += image_errors(Settings.model_validate(ch), f"chapters[{i}].settings", False)
        for pos, e in enumerate(scenes, 1):
            msgs += image_errors(SceneSchema.model_validate(e.req), f"scene {pos}", True)
    else:
        for pos, e in enumerate(scenes, 1):
            if msg := voice_error(settings, output, e.ch_settings, e.req, pos):
                msgs.append(msg)
    if content.parent_id is not None:
        parents = parent_ref.content_infos(session, session.get(Content, content.parent_id))
        for e in scenes:
            msgs += parent_ref.ref_errors(parent_ref.scene_info(settings, e.ch_settings, e.req, content.type), parents)
    if msgs:
        raise HTTPException(422, [{"loc": ["body"], "msg": m, "type": "value_error"} for m in msgs])


def _guard(session: Session, content: Content, touched: bool) -> Content | None:
    """Antes de gravar: nada rodando e nenhuma publicação enviada no conteúdo (e no thumb, se for replanejado).
    Devolve o thumb filho (ou None)."""
    if not touched:
        return None
    child = session.scalar(
        select(Content).where(Content.parent_id == content.id).with_for_update()
        .execution_options(populate_existing=True)
    )
    ids = [content.id] + ([child.id] if child is not None else [])
    vigentes = session.scalars(
        select(Job).where(Job.content_id.in_(ids), Job.superseded_by.is_(None), Job.status != "superseded")
        .with_for_update().execution_options(populate_existing=True)
    ).all()
    if any(j.status == "running" for j in vigentes):
        raise HTTPException(409, "Há jobs em execução neste conteúdo")
    for model in MODELS.values():
        for p in session.scalars(select(model).where(or_(model.content_id.in_(ids),
                                                         model.thumbnail_content_id.in_(ids)))):
            if p.status in ("published", "scheduled", "uploading") or publication_state.maybe_sent(p):
                raise HTTPException(409, "Publicação já enviada")
    return child


def _reset_scene(s: Scene, keep_resolved: bool = False) -> None:
    if not keep_resolved:
        s.resolved = None
    s.preview_key = None
    s.preview_keys = None
    s.output_key = None
    s.preview_ms = None
    s.render_ms = None
    s.error = None
    s.status = "pending"
    s.approved_at = None


def _apply(session: Session, content: Content, child: Content | None, entries: list[_Entry], replan: set[int],
           preview_only: set[int], structure: bool, old_right: dict[int, int | None] | None,
           force_child: bool = False) -> list[int]:
    """Reseta as cenas de `replan` (posições 1-based de `entries`), replaneja, e o thumb filho se houve mudança.
    `preview_only`: só preview (resolved e prepare mantidos). Devolve as posições replanejadas."""
    positions = sorted(replan)
    changed = bool(replan) or structure
    for i in positions:
        _reset_scene(entries[i - 1].scene, keep_resolved=i in preview_only)
    if changed:
        content.error = None
        if content.type == "video":
            content.output_key = content.video_key = content.audio_key = None
        elif 1 in replan:
            content.output_key = None
        elif structure and entries:
            content.output_key = entries[0].scene.output_key  # carrossel: capa é a cena 1
    replan_scenes(
        session, content, [entries[i - 1].scene for i in positions],
        keep_prepare={entries[i - 1].scene.id for i in preview_only}, removed=structure, old_right=old_right,
    )
    if child is not None and (changed or force_child):
        for s in session.scalars(select(Scene).where(Scene.content_id == child.id)):
            _reset_scene(s)
        child.output_key = child.video_key = child.audio_key = None
        child.error = None
        replan_all(session, child)
        status_mod.refresh_status(session, child)
    status_mod.refresh_status(session, content)
    session.commit()
    publication_remote.flush_stale(session, content.id)
    if child is not None and (changed or force_child):
        publication_remote.flush_stale(session, child.id)
    return positions


def _apply_or_409(session: Session, *args, **kwargs) -> list[int]:
    try:
        return _apply(session, *args, **kwargs)
    except SceneBusy:
        session.rollback()
        raise HTTPException(409, "Há jobs em execução neste conteúdo")


def _respond(session: Session, content: Content, positions: list[int], changed: bool) -> ContentStatus:
    out = status_mod.build_status(session, content)
    out.replanned = changed
    out.replanned_positions = positions
    return out


def _write_structure(session: Session, content: Content, body: ContentRequest, settings: dict[str, Any],
                     preview: str, specs: list[tuple[str, dict | None]], entries: list[_Entry],
                     removed: list[Scene], req: dict[str, Any]) -> None:
    """PUT: cenas removidas (com jobs), capítulos, renumeração em duas fases e inserção das novas."""
    content.title = body.title
    content.preview_mode = preview
    content.settings = settings
    content.request = req
    if removed:
        ids = [s.id for s in removed]
        session.execute(delete(Job).where(Job.scene_id.in_(ids)))
        session.execute(delete(Scene).where(Scene.id.in_(ids)))
    session.execute(delete(Chapter).where(Chapter.content_id == content.id, Chapter.position > len(specs)))
    session.flush()
    for e in entries:  # fase 1: tira as existentes do caminho
        if e.scene is not None:
            e.scene.position += _RENUMBER_OFFSET
    session.flush()
    chapters = {c.position: c for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))}
    rows: dict[int, Chapter] = {}
    for i, (title, cs) in enumerate(specs, 1):
        row = chapters.get(i)
        if row is None:
            row = Chapter(content_id=content.id, position=i, title=title, settings=cs)
            session.add(row)
        else:
            row.title, row.settings = title, cs
        rows[i] = row
    session.flush()
    for i, e in enumerate(entries, 1):  # fase 2: posições finais
        chapter_id = rows[e.ch_pos].id if e.ch_pos else None
        if e.scene is not None:
            e.scene.position, e.scene.chapter_id = i, chapter_id
            e.scene.request, e.scene.request_hash = e.req, request_hash(e.req)
        else:
            e.scene = Scene(content_id=content.id, chapter_id=chapter_id, position=i, request=e.req,
                            request_hash=request_hash(e.req), status="pending")
            session.add(e.scene)
    session.flush()


def replace_content(session: Session, principal: Principal, uid: str, body: ContentRequest) -> ContentStatus:
    """PUT: o pedido completo substitui o conteúdo; só o que mudou (fingerprint) é replanejado."""
    content = _lock_own(session, principal, uid)
    if body.type != content.type:
        raise HTTPException(422, "`type` não muda em PUT")
    parent_uid = session.scalar(select(Content.uid).where(Content.id == content.parent_id)) if content.parent_id else None
    if (body.parent_uid or None) != parent_uid:
        raise HTTPException(422, "`parent_uid` não muda em PUT")
    if body.thumbnail is not None:
        raise HTTPException(422, "`thumbnail` não é editável aqui: thumb é conteúdo filho")
    if body.publish is not None:
        raise HTTPException(422, "`publish` não é editável aqui: use os endpoints de publicação")

    settings = _merged_settings(principal, body)
    entries, specs = _request_entries(body)
    _validate_final(session, content, settings, [cs for _, cs in specs], entries)

    old_settings = content.settings or {}
    old_entries = _entries(session, content)
    for e in entries:
        e.fp, e.uses_dir = _fingerprint(settings, e, content.type)
    for o in old_entries:
        o.fp, o.uses_dir = _fingerprint(old_settings, o, content.type)

    pool: dict[str, list[_Entry]] = defaultdict(list)
    for o in old_entries:
        pool[o.fp].append(o)
    for e in entries:
        if pool[e.fp]:
            e.scene = pool[e.fp].pop(0).scene
    removed = [o.scene for lst in pool.values() for o in lst]
    kept = [e.scene.id for e in entries if e.scene is not None]
    kept_set = set(kept)
    kept_old_order = [o.scene.id for o in old_entries if o.scene.id in kept_set]
    structure = bool(removed) or kept != kept_old_order  # remoção ou reordenação (a saída final muda)
    old_right = {o.scene.id: (old_entries[i + 1].scene.id if i + 1 < len(old_entries) else None)
                 for i, o in enumerate(old_entries)}

    new_preview = "none" if body.type == "image" else body.preview
    full = {i for i, e in enumerate(entries, 1) if e.scene is None}
    # remoção/reordenação: a partir da 1ª posição em que a ordem muda, cenas com `directory` são sorteadas de novo
    new_ids = [e.scene.id if e.scene is not None else None for e in entries]
    old_ids = [o.scene.id for o in old_entries]
    cut = next((i for i, (a, b) in enumerate(zip(new_ids, old_ids), 1) if a != b), None)
    if cut is None and len(new_ids) != len(old_ids):
        cut = min(len(new_ids), len(old_ids)) + 1
    if cut is not None:
        full |= {i for i, e in enumerate(entries, 1) if i >= cut and e.uses_dir}
    full = _cascade(entries, full)
    preview_only = set()
    if body.type == "video" and new_preview != content.preview_mode:
        preview_only = {i for i, e in enumerate(entries, 1) if i not in full and e.scene is not None}
    replan = full | preview_only

    parent = session.get(Content, content.parent_id) if content.parent_id else None
    req = _dump(body)
    if parent is not None:
        req["parent_uid"] = parent.uid
    child = _guard(session, content, bool(replan) or structure)
    _write_structure(session, content, body, settings, new_preview, specs, entries, removed, req)
    positions = _apply_or_409(session, content, child, entries, replan, preview_only, structure, old_right)
    return _respond(session, content, positions, bool(replan) or structure)


def _patch_settings(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Merge patch (RFC 7396); trocar o `provider` do tts substitui o tts inteiro (não herda campos do outro)."""
    tts = patch.get("tts")
    if isinstance(tts, dict) and tts.get("provider") and tts["provider"] != (base.get("tts") or {}).get("provider"):
        base = {k: v for k, v in base.items() if k != "tts"}
    return merge_patch(base, patch)


def edit_content(session: Session, principal: Principal, uid: str, body: ContentEdit) -> ContentStatus:
    """PATCH: título, `output` (substitui) e `settings` (merge patch RFC 7396). Replaneja só cena com fingerprint novo."""
    content = _lock_own(session, principal, uid)
    old_settings = content.settings or {}
    base = {k: v for k, v in old_settings.items() if k != "output"}
    if body.settings is not None:
        base = _patch_settings(base, body.settings)
    output = body.output.model_dump(mode="json") if body.output is not None else old_settings.get("output")
    settings = {**base, "output": output or {}}

    entries = _entries(session, content)
    chapter_settings = [c.settings for c in session.scalars(
        select(Chapter).where(Chapter.content_id == content.id).order_by(Chapter.position))]
    _validate_final(session, content, settings, chapter_settings, entries)

    old_fp = [_fingerprint(old_settings, e, content.type)[0] for e in entries]
    for e in entries:
        e.fp, e.uses_dir = _fingerprint(settings, e, content.type)
    full = {i for i, e in enumerate(entries, 1) if e.fp != old_fp[i - 1]}
    full = _cascade(entries, full)
    if body.force:
        full = set(range(1, len(entries) + 1))

    req = dict(content.request or {})
    title = body.title if body.title is not None else content.title
    req["title"] = title
    req["output"] = output
    if body.settings is not None:
        req["settings"] = _patch_settings(req.get("settings") or {}, body.settings)
    if "chapters" in req:
        req["chapters"] = [
            {"title": c.title, **({"settings": c.settings} if c.settings else {}),
             "scenes": [e.req for e in entries if e.ch_pos == c.position]}
            for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id).order_by(Chapter.position))
        ]
    else:
        req["scenes"] = [e.req for e in entries]

    child = _guard(session, content, bool(full))
    content.title = title
    content.settings = settings
    content.request = req
    positions = _apply_or_409(session, content, child, entries, full, set(), False, None)
    return _respond(session, content, positions, bool(full))


def redo_content(session: Session, principal: Principal, uid: str) -> ContentStatus:
    """POST redo: refaz tudo (todas as cenas, emendas, conteúdo e thumb). Nada do pedido muda."""
    content = _lock_own(session, principal, uid)
    entries = _entries(session, content)
    everything = set(range(1, len(entries) + 1))
    child = _guard(session, content, True)  # sem cenas, o thumb filho ainda é replanejado
    positions = _apply_or_409(session, content, child, entries, everything, set(), False, None, force_child=True)
    return _respond(session, content, positions, True)
