"""Viewer web somente leitura (ver viewer/README.md).

Rodar da raiz:  uv run --project api python viewer/server.py  ->  http://127.0.0.1:8780
(`VIEWER_PORT` sobrescreve a porta; o bind é sempre 127.0.0.1.)

Só GET. Sessão em `SET SESSION TRANSACTION READ ONLY`. Nunca `commit`.
"""

import os
import re
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / "api"
DIST = Path(__file__).resolve().parent / "web" / "dist"
sys.path.insert(0, str(API))
os.chdir(API)  # settings leem api/.env (relativo ao cwd)

import httpx  # noqa: E402
from fastapi import Depends, FastAPI, HTTPException, Query, Request  # noqa: E402
from fastapi.responses import FileResponse, PlainTextResponse, Response  # noqa: E402
from sqlalchemy import Integer, cast, create_engine, event, func, or_, select  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.brands.models import Brand  # noqa: E402
from app.contents.models import Chapter, Content, Scene  # noqa: E402
from app.contents.resolved import resolved_keys  # noqa: E402
from app.contents.status import build_status  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.storage import LocalStorage  # noqa: E402
from app.jobs.models import Job  # noqa: E402
from app.jobs.plan import current_jobs  # noqa: E402
from app.publications.models import (  # noqa: E402
    MODELS as PUB_MODELS,
    ACCOUNTS as PUB_ACCOUNTS,
    InstagramAccount,
    YoutubeAccount,
)

# ---------- banco: engine próprio, read-only por conexão ----------

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=3600)


@event.listens_for(engine, "connect")
def _read_only(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    try:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    finally:
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
storage = LocalStorage()


def get_session():
    with SessionLocal() as session:  # fecha = rollback; nunca commit
        yield session


# ---------- tipos (espelhados em web/src/types.ts) ----------

ContentStatusT = Literal["queued", "preparing", "prepared", "awaiting_approval", "rendering", "rendered", "failed"]
PubStatusT = Literal[
    "waiting_content", "awaiting_approval", "queued", "uploading", "scheduled", "published", "failed", "canceled"
]
NetworkT = Literal["youtube", "instagram"]

ACTIVE = ("pending", "running")
PUB_IN_PROGRESS = ("waiting_content", "queued", "uploading")
NOT_IN_PROGRESS_STATUS = ("failed", "awaiting_approval")
ALLOWED_PREFIXES = ("contents/", "assets/")
KIND_BY_EXT = {
    "image": {"png", "jpg", "jpeg", "webp", "gif", "svg"},
    "video": {"mp4", "webm", "mov"},
    "audio": {"mp3", "wav", "m4a", "ogg", "flac", "aac"},
    "font": {"ttf", "otf", "woff", "woff2"},
}

# Proxy de escrita: só /api/remote-assets vai para a API (o resto segue read-only).
REMOTE_ASSETS_API = os.environ.get("REMOTE_ASSETS_API", "http://127.0.0.1:8000").rstrip("/")
RA_SUFFIX = re.compile(r"^(?:[a-z0-9]+(?:_[a-z0-9]+)*(?:/media(?:/\d+)?)?)?$")

_SECRET = re.compile(
    r'(?i)(bearer\s+\S+|(access_token|refresh_token|token|key|signature|sig)=[^&\s"]+|ya29\.[\w-]+|EAA[\w]+)'
)


# ---------- utilitários ----------


def sanitize(text: str | None) -> str | None:
    if text is None:
        return None
    return _SECRET.sub("[oculto]", text)[:2000]


def iso_utc(dt: datetime | None) -> str | None:
    """Datetimes UTC (MySQL/publicações) -> ISO com `Z`."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def iso_local(dt: datetime | None) -> str | None:
    """Datetimes em hora local do host (jobs, approved_at) -> ISO com offset local."""
    if dt is None:
        return None
    return dt.astimezone().isoformat(timespec="milliseconds")


def _safe_key(key: Any) -> bool:
    if not isinstance(key, str) or not key or "\\" in key or "\x00" in key:
        return False
    if not key.startswith(ALLOWED_PREFIXES):
        return False
    return not any(seg.startswith(".") for seg in key.split("/"))


def _key_path(key: str) -> Path | None:
    if not _safe_key(key):
        return None
    try:
        return storage.path(key)
    except ValueError:
        return None


def _is_regular(p: Path) -> bool:
    try:
        return stat.S_ISREG(p.stat().st_mode)
    except OSError:
        return False


def url_of(key: str | None) -> str | None:
    """`/storage/<key>` se a chave é servível E o arquivo existe; senão None."""
    if key is None:
        return None
    p = _key_path(key)
    if p is None or not _is_regular(p):
        return None
    return "/storage/" + quote(key, safe="/")


def _file_size(key: str) -> int | None:
    p = _key_path(key)
    if p is None or not _is_regular(p):
        return None
    return p.stat().st_size


def _light(logo: Any) -> str | None:
    return url_of(logo.get("light")) if isinstance(logo, dict) else None


def _like(q: str) -> str:
    esc = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def _brand_or_404(session: Session, slug: str) -> Brand:
    brand = session.scalar(select(Brand).where(Brand.slug == slug, Brand.is_active == 1))
    if brand is None:
        raise HTTPException(404, "Marca não encontrada")
    return brand


ALL_SLUG = "todos"  # pseudo-marca do viewer: lista tudo, sem filtro de marca


def _brand_slugs(session: Session) -> dict[int, str]:
    return dict(session.execute(select(Brand.id, Brand.slug)).all())


def _content_or_404(session: Session, brand: Brand, uid: str) -> Content:
    content = session.scalar(select(Content).where(Content.uid == uid, Content.brand_id == brand.id))
    if content is None:
        raise HTTPException(404, "Conteúdo não encontrado")
    return content


def _preview_keys(preview_key: str | None, preview_keys: Any) -> list[str]:
    keys = preview_keys if preview_keys else ([preview_key] if preview_key else [])
    return [k for k in keys if isinstance(k, str)]


def _scene_thumb(preview_key, preview_keys, output_key) -> tuple[list[str], str | None, str | None]:
    """(preview_urls, thumb_url, output_url). thumb = preview do meio ?? output se .png ?? null."""
    previews = [u for u in (url_of(k) for k in _preview_keys(preview_key, preview_keys)) if u]
    output = url_of(output_key)
    if previews:
        thumb = previews[len(previews) // 2]
    elif output and output.endswith(".png"):
        thumb = output
    else:
        thumb = None
    return previews, thumb, output


def _resolved_scene(resolved: Any) -> dict:
    return (resolved or {}).get("scene") or {}


def _duration_of(resolved: Any) -> int | None:
    return _resolved_scene(resolved).get("duration_ms")


# ---------- agregados de jobs vigentes ----------


def _job_counts(session: Session, content_ids: list[int]) -> dict[int, dict[str, int]]:
    out = {cid: {"done": 0, "total": 0, "active": 0} for cid in content_ids}
    if not content_ids:
        return out
    rows = session.execute(
        select(Job.content_id, Job.status).where(
            Job.content_id.in_(content_ids), Job.superseded_by.is_(None), Job.status != "superseded"
        )
    ).all()
    for cid, st in rows:
        d = out[cid]
        d["total"] += 1
        d["done"] += st == "done"
        d["active"] += st in ACTIVE
    return out


def _in_progress(status: str, active: int) -> bool:
    return active > 0 and status not in NOT_IN_PROGRESS_STATUS


# ---------- publicações ----------


def _pub_items(session: Session, rows: list[tuple[str, Any]]) -> list[dict]:
    """rows = [(network, model_obj)]. Monta dicts explícitos (nunca serializa o model)."""
    if not rows:
        return []
    content_ids = {p.content_id for _, p in rows if p.content_id} | {
        p.thumbnail_content_id for _, p in rows if p.thumbnail_content_id
    }
    contents = {}
    if content_ids:
        contents = {c.id: c for c in session.scalars(select(Content).where(Content.id.in_(content_ids)))}
    slugs = _brand_slugs(session)
    accounts: dict[tuple[str, int], Any] = {}
    for net, acc_model in (("youtube", YoutubeAccount), ("instagram", InstagramAccount)):
        ids = {p.account_id for n, p in rows if n == net}
        if ids:
            for a in session.scalars(select(acc_model).where(acc_model.id.in_(ids))):
                accounts[(net, a.id)] = a
    out = []
    for net, p in rows:
        yt = net == "youtube"
        acc = accounts.get((net, p.account_id))
        if acc is None:
            account = None
        elif yt:
            account = acc.channel_title
        else:
            account = "@" + acc.username if acc.username else None
        c = contents.get(p.content_id) if p.content_id else None
        thumb = contents.get(p.thumbnail_content_id) if p.thumbnail_content_id else None
        out.append({
            "network": net,
            "uid": p.uid,
            "brand_slug": slugs.get(acc.brand_id) if acc else None,
            "status": p.status,
            "in_progress": p.status in PUB_IN_PROGRESS,
            "approval": p.approval,
            "imported": yt and p.source == "imported",
            "account": account,
            "content_uid": c.uid if c else None,
            "content_title": c.title if c else None,
            "title": p.title if yt else None,
            "text": p.description if yt else p.caption,
            "tags": p.tags if yt else None,
            "privacy": p.privacy if yt else None,
            "made_for_kids": bool(p.made_for_kids) if yt else None,
            "media_type": None if yt else p.media_type,
            "scheduled_at": iso_utc(p.scheduled_at),
            "published_at": iso_utc(p.published_at),
            "created_at": iso_utc(p.created_at),
            "external_url": p.external_url,
            "thumb_url": url_of(thumb.output_key) if thumb else None,
            "attempts": p.attempts,
            "next_attempt_at": iso_utc(p.next_attempt_at),
            "error": sanitize(p.error),
        })
    return out


# ---------- E1 marcas ----------

app = FastAPI(title="Viewer web (somente leitura)", docs_url=None, redoc_url=None, openapi_url=None)


def _brand_out(b: Brand) -> dict:
    theme = b.theme or {}
    colors = theme.get("colors") or {}
    logos = theme.get("logos")
    logo = None
    if logos is not None:
        logo = {
            "symbol_url": _light((logos or {}).get("symbol")),
            "full_url": _light((logos or {}).get("full")),
        }
    return {
        "slug": b.slug,
        "name": b.name,
        "description": b.description,
        "is_test": b.slug == "default",
        "colors": {k: colors.get(k) for k in ("bg", "fg", "muted", "accent", "surface", "on_accent")},
        "logo": logo,
    }


@app.get("/api/brands")
def list_brands(session: Session = Depends(get_session)) -> list[dict]:
    brands = session.scalars(select(Brand).where(Brand.is_active == 1)).all()
    brands = sorted(brands, key=lambda b: (b.slug == "default", b.name))
    return [_brand_out(b) for b in brands]


# ---------- E2 lista de conteúdos ----------


@app.get("/api/brands/{slug}/contents")
def list_contents(
    slug: str,
    q: str | None = None,
    status: ContentStatusT | None = None,
    type_: Literal["video", "image"] | None = Query(None, alias="type"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
) -> dict:
    conds = [Content.parent_id.is_(None)]  # filhos entram em children_count
    if slug != ALL_SLUG:
        conds.append(Content.brand_id == _brand_or_404(session, slug).id)
    slugs = _brand_slugs(session)
    if q:
        term = _like(q)
        conds.append(or_(func.lower(Content.uid).like(term, escape="\\"),
                         func.lower(Content.title).like(term, escape="\\")))
    if status:
        conds.append(Content.status == status)
    if type_:
        conds.append(Content.type == type_)
    total = session.scalar(select(func.count(Content.id)).where(*conds))
    # colunas enxutas: `request`/`settings` (JSON grande) estouram o sort do MySQL
    rows = session.execute(
        select(Content.id, Content.brand_id, Content.uid, Content.title, Content.type, Content.status, Content.error,
               Content.output_key, Content.video_key, Content.created_at, Content.updated_at)
        .where(*conds).order_by(Content.created_at.desc(), Content.id.desc())
        .limit(limit).offset(offset)
    ).all()
    ids = [c.id for c in rows]

    jobs = _job_counts(session, ids)
    scenes_by: dict[int, list] = {i: [] for i in ids}
    if ids:
        for cid, pos, pk, pks, ok in session.execute(
            select(Scene.content_id, Scene.position, Scene.preview_key, Scene.preview_keys, Scene.output_key)
            .where(Scene.content_id.in_(ids)).order_by(Scene.content_id, Scene.position)
        ).all():
            scenes_by[cid].append((pk, pks, ok))
    dur: dict[int, tuple] = {}
    if ids:
        dexpr = func.json_extract(Scene.resolved, "$.scene.duration_ms")
        for cid, n, nd, total_ms in session.execute(
            select(Scene.content_id, func.count(Scene.id), func.count(dexpr),
                   func.sum(cast(dexpr, Integer))).where(Scene.content_id.in_(ids)).group_by(Scene.content_id)
        ).all():
            dur[cid] = (n, nd, total_ms)
    children: dict[int, list] = {i: [] for i in ids}
    if ids:
        for pid, cok in session.execute(
            select(Content.parent_id, Content.output_key).where(Content.parent_id.in_(ids)).order_by(Content.id)
        ).all():
            children[pid].append(cok)
    pubs: dict[int, list] = {i: [] for i in ids}
    if ids:
        for net, model in PUB_MODELS.items():
            for cid, st in session.execute(
                select(model.content_id, model.status).where(model.content_id.in_(ids)).order_by(model.created_at)
            ).all():
                pubs[cid].append({"network": net, "status": st})

    items = []
    for c in rows:
        j = jobs[c.id]
        sc = scenes_by[c.id]
        thumbs = [_scene_thumb(pk, pks, ok)[1] for pk, pks, ok in sc]
        child_cover = next((u for u in (url_of(k) for k in children[c.id]) if u), None)
        own_png = url_of(c.output_key) if c.output_key and c.output_key.endswith(".png") else None
        n, nd, total_ms = dur.get(c.id, (0, 0, None))
        items.append({
            "uid": c.uid,
            "brand_slug": slugs.get(c.brand_id),
            "title": c.title,
            "type": c.type,
            "status": c.status,
            "in_progress": _in_progress(c.status, j["active"]),
            "progress": {"done": j["done"], "total": j["total"]},
            "created_at": iso_utc(c.created_at),
            "updated_at": iso_utc(c.updated_at),
            "scene_count": n,
            "duration_ms": int(total_ms) if n and nd == n else None,
            "cover_url": child_cover or own_png or next((t for t in thumbs if t), None)
            or url_of(c.output_key) or url_of(c.video_key)
            or next((u for u in (url_of(ok) for _, _, ok in sc) if u), None),
            "parent_uid": None,  # a lista só traz conteúdos raiz
            "children_count": len(children[c.id]),
            "publications": pubs[c.id],
            "error": sanitize(c.error),
        })
    return {"total": total, "any_in_progress": any(i["in_progress"] for i in items), "items": items}


# ---------- E3 detalhe ----------


def _content_detail_jobs(session: Session, content: Content, scenes: list[Scene]) -> list[dict]:
    pos = {s.id: s.position for s in scenes}
    jobs = current_jobs(session, content.id)
    jobs.sort(key=lambda j: (pos.get(j.scene_id) is None, pos.get(j.scene_id) or 0, j.id))
    out = []
    for j in jobs:
        dur = None
        if j.started_at and j.finished_at:
            dur = int((j.finished_at - j.started_at).total_seconds() * 1000)
        out.append({
            "id": j.id,
            "scene_position": pos.get(j.scene_id),
            "type": j.type,
            "status": j.status,
            "attempts": j.attempts,
            "error": sanitize(j.error),
            "started_at": iso_local(j.started_at),
            "finished_at": iso_local(j.finished_at),
            "duration_ms": dur,
        })
    return out


@app.get("/api/brands/{slug}/contents/{uid}")
def content_detail(slug: str, uid: str, session: Session = Depends(get_session)) -> dict:
    brand = _brand_or_404(session, slug)
    content = _content_or_404(session, brand, uid)
    st = build_status(session, content)  # base (status derivado, passos, progresso)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)))
    chapter_pos = {c.id: c.position for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))}
    jobs = current_jobs(session, content.id)
    derived = {s.position: s.status for s in st.scenes}
    sjobs: dict[int, list[Job]] = {}
    for j in jobs:
        if j.scene_id is not None:
            sjobs.setdefault(j.scene_id, []).append(j)

    scene_out = []
    durations = []
    for s in scenes:
        status = derived.get(s.position, "pending")
        active = any(j.status in ACTIVE for j in sjobs.get(s.id, []))
        previews, thumb, output = _scene_thumb(s.preview_key, s.preview_keys, s.output_key)
        sc = _resolved_scene(s.resolved)
        narration = sc.get("narration")
        dur = sc.get("duration_ms")
        durations.append(dur)
        scene_out.append({
            "position": s.position,
            "chapter": chapter_pos.get(s.chapter_id),
            "status": status,
            "in_progress": active and status not in NOT_IN_PROGRESS_STATUS,
            "duration_ms": dur,
            "approved_at": iso_local(s.approved_at),
            "preview_ms": s.preview_ms,
            "render_ms": s.render_ms,
            "error": sanitize(s.error),
            "preview_urls": previews,
            "output_url": output,
            "thumb_url": thumb,
            "has_narration": bool(narration),
            "word_count": len((narration or {}).get("words") or []) if isinstance(narration, dict) else 0,
        })

    first = scenes[0] if scenes else None
    output_cfg = None
    if first is not None:
        o = (first.resolved or {}).get("output")
        if isinstance(o, dict):
            output_cfg = {
                "ratio": o.get("ratio"), "width": o.get("width"), "height": o.get("height"),
                "quality": o.get("quality"),
            }

    jobs_active = any(j.status in ACTIVE for j in jobs)
    child_rows = session.scalars(select(Content).where(Content.parent_id == content.id).order_by(Content.id)).all()
    child_jobs = _job_counts(session, [c.id for c in child_rows])
    children = [{
        "uid": c.uid,
        "title": c.title,
        "status": c.status,
        "in_progress": _in_progress(c.status, child_jobs[c.id]["active"]),
        "thumb_url": url_of(c.output_key),
    } for c in child_rows]

    pub_rows = []
    for net, model in PUB_MODELS.items():
        pub_rows += [(net, p) for p in session.scalars(
            select(model).where(model.content_id == content.id).order_by(model.created_at))]
    publications = _pub_items(session, pub_rows)

    parent = None
    if content.parent_id:
        pc = session.get(Content, content.parent_id)
        parent = {"uid": pc.uid, "title": pc.title} if pc else None

    superseded = session.scalar(select(func.count(Job.id)).where(
        Job.content_id == content.id, or_(Job.superseded_by.is_not(None), Job.status == "superseded")))

    done = sum(j.status == "done" for j in jobs)
    return {
        "uid": content.uid,
        "title": content.title,
        "type": content.type,
        "preview_mode": content.preview_mode,
        "status": st.status,
        "in_progress": _in_progress(st.status, 1 if jobs_active else 0)
        or any(c["in_progress"] for c in children)
        or any(p["in_progress"] for p in publications),
        "progress": {"done": done, "total": len(jobs)},
        "steps": [s.model_dump() for s in st.steps],
        "created_at": iso_utc(content.created_at),
        "updated_at": iso_utc(content.updated_at),
        "error": sanitize(st.error),
        "output": output_cfg,
        "duration_ms": sum(durations) if scenes and all(d is not None for d in durations) else None,
        "video_url": url_of(content.video_key),
        "audio_url": url_of(content.audio_key),
        "output_url": url_of(content.output_key),
        "scenes": scene_out,
        "jobs": _content_detail_jobs(session, content, scenes),
        "superseded_jobs": superseded or 0,
        "parent": parent,
        "children": children,
        "publications": publications,
    }


# ---------- E4 json bruto ----------


@app.get("/api/brands/{slug}/contents/{uid}/json")
def content_json(slug: str, uid: str, session: Session = Depends(get_session)) -> dict:
    brand = _brand_or_404(session, slug)
    content = _content_or_404(session, brand, uid)
    scenes = session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)).all()
    chapter_pos = {c.id: c.position for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))}
    return {
        "request": content.request,
        "settings": content.settings,
        "scenes": [{
            "position": s.position,
            "chapter": chapter_pos.get(s.chapter_id),
            "request": s.request,
            "resolved": s.resolved,
        } for s in scenes],
    }


# ---------- E5 narração ----------


@app.get("/api/brands/{slug}/contents/{uid}/narration")
def content_narration(slug: str, uid: str, session: Session = Depends(get_session)) -> dict:
    brand = _brand_or_404(session, slug)
    content = _content_or_404(session, brand, uid)
    scenes = session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)).all()
    out = []
    subtitle = None
    for i, s in enumerate(scenes):
        res = s.resolved or {}
        sc = _resolved_scene(res)
        nar = sc.get("narration") if isinstance(sc.get("narration"), dict) else None
        req = s.request if isinstance(s.request, dict) else {}
        text = (nar or {}).get("text")
        if text is None and isinstance(req.get("narration"), str):
            text = req["narration"]
        words = [
            {"word": w.get("word"), "start_ms": w.get("start_ms"), "end_ms": w.get("end_ms")}
            for w in ((nar or {}).get("words") or []) if isinstance(w, dict)
        ]
        out.append({
            "position": s.position,
            "duration_ms": sc.get("duration_ms"),
            "text": text,
            "audio_url": url_of((nar or {}).get("audio_key")),
            "timestamps_source": (nar or {}).get("timestamps_source"),
            "words": words,
        })
        if i == 0:
            sub = (res.get("settings") or {}).get("subtitle")
            if isinstance(sub, dict):
                subtitle = {"enabled": sub.get("enabled"), "style": sub.get("style"),
                            "max_words": sub.get("max_words")}
    return {"scenes": out, "subtitle": subtitle}


# ---------- E6 assets ----------


@app.get("/api/brands/{slug}/contents/{uid}/assets")
def content_assets(slug: str, uid: str, session: Session = Depends(get_session)) -> dict:
    brand = _brand_or_404(session, slug)
    content = _content_or_404(session, brand, uid)
    u = content.uid
    used: dict[str, set[int]] = {}
    for s in session.scalars(select(Scene).where(Scene.content_id == content.id)):
        for k in resolved_keys(s.resolved or {}):
            used.setdefault(k, set()).add(s.position)

    def origin_of(key: str) -> str | None:
        if key.startswith(f"contents/{u}/assets/"):
            return "prepare"
        if key.startswith(f"contents/{u}/transitions/"):
            return "transition"
        if key.startswith("assets/"):
            return "library"
        return None

    entries: dict[str, str] = {}
    for sub, origin in ((f"contents/{u}/assets", "prepare"), (f"contents/{u}/transitions", "transition")):
        d = storage.root / sub
        if d.is_dir():
            for f in d.iterdir():
                if not f.name.startswith(".") and f.is_file():
                    entries[f"{sub}/{f.name}"] = origin
    for k in used:
        o = origin_of(k)
        if o is not None:
            entries.setdefault(k, o)

    files = []
    for key, origin in entries.items():
        ext = key.rsplit(".", 1)[-1].lower() if "." in key.rsplit("/", 1)[-1] else ""
        kind = next((kd for kd, exts in KIND_BY_EXT.items() if ext in exts), "other")
        files.append({
            "key": key,
            "url": url_of(key),
            "kind": kind,
            "origin": origin,
            "size_bytes": _file_size(key),
            "used_by": [] if origin == "transition" else sorted(used.get(key, ())),
        })
    files.sort(key=lambda f: (f["origin"], f["key"]))
    return {"files": files}


# ---------- E7 publicações ----------


@app.get("/api/brands/{slug}/publications")
def list_publications(
    slug: str,
    network: NetworkT | None = None,
    status: PubStatusT | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
) -> dict:
    brand = None if slug == ALL_SLUG else _brand_or_404(session, slug)
    nets = [network] if network else list(PUB_MODELS)
    index: list[tuple[datetime, str, str]] = []
    for net in nets:
        model, acc = PUB_MODELS[net], PUB_ACCOUNTS[net]
        conds = [] if brand is None else [model.account_id.in_(select(acc.id).where(acc.brand_id == brand.id))]
        if status:
            conds.append(model.status == status)
        for uid, k in session.execute(
            select(model.uid, func.coalesce(model.published_at, model.scheduled_at, model.created_at)).where(*conds)
        ).all():
            index.append((k, uid, net))
    index.sort(key=lambda t: (t[0], t[1]), reverse=True)
    page = index[offset:offset + limit]
    rows: list[tuple[str, Any]] = []
    for net in nets:
        uids = [u for _, u, n in page if n == net]
        if uids:
            rows += [(net, p) for p in session.scalars(select(PUB_MODELS[net]).where(PUB_MODELS[net].uid.in_(uids)))]
    pos = {(n, u): i for i, (_, u, n) in enumerate(page)}
    rows.sort(key=lambda r: pos[(r[0], r[1].uid)])
    items = _pub_items(session, rows)
    return {"any_in_progress": any(i["in_progress"] for i in items), "total": len(index), "items": items}


# ---------- E8 storage (somente leitura, allowlist) ----------


@app.get("/storage/{key:path}")
def storage_file(key: str) -> FileResponse:
    p = _key_path(key)
    if p is None or not _is_regular(p):
        raise HTTPException(404, "Arquivo não encontrado")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


# ---------- E10 remote assets (proxy para a API; única escrita do viewer) ----------


def _ra_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=REMOTE_ASSETS_API, timeout=10)


@app.api_route("/api/remote-assets{tail:path}", methods=["GET", "POST", "PATCH", "DELETE"])
async def remote_assets_proxy(tail: str, request: Request) -> Response:
    if tail and not tail.startswith("/"):
        raise HTTPException(404, "Não encontrado")
    suffix = tail[1:]
    if not RA_SUFFIX.fullmatch(suffix):
        raise HTTPException(404, "Não encontrado")
    method = request.method
    if method == "GET" and re.search(r"/media/\d+$", suffix):
        raise HTTPException(404, "Não encontrado")
    body = None
    headers = None
    if method in ("POST", "PATCH"):
        if not request.headers.get("content-type", "").startswith("application/json"):
            raise HTTPException(415, "Envie JSON (application/json)")
        body = await request.body()
        headers = {"Content-Type": "application/json"}
    params = None
    q = request.query_params.get("q")
    if method == "GET" and not suffix and q is not None:
        params = {"q": q}
    path = "/remote-assets" + ("/" + suffix if suffix else "")
    try:
        async with _ra_client() as client:
            r = await client.request(method, path, params=params, content=body, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(502, "API de remote assets indisponível")
    if r.status_code == 204:
        return Response(status_code=204)
    return Response(content=r.content, status_code=r.status_code, media_type="application/json")


# ---------- E9 SPA (catch-all GET; POST/PUT/PATCH/DELETE já dão 405) ----------


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/") or full_path == "storage" or full_path.startswith("storage/"):
        raise HTTPException(404, "Não encontrado")
    parts = [x for x in full_path.split("/") if x]
    if any(x.startswith(".") or x == ".." for x in parts) or "\\" in full_path:
        raise HTTPException(404, "Não encontrado")
    if not DIST.is_dir():
        return PlainTextResponse("rode npm run build em viewer/web")
    if parts:
        cand = (DIST / Path(*parts)).resolve()
        if cand.is_file() and cand.is_relative_to(DIST.resolve()):
            return FileResponse(cand, headers={"Cache-Control": "no-cache"})
    index = DIST / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return PlainTextResponse("rode npm run build em viewer/web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("VIEWER_PORT", 8780)))
