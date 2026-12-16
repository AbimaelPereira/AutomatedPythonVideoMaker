"""Excluir conteúdo: `DELETE /contents/{uid}` (contrato 2026-12-15-excluir-conteudo).

Banco primeiro (lock, regras, cascata das FKs, COMMIT); depois o storage. Falha no storage após o
COMMIT: log de erro e 204 (pasta órfã, `worker/cleanup.py` `purge` recolhe). Job `running` não
bloqueia: o worker descarta o job apagado (`worker/loop.py`) e remove a pasta que recriar."""

import logging
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.contents.models import Content
from app.core import clients
from app.core.auth import Principal
from app.core.external import ExternalError
from app.core.storage import LocalStorage
from app.generations.service import expire_content_generations
from app.jobs.models import Job
from app.publications import state
from app.publications.models import MODELS, InstagramPublication

log = logging.getLogger(__name__)

MSG_PUBLISHED = "Publicação já publicada"
MSG_ACTIVE = "Publicação agendada ou já enviada: cancele antes"
MSG_THUMB = "Thumb em uso por publicação ativa"
MSG_DEADLOCK = "Conflito de concorrência: tente de novo"
MYSQL_DEADLOCK = 1213
DELETE_POST_TIMEOUT_S = 15  # abaixo do innodb_lock_wait_timeout (50s): o DELETE segura o lock do conteúdo


def storage_keys(uid: str) -> tuple[str, str]:
    """Pastas do conteúdo no storage: os arquivos e o dump de debug (`DEBUG_DUMP_INPUT`)."""
    return f"contents/{uid}", f"_debug/{uid}"


def remove_dirs(storage: LocalStorage, uid: str) -> None:
    """Apaga as pastas do conteúdo. Erro vira log (nunca propaga: o banco já mudou)."""
    for key in storage_keys(uid):
        try:
            storage.delete_tree(key)
            if storage.exists(key):  # rmtree com ignore_errors: resto que não saiu
                log.error("storage: %s não foi totalmente apagado", key)
        except Exception:  # noqa: BLE001
            log.exception("storage: falha ao apagar %s", key)


def _lock_targets(session: Session, principal: Principal, uid: str) -> list[Content]:
    """O conteúdo e o thumb filho (se houver), travados. Ordem: conteúdo -> filho -> jobs -> publicações."""
    content = session.scalar(
        select(Content).where(Content.uid == uid, Content.brand_id == principal.brand.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    if content is None:
        raise HTTPException(404, "Conteúdo não encontrado")
    child = session.scalar(
        select(Content).where(Content.parent_id == content.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    return [content] + ([child] if child is not None else [])


def _publications(session: Session, ids: set[int]) -> list:
    out = []
    for model in MODELS.values():
        q = select(model).where(or_(model.content_id.in_(ids), model.thumbnail_content_id.in_(ids)))
        out += session.scalars(q.with_for_update().execution_options(populate_existing=True)).all()
    return out


def _check_publications(pubs: list, ids: set[int]) -> None:
    for p in pubs:
        if p.content_id in ids and p.status == "published":
            raise HTTPException(409, MSG_PUBLISHED)
        if p.content_id in ids and (p.status in ("scheduled", "uploading") or state.maybe_sent(p)):
            raise HTTPException(409, MSG_ACTIVE)
    for p in pubs:  # thumb apagado com publicação ativa de outro conteúdo (SET NULL silenciaria)
        if p.thumbnail_content_id in ids and p.content_id not in ids and p.status != "canceled":
            raise HTTPException(409, MSG_THUMB)


def _cancel_unconfirmed(pubs: list, ids: set[int]) -> None:
    """Instagram com `remote_id` sem `sent_at`: apaga no publisher antes do COMMIT."""
    for p in pubs:
        if p.content_id not in ids or not isinstance(p, InstagramPublication) or not state.unconfirmed(p):
            continue
        try:
            clients.publisher().delete_post(p.remote_id, timeout=DELETE_POST_TIMEOUT_S)
        except ExternalError as e:
            if e.status == 404:  # já removido no publisher: segue
                continue
            if e.status == 409:  # publicado ou em publicação: não apaga
                raise HTTPException(409, MSG_ACTIVE)
            raise HTTPException(502, str(e))
        except RuntimeError as e:  # publisher sem configuração
            raise HTTPException(502, str(e))


def delete_content(session: Session, principal: Principal, uid: str) -> list[str]:
    """Apaga o conteúdo e o thumb filho. -> uids apagados (para limpar o storage depois do COMMIT)."""
    try:
        targets = _lock_targets(session, principal, uid)
        ids = {c.id for c in targets}
        uids = [c.uid for c in targets]
        session.scalars(select(Job).where(Job.content_id.in_(ids)).with_for_update()).all()
        pubs = _publications(session, ids)
        _check_publications(pubs, ids)
        _cancel_unconfirmed(pubs, ids)
        expire_content_generations(session, list(ids), datetime.now())  # antes do delete: content_id vai a NULL
        session.execute(delete(Content).where(Content.id.in_(ids)))
        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except OperationalError as e:
        session.rollback()
        if e.orig is not None and e.orig.args and e.orig.args[0] == MYSQL_DEADLOCK:
            raise HTTPException(409, MSG_DEADLOCK)
        log.exception("excluir conteúdo %s: falha de banco", uid)
        raise HTTPException(500, "Falha ao excluir conteúdo")
    except SQLAlchemyError:
        session.rollback()
        log.exception("excluir conteúdo %s: falha de banco", uid)
        raise HTTPException(500, "Falha ao excluir conteúdo")

    storage = LocalStorage()
    for u in uids:
        remove_dirs(storage, u)
    return uids
