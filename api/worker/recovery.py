"""Recuperação de jobs órfãos: `running` que sobrou de um worker que caiu (kill, reboot, OOM).

Chamada só na entrada do processo (`python -m worker`), antes das threads, e NUNCA dentro de
`serve`/`step` (os testes usam o mesmo banco do worker real). `app_jobs` não tem coluna de dono
nem heartbeat, então o critério é "todo `running` na partida": vale um único processo de worker
por banco (systemd). `claim` marca `attempts+1` ao pegar o job, então o órfão já conta a tentativa
que caiu; `attempts > MAX_RETRIES` = sem retentativa, igual ao `_fail` do loop."""

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.models import Content
from app.contents.status import refresh_status
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recovered:
    job_id: int
    content_id: int
    type: str
    attempts: int
    failed: bool  # True = estourou o limite (virou failed); False = voltou a pending


def recover_orphans(session: Session, content_id: int | None = None) -> list[Recovered]:
    """`running` -> `pending` (limpa started_at/finished_at, como o claim espera) ou `failed` se
    `attempts > MAX_RETRIES`. Recalcula status de cena/conteúdo. `content_id` filtra (uso em teste)."""
    q = select(Job).where(Job.status == "running")
    if content_id is not None:
        q = q.where(Job.content_id == content_id)
    orphans = list(session.scalars(q.order_by(Job.id)))
    if not orphans:
        return []

    out: list[Recovered] = []
    contents: dict[int, Content] = {}
    for job in orphans:
        base = f"worker interrompido durante a execução (tentativa {job.attempts})"
        failed = job.attempts > MAX_RETRIES
        if failed:
            job.status = "failed"
            job.error = f"{base}; limite de {MAX_RETRIES} retentativas atingido"
            job.finished_at = datetime.now()
        else:
            job.status = "pending"
            job.error = base
            job.started_at = None
            job.finished_at = None
        if job.content_id not in contents:
            contents[job.content_id] = session.get(Content, job.content_id)
        out.append(Recovered(job.id, job.content_id, job.type, job.attempts, failed))

    for content in contents.values():
        refresh_status(session, content)
    session.commit()

    voltaram = [r for r in out if not r.failed]
    falharam = [r for r in out if r.failed]
    log.warning(
        "jobs órfãos na partida: %d voltaram a pending %s; %d marcados failed (limite) %s",
        len(voltaram), _resumo(voltaram), len(falharam), _resumo(falharam),
    )
    return out


def _resumo(rs: list[Recovered]) -> str:
    return "[" + ", ".join(f"job {r.job_id} ({r.type}, content {r.content_id})" for r in rs) + "]"
