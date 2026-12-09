from sqlalchemy import select

from app.contents.models import Content
from app.contents.status import refresh_status
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES, ready_jobs
from tests.helpers import auth, fixture
from worker.recovery import recover_orphans


def _create(client, token):
    return client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]


def _content(session, uid):
    return session.scalar(select(Content).where(Content.uid == uid))


def _prepares(session, content_id):
    return list(session.scalars(
        select(Job).where(Job.content_id == content_id, Job.type == "prepare").order_by(Job.id)))


def _set_running(job, attempts, started=True):
    job.status = "running"
    job.attempts = attempts
    job.started_at = job.created_at if started else None  # qualquer datetime serve
    job.finished_at = None


def test_orfao_volta_a_pending_e_limpa_claim(client, session, token, cstorage):
    c = _content(session, _create(client, token))
    a = _prepares(session, c.id)[0]
    _set_running(a, attempts=1)
    refresh_status(session, c)  # como o worker grava ao pegar o job
    assert c.status == "preparing"

    rec = recover_orphans(session, content_id=c.id)

    assert [(r.job_id, r.failed) for r in rec] == [(a.id, False)]
    session.refresh(a)
    assert a.status == "pending" and a.started_at is None and a.finished_at is None
    assert a.attempts == 1 and "interrompido" in a.error
    assert ready_jobs(session, content_id=c.id)  # volta a ser pego pelo claim
    session.refresh(c)
    assert c.status == "queued"


def test_orfao_no_limite_vira_failed(client, session, token, cstorage):
    c = _content(session, _create(client, token))
    a = _prepares(session, c.id)[0]
    _set_running(a, attempts=MAX_RETRIES + 1)
    refresh_status(session, c)

    rec = recover_orphans(session, content_id=c.id)

    assert [(r.job_id, r.failed) for r in rec] == [(a.id, True)]
    session.refresh(a)
    assert a.status == "failed" and a.finished_at is not None
    assert "limite" in a.error and a.attempts == MAX_RETRIES + 1
    session.refresh(c)
    assert c.status == "failed" and "limite" in c.error


def test_nao_mexe_em_pending_nem_em_outro_conteudo(client, session, token, cstorage):
    c = _content(session, _create(client, token))
    outro = _content(session, _create(client, token))
    p = _prepares(session, c.id)[0]
    o = _prepares(session, outro.id)[0]
    _set_running(o, attempts=1)
    refresh_status(session, outro)

    assert recover_orphans(session, content_id=c.id) == []
    session.refresh(o)
    assert o.status == "running"  # fora do filtro: intocado
    session.refresh(p)
    assert p.status == "pending" and p.attempts == 0
