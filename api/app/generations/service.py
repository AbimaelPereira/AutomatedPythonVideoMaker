"""Geração IA: avulsa (fila = `app_ai_generations`, `origin='avulsa'`) e registro das chamadas do `prepare`
de conteúdo (`origin='content'`). Regras aqui; router e worker são finos.

Tempo: `created_at`/`finished_at`/`expires_at` são horários locais naïve (convenção da API). O dia da quota
é o dia civil de America/Sao_Paulo, calculado e gravado explicitamente em `created_at`."""

import logging
import mimetypes
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from ulid import ULID

from app.contents.models import Content
from app.core.auth import Principal
from app.core.config import settings
from app.core.storage import LocalStorage
from app.generations.models import AiGeneration, AiGenerationQuota
from app.generations.schemas import GenerationIn, GenerationList, GenerationOut
from app.generators import ai_image, ai_video

log = logging.getLogger(__name__)

TZ_QUOTA = ZoneInfo("America/Sao_Paulo")
MAX_ATTEMPTS = 3  # claims (inclusive os que caíram com o worker): acima disso, órfão vira failed
ERROR_MAX = 1000
ORIGIN_AVULSA = "avulsa"
ORIGIN_CONTENT = "content"


class QuotaExceeded(Exception):
    def __init__(self, model: str, limit: int, used: int):
        super().__init__(f"quota diária atingida para {model}")
        self.model, self.limit, self.used = model, limit, used


@dataclass(frozen=True)
class AvulsaJob:
    """Cópia do job da fila (sem ORM): segura depois do commit do claim."""

    id: int
    uid: str
    kind: str
    provider: str
    prompt: str
    width: int
    height: int
    params: dict[str, Any]


# ---------- helpers ----------


def requested_model(kind: str, provider: str, params: dict | None) -> str:
    """Modelo pedido resolvido: `params.model` ou o padrão do provedor (chave da quota)."""
    if (params or {}).get("model"):
        return str(params["model"])
    return ai_image.default_model(provider) if kind == "image" else ai_video.default_model(provider)


def _ttl_expires(finished: datetime) -> datetime | None:
    return finished + timedelta(days=settings.GENERATIONS_TTL_DAYS) if settings.GENERATIONS_TTL_DAYS > 0 else None


def _quota_day(now: datetime) -> tuple[datetime, datetime]:
    """Início e fim (naïve) do dia civil de America/Sao_Paulo que contém `now` (naïve, horário SP)."""
    start = datetime.combine(now.date(), time.min)
    return start, start + timedelta(days=1)


def _sp_now() -> datetime:
    return datetime.now(TZ_QUOTA).replace(tzinfo=None)


def _own_session(session: Session) -> Session:
    """Sessão de commit independente (sobrevive ao rollback do job). Em teste, savepoint da transação do teste."""
    return Session(bind=session.get_bind(), join_transaction_mode="create_savepoint", expire_on_commit=False)


def _mime(key: str | None) -> str | None:
    return mimetypes.guess_type(key)[0] if key else None


def _size(storage: LocalStorage, key: str) -> int | None:
    try:
        return storage.local_path(key).stat().st_size
    except OSError:
        return None


def _visible(session: Session, principal: Principal, uid: str) -> tuple[AiGeneration, str | None]:
    """Só o usuário que pediu (na própria marca). Outro caso -> 404."""
    row = session.execute(
        select(AiGeneration, Content.uid).outerjoin(Content, Content.id == AiGeneration.content_id)
        .where(AiGeneration.uid == uid, AiGeneration.brand_id == principal.brand.id,
               AiGeneration.requested_by_user_id == principal.user.id)
    ).first()
    if row is None:
        raise HTTPException(404, "Geração não encontrada")
    return row[0], row[1]


def to_out(row: AiGeneration, content_uid: str | None) -> GenerationOut:
    done = row.status == "done"
    return GenerationOut(
        uid=row.uid, origin=row.origin, content_uid=content_uid, kind=row.kind, provider=row.provider,
        model=row.model, model_used=row.model_used, prompt=row.prompt, width=row.width, height=row.height,
        duration_ms=row.duration_ms, status=row.status, error=row.error, cost_usd=row.cost_usd,
        file_url=f"/generations/{row.uid}/file" if done else None, created_at=row.created_at,
        finished_at=row.finished_at, expires_at=row.expires_at, expired_at=row.expired_at,
    )


# ---------- API: POST / GET ----------


def _count_used(session: Session, brand_id: int, model: str, now: datetime) -> int:
    start, end = _quota_day(now)
    return session.scalar(
        select(func.count()).select_from(AiGeneration).where(
            AiGeneration.brand_id == brand_id, AiGeneration.model == model,
            AiGeneration.created_at >= start, AiGeneration.created_at < end,
        )
    ) or 0


def create(session: Session, principal: Principal, body: GenerationIn) -> AiGeneration:
    """Cria `pending` (o worker processa). 429 (`QuotaExceeded`) se a quota diária da marca/modelo acabou.
    A linha de quota fica travada até o commit, então dois POST simultâneos não furam o limite."""
    p = body.params or {}
    model = requested_model(body.kind, body.provider, p)
    now = _sp_now()
    quota = session.scalar(
        select(AiGenerationQuota).where(AiGenerationQuota.brand_id == principal.brand.id,
                                        AiGenerationQuota.model == model).with_for_update()
    )
    if quota is not None:
        used = _count_used(session, principal.brand.id, model, now)
        if used >= quota.daily_limit:
            session.rollback()
            raise QuotaExceeded(model, quota.daily_limit, used)
    row = AiGeneration(
        uid=str(ULID()), brand_id=principal.brand.id, requested_by_user_id=principal.user.id,
        origin=ORIGIN_AVULSA, content_id=None, kind=body.kind, provider=body.provider, model=model,
        prompt=body.prompt, width=body.width, height=body.height, aspect_ratio=p.get("aspect_ratio"),
        resolution=p.get("resolution"), params=body.params, status="pending", attempts=0, created_at=now,
    )
    session.add(row)
    session.commit()
    return row


def list_generations(session: Session, principal: Principal, kind: str | None, status: str | None,
                     limit: int, offset: int) -> GenerationList:
    base = [AiGeneration.brand_id == principal.brand.id, AiGeneration.requested_by_user_id == principal.user.id]
    if kind:
        base.append(AiGeneration.kind == kind)
    if status:
        base.append(AiGeneration.status == status)
    total = session.scalar(select(func.count()).select_from(AiGeneration).where(*base)) or 0
    rows = session.execute(
        select(AiGeneration, Content.uid).outerjoin(Content, Content.id == AiGeneration.content_id)
        .where(*base).order_by(AiGeneration.created_at.desc(), AiGeneration.id.desc())
        .limit(limit).offset(offset)
    ).all()
    return GenerationList(items=[to_out(r, cu) for r, cu in rows], total=total, limit=limit, offset=offset)


def get(session: Session, principal: Principal, uid: str) -> GenerationOut:
    row, cu = _visible(session, principal, uid)
    return to_out(row, cu)


def file_path(session: Session, principal: Principal, uid: str, storage: LocalStorage) -> tuple[str, str]:
    """(caminho no disco, mime) do arquivo. 404 outro usuário; 410 expirado; 409 não está pronto."""
    row, _ = _visible(session, principal, uid)
    if row.status == "expired":
        raise HTTPException(410, "Arquivo expirado")
    if row.status != "done":
        raise HTTPException(409, f"Geração não está pronta (status {row.status})")
    path = storage.local_path(row.storage_key)
    if not path.is_file():  # apagado fora da limpeza (ou pasta removida): não é 500
        raise HTTPException(410, "Arquivo não existe mais")
    return str(path), row.mime or _mime(row.storage_key) or "application/octet-stream"


# ---------- avulsa: worker ----------


def claim_avulsa(session: Session, generation_id: int | None = None) -> AvulsaJob | None:
    """Pega a 1ª avulsa `pending` (SKIP LOCKED: vários workers não pegam a mesma): -> running, attempts+1.
    `generation_id` restringe a uma linha (testes)."""
    q = select(AiGeneration).where(AiGeneration.origin == ORIGIN_AVULSA, AiGeneration.status == "pending")
    if generation_id is not None:
        q = q.where(AiGeneration.id == generation_id)
    row = session.scalar(q.order_by(AiGeneration.id).limit(1).with_for_update(skip_locked=True))
    if row is None:
        session.rollback()
        return None
    row.status = "running"
    row.started_at = datetime.now()
    row.finished_at = None
    row.attempts += 1
    job = AvulsaJob(row.id, row.uid, row.kind, row.provider, row.prompt, row.width, row.height, dict(row.params or {}))
    session.commit()
    return job


def call_provider(job: AvulsaJob, storage: LocalStorage) -> dict[str, Any]:
    """Chama o provedor. Arquivo em `generations/<uid>/output.<ext>`. Levanta em falha."""
    spec = {"provider": job.provider, "prompt": job.prompt, "width": job.width, "height": job.height,
            "params": job.params}
    dest = f"generations/{job.uid}/output"
    fn = ai_image.generate if job.kind == "image" else ai_video.generate
    return fn(spec, storage, dest)


def settle_done(session: Session, job_id: int, meta: dict[str, Any], storage: LocalStorage) -> None:
    row = session.get(AiGeneration, job_id)
    now = datetime.now()
    row.status = "done"
    row.storage_key = meta["key"]
    row.mime = _mime(meta["key"])
    row.size_bytes = _size(storage, meta["key"])
    row.width, row.height = meta["width"], meta["height"]
    row.duration_ms = meta.get("duration_ms") or None
    row.model_used = meta.get("model")
    row.error = None
    row.finished_at = now
    row.expires_at = _ttl_expires(now)
    session.commit()


def settle_failed(session: Session, job_id: int, error: str) -> None:
    row = session.get(AiGeneration, job_id)
    now = datetime.now()
    row.status = "failed"
    row.error = error[:ERROR_MAX]
    row.finished_at = now
    row.expires_at = _ttl_expires(now)
    session.commit()


def recover_orphans(session: Session) -> list[str]:
    """Partida do worker: `running` órfão. Avulsa -> pending (se attempts < MAX_ATTEMPTS) ou failed.
    Conteúdo -> failed (o job de conteúdo que caiu é retentado e registra uma nova linha)."""
    now = datetime.now()
    orphans = list(session.scalars(select(AiGeneration).where(AiGeneration.status == "running")))
    out = []
    for row in orphans:
        base = f"worker interrompido durante a execução (tentativa {row.attempts})"
        if row.origin == ORIGIN_AVULSA and row.attempts < MAX_ATTEMPTS:
            row.status, row.error, row.started_at = "pending", base, None
        else:
            row.status = "failed"
            row.error = base if row.origin == ORIGIN_CONTENT else f"{base}; limite de {MAX_ATTEMPTS} tentativas"
            row.finished_at = now
            if row.origin == ORIGIN_AVULSA:
                row.expires_at = _ttl_expires(now)
        out.append(row.uid)
    session.commit()
    return out


def purge_expired(session: Session, storage: LocalStorage | None = None, now: datetime | None = None) -> list[str]:
    """Apaga o arquivo das avulsas vencidas (`expires_at <= now`) e marca `expired`. Conteúdo nunca entra aqui."""
    storage = storage or LocalStorage()
    now = now or datetime.now()
    rows = list(session.scalars(
        select(AiGeneration).where(AiGeneration.origin == ORIGIN_AVULSA,
                                   AiGeneration.status.in_(("done", "failed")),
                                   AiGeneration.expires_at.is_not(None), AiGeneration.expires_at <= now)
    ))
    for row in rows:
        storage.delete_tree(f"generations/{row.uid}")
        row.status, row.storage_key, row.expired_at = "expired", None, now
    session.commit()
    if rows:
        log.info("gerações IA: %d avulsa(s) expirada(s) e apagada(s)", len(rows))
    return [r.uid for r in rows]


# ---------- conteúdo: registro das chamadas do prepare ----------


def start_content_call(session: Session, content: Content, spec: dict[str, Any]) -> int:
    """Linha `origin='content'` no momento da chamada ao provedor (commit próprio). -> id."""
    params = dict(spec.get("params") or {})
    provider = spec.get("provider") or "pollinations"
    kind = spec["content_type"]
    now = _sp_now()
    with _own_session(session) as s:
        row = AiGeneration(
            uid=str(ULID()), brand_id=content.brand_id, requested_by_user_id=content.requested_by_user_id,
            origin=ORIGIN_CONTENT, content_id=content.id, kind=kind, provider=provider,
            model=requested_model(kind, provider, params), prompt=spec["prompt"], width=spec["width"],
            height=spec["height"], aspect_ratio=params.get("aspect_ratio"), resolution=params.get("resolution"),
            params=params or None, status="running", attempts=1, started_at=now, created_at=now,
        )
        s.add(row)
        s.commit()
        return row.id


def finish_content_call(session: Session, row_id: int, meta: dict[str, Any], storage: LocalStorage) -> None:
    """Terminou com arquivo. Se o conteúdo foi apagado durante a chamada, a linha vira expired."""
    now = datetime.now()
    with _own_session(session) as s:
        row = s.get(AiGeneration, row_id)
        if row is None:
            return
        row.finished_at = now
        if row.content_id is None:  # conteúdo apagado enquanto gerava: não expõe o arquivo
            row.status, row.expired_at = "expired", now
        else:
            row.status = "done"
            row.storage_key = meta["key"]
            row.mime = _mime(meta["key"])
            row.size_bytes = _size(storage, meta["key"])
            row.width, row.height = meta["width"], meta["height"]
            row.duration_ms = meta.get("duration_ms") or None
            row.model_used = meta.get("model")
        s.commit()


def fail_content_call(session: Session, row_id: int, error: BaseException) -> None:
    with _own_session(session) as s:
        row = s.get(AiGeneration, row_id)
        if row is None:
            return
        row.status = "failed"
        row.error = f"{type(error).__name__}: {error}"[:ERROR_MAX]
        row.finished_at = datetime.now()
        s.commit()


def expire_content_generations(session: Session, content_ids: list[int], now: datetime) -> None:
    """Conteúdo apagado (banco ou pasta): linhas `origin='content'` viram `expired`, sem chave.
    `content_id` vai a NULL pela FK (ON DELETE SET NULL) quando o conteúdo sai do banco."""
    if not content_ids:
        return
    session.execute(
        update(AiGeneration)
        .where(AiGeneration.origin == ORIGIN_CONTENT, AiGeneration.content_id.in_(content_ids))
        .values(status="expired", storage_key=None, expired_at=now)
        .execution_options(synchronize_session=False)
    )
