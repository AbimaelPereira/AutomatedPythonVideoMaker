"""Gerações IA avulsas: uma volta = pega 1 `pending` (`origin='avulsa'`), chama o provedor, grava o resultado.

Roda em threads próprias (`GENERATIONS_CONCURRENCY`), separadas das de jobs de conteúdo. Falha do provedor
vira `failed` com `error`; erro de banco é logado e não derruba o worker."""

import logging

from sqlalchemy.orm import Session

from app.core.storage import LocalStorage
from app.generations import service

log = logging.getLogger(__name__)


def run_one(session: Session, storage: LocalStorage | None = None, generation_id: int | None = None) -> bool:
    """-> True se pegou uma geração (mesmo que tenha falhado); False se a fila está vazia."""
    job = service.claim_avulsa(session, generation_id)
    if job is None:
        return False
    storage = storage or LocalStorage()
    try:
        meta = service.call_provider(job, storage)
    except Exception as e:  # noqa: BLE001  (falha do provedor: registra e segue)
        log.warning("geração %s falhou: %s", job.uid, e)
        _settle(session, lambda: service.settle_failed(session, job.id, f"{type(e).__name__}: {e}"), job.uid)
        return True
    _settle(session, lambda: service.settle_done(session, job.id, meta, storage), job.uid)
    return True


def _settle(session: Session, fn, uid: str) -> None:
    try:
        fn()
    except Exception:  # noqa: BLE001
        session.rollback()
        log.exception("geração %s: falha ao gravar o resultado", uid)
