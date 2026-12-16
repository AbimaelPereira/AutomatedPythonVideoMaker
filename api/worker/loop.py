import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.brands.models  # noqa: F401  (metadata completo p/ FKs)
import app.users.models  # noqa: F401
from app.contents.delete import remove_dirs
from app.contents.models import Content, Scene
from app.contents.parent_ref import ParentNotReady
from app.contents.status import refresh_status
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES, ready_jobs
from worker import generations as gen_worker
from worker.cleanup import tick as cleanup
from worker.disk import DiskSpaceError
from worker.executors import execute
from worker.publications import tick
from worker.storage import LocalStorage
from worker.studio import StudioError
from worker.youtube_metrics import tick as sync_metrics

log = logging.getLogger(__name__)

DEADLOCK_TRIES = 3
MYSQL_DEADLOCK = 1213


def _is_deadlock(e: OperationalError) -> bool:
    return e.orig is not None and bool(e.orig.args) and e.orig.args[0] == MYSQL_DEADLOCK


def _retry_deadlock(session: Session, fn: Callable):
    """Roda `fn`; deadlock do MySQL (1213) -> rollback e tenta de novo (até DEADLOCK_TRIES)."""
    for attempt in range(DEADLOCK_TRIES):
        try:
            return fn()
        except OperationalError as e:
            if not _is_deadlock(e) or attempt == DEADLOCK_TRIES - 1:
                raise
            session.rollback()


def claim(session: Session, content_id: int | None = None) -> Job | None:
    """Pega o 1º job pronto: pending -> running, attempts+1, commit. Deadlock do MySQL -> tenta de novo."""
    return _retry_deadlock(session, lambda: _claim_once(session, content_id))


def _claim_once(session: Session, content_id: int | None) -> Job | None:
    ready = ready_jobs(session, limit=1, content_id=content_id)
    if not ready:
        session.rollback()
        return None
    job = ready[0]
    job.status = "running"
    job.started_at = datetime.now()
    job.finished_at = None
    job.attempts += 1
    refresh_status(session, session.get(Content, job.content_id))
    session.commit()
    return job


def _uid(session: Session, content_id: int) -> str | None:
    return session.scalar(select(Content.uid).where(Content.id == content_id))


LOCK_TRIES = 3
_SEM_LOCK = object()  # `_com_retry` esgotou: erro de banco persistente (ex.: 1205 espera de lock)


def _com_retry(session: Session, fn: Callable):
    """Roda `fn`; 1205 (espera de lock esgotada) só afeta a instrução: tenta de novo na mesma transação
    (não descarta a escrita do executor). Deadlock (1213) desfaz a transação: sobe para `run_one`, que repete o job.
    Esgotado -> `_SEM_LOCK`: quem chama decide. O worker não cai por erro de banco."""
    for _ in range(LOCK_TRIES):
        try:
            return fn()
        except OperationalError as e:
            if _is_deadlock(e):
                raise
            log.warning("banco: %s; tentando de novo", e)
    return _SEM_LOCK


def _apagado(session: Session, content_id: int, uid: str | None, storage: LocalStorage) -> bool | None:
    """True: conteúdo apagado pelo DELETE /contents (rollback e pasta removida).
    False: existe e a linha está travada até o commit (pode gravar).
    None: não deu para checar (lock de banco persistente): não grava nem remove pasta."""

    def existe() -> bool:
        with session.no_autoflush:  # objetos do job podem estar obsoletos: não gravar antes de checar
            return session.scalar(select(Content.id).where(Content.id == content_id).with_for_update()) is not None

    r = _com_retry(session, existe)
    if r is _SEM_LOCK:
        session.rollback()
        log.error("conteúdo %s: não confirmei se foi apagado (lock de banco)", uid)
        return None
    if r:
        return False
    session.rollback()
    if uid is not None:
        remove_dirs(storage, uid)
    log.info("conteúdo %s apagado durante a execução: job descartado", uid)
    return True


def _devolver(session: Session, job_id: int) -> None:
    """Não deu para confirmar o conteúdo: o job `running` volta a `pending`, sem contar tentativa."""

    def volta() -> None:
        session.rollback()  # descarta a execução: o job vai rodar de novo
        job = session.get(Job, job_id, populate_existing=True)
        if job is not None and job.status == "running":
            job.status = "pending"
            job.started_at = None
            job.attempts = max(job.attempts - 1, 0)
        session.commit()

    if _com_retry(session, volta) is _SEM_LOCK:
        session.rollback()
        log.error("job %s: não devolvido a pending (lock de banco); fica running até a próxima partida", job_id)


def _pode_gravar(session: Session, job_id: int, content_id: int, uid: str | None, storage: LocalStorage) -> bool:
    """True se o conteúdo existe e está travado para a gravação. Senão trata (apagado ou sem checar) e False."""
    ap = _apagado(session, content_id, uid, storage)
    if ap is None:
        _devolver(session, job_id)
    return ap is False


def _execute_and_settle(session: Session, job_id: int, content_id: int, storage: LocalStorage) -> None:
    uid = _uid(session, content_id)
    if uid is None:  # apagado antes de começar: nada foi escrito
        return
    job = session.get(Job, job_id)
    if job is None:  # apagado junto com o conteúdo
        return
    content = session.get(Content, content_id)
    scene = session.get(Scene, job.scene_id) if job.scene_id else None
    try:
        execute(session, job, content, scene, storage)
        job.status = "done"
        job.error = None
        job.finished_at = datetime.now()
    except OperationalError as e:
        if _is_deadlock(e):
            raise  # run_one repete o job
        _fail(session, job_id, content_id, e, uid, storage)
        return
    except ParentNotReady:  # thumb esperando o pai: volta a pending sem contar tentativa
        session.rollback()
        if not _pode_gravar(session, job_id, content_id, uid, storage):
            return
        job = session.get(Job, job_id)
        job.status = "pending"
        job.attempts -= 1
        job.started_at = None
        content = session.get(Content, content_id)
    except Exception as e:  # noqa: BLE001
        _fail(session, job_id, content_id, e, uid, storage)
        return
    if not _pode_gravar(session, job_id, content_id, uid, storage):
        return
    refresh_status(session, content)
    session.commit()


def _fail(session: Session, job_id: int, content_id: int, e: Exception, uid: str | None,
          storage: LocalStorage) -> None:
    session.rollback()
    if not _pode_gravar(session, job_id, content_id, uid, storage):
        return
    job = session.get(Job, job_id)
    if isinstance(e, StudioError):
        job.error = str(e)  # "studio <cmd> exit <code>: <message>"
        if not e.retryable:
            job.attempts = MAX_RETRIES + 1
    elif isinstance(e, DiskSpaceError):
        job.error = str(e)  # sem retry: não adianta tentar de novo sem espaço
        job.attempts = MAX_RETRIES + 1
    else:
        job.error = f"{type(e).__name__}: {e}"
    if job.attempts <= MAX_RETRIES:
        job.status = "pending"  # retry automático
    else:
        job.status = "failed"
        job.finished_at = datetime.now()
    content = session.get(Content, content_id)
    refresh_status(session, content)
    session.commit()


def run_one(session: Session, storage: LocalStorage | None = None, content_id: int | None = None) -> bool:
    job = claim(session, content_id)
    if job is None:
        return False
    storage = storage or LocalStorage()
    job_id, content_id = job.id, job.content_id
    for attempt in range(DEADLOCK_TRIES):
        try:
            _execute_and_settle(session, job_id, content_id, storage)
            return True
        except OperationalError as e:
            if not _is_deadlock(e):
                raise
            session.rollback()  # job segue `running` no banco (claim já commitou): roda de novo
            if attempt == DEADLOCK_TRIES - 1:
                # esgotou: falha normal (retry ou failed), sem propagar
                _fail(session, job_id, content_id, e, _uid(session, content_id), storage)
    return True


def drain(
    session: Session, storage: LocalStorage | None = None, max_jobs: int = 10_000, content_id: int | None = None
) -> int:
    n = 0
    while n < max_jobs and run_one(session, storage, content_id):
        n += 1
    return n


def step(session: Session, storage: LocalStorage | None = None, publish: bool = True) -> tuple[bool, bool]:
    """Uma volta do worker: no máximo um job e, se `publish`, depois as publicações e as métricas do YouTube.
    -> (rodou job, enviou publicação ou processou métricas). Falha de métricas nunca derruba o render."""
    ran = run_one(session, storage)
    if not publish:
        return ran, False
    sent = tick(session, storage)
    try:
        synced = sync_metrics(session)
    except Exception:  # noqa: BLE001
        session.rollback()
        log.exception("métricas do YouTube: falha na volta")
        synced = False
    try:
        cleanup(session, storage)
    except Exception:  # noqa: BLE001
        session.rollback()
        log.exception("limpeza do storage: falha na volta")
    return ran, sent or synced


def serve(
    concurrency: int,
    session_factory,
    once: bool,
    interval: float,
    step_fn=step,
    storage: LocalStorage | None = None,
    gen_concurrency: int = 0,
) -> int:
    """N threads de jobs; cada uma abre sua sessão e repete step_fn; thread 0 faz tick. Retorna jobs executados.
    `gen_concurrency` threads extras rodam gerações IA avulsas (`worker/generations.py`).

    `once`: a thread sai na 1ª volta ociosa, desde que nenhuma outra esteja rodando um job
    (um job que termina pode liberar outros; a última thread a ficar ociosa esvazia a fila)."""
    counts = [0] * concurrency
    active = [0]  # threads dentro de step_fn
    lock = threading.Lock()
    stop = threading.Event()
    errors: list[BaseException] = []

    def loop(i: int) -> None:
        try:
            with session_factory() as session:
                while not stop.is_set():
                    with lock:
                        active[0] += 1
                    try:
                        ran, published = step_fn(session, storage, i == 0)
                    finally:
                        with lock:
                            active[0] -= 1
                    counts[i] += int(ran)
                    if ran or published:
                        continue
                    if once:
                        with lock:
                            others = active[0]
                        if others == 0:
                            break
                    stop.wait(interval)
        except BaseException as e:  # noqa: BLE001  (re-lançado na thread principal)
            errors.append(e)
            stop.set()

    def gen_loop() -> None:
        try:
            with session_factory() as session:
                while not stop.is_set():
                    with lock:
                        active[0] += 1
                    try:
                        ran = gen_worker.run_one(session, storage)
                    finally:
                        with lock:
                            active[0] -= 1
                    if ran:
                        continue
                    if once:
                        with lock:
                            others = active[0]
                        if others == 0:
                            break
                    stop.wait(interval)
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
            stop.set()

    threads = [threading.Thread(target=loop, args=(i,), name=f"worker-{i}") for i in range(concurrency)]
    threads += [threading.Thread(target=gen_loop, name=f"gen-{j}") for j in range(gen_concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    return sum(counts)
