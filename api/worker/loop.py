from datetime import datetime

from sqlalchemy.orm import Session

import app.brands.models  # noqa: F401  (metadata completo p/ FKs)
import app.users.models  # noqa: F401
from app.contents.models import Content, Scene
from app.contents.parent_ref import ParentNotReady
from app.contents.status import refresh_status
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES, ready_jobs
from worker.executors import execute
from worker.publications import tick
from worker.storage import LocalStorage
from worker.studio import StudioError


def claim(session: Session, content_id: int | None = None) -> Job | None:
    """Pega o 1º job pronto: pending -> running, attempts+1, commit."""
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


def run_one(session: Session, storage: LocalStorage | None = None, content_id: int | None = None) -> bool:
    job = claim(session, content_id)
    if job is None:
        return False
    storage = storage or LocalStorage()
    job_id, content_id = job.id, job.content_id
    content = session.get(Content, content_id)
    scene = session.get(Scene, job.scene_id) if job.scene_id else None
    try:
        execute(session, job, content, scene, storage)
        job.status = "done"
        job.error = None
        job.finished_at = datetime.now()
    except ParentNotReady:  # thumb esperando o pai: volta a pending sem contar tentativa
        session.rollback()
        job = session.get(Job, job_id)
        job.status = "pending"
        job.attempts -= 1
        job.started_at = None
        content = session.get(Content, content_id)
    except Exception as e:  # noqa: BLE001
        session.rollback()
        job = session.get(Job, job_id)
        if isinstance(e, StudioError):
            job.error = str(e)  # "studio <cmd> exit <code>: <message>"
            if not e.retryable:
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
    return True


def drain(
    session: Session, storage: LocalStorage | None = None, max_jobs: int = 10_000, content_id: int | None = None
) -> int:
    n = 0
    while n < max_jobs and run_one(session, storage, content_id):
        n += 1
    return n


def step(session: Session, storage: LocalStorage | None = None) -> tuple[bool, bool]:
    """Uma volta do worker: no máximo um job e depois as publicações. -> (rodou job, enviou publicação)."""
    ran = run_one(session, storage)
    return ran, tick(session, storage)
