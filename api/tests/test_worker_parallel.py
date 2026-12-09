"""Worker paralelo (`worker.loop.serve`): threads com sessão própria, claim sem job repetido, deadlock."""

import threading
import time

import pymysql
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app.contents.models import Content
from app.core.config import settings
from app.core.db import SessionLocal
from app.jobs.models import Job
from app.jobs.plan import ready_jobs
from tests.helpers import auth, fixture, token_for
from worker import loop
from worker.loop import claim, run_one, serve
from worker.storage import LocalStorage


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_serve_threads_sessoes_distintas_e_tick_so_na_thread_0():
    sessions, publish_calls, lock = [], [], threading.Lock()
    budget = {"n": 9}

    def factory():
        s = FakeSession()
        with lock:
            sessions.append(s)
        return s

    def step_fn(session, storage, publish):
        with lock:
            if budget["n"] > 0:
                budget["n"] -= 1
                ran = True
            else:
                ran = False
            if publish:
                publish_calls.append(threading.current_thread().name)
        time.sleep(0.01)
        return ran, False

    total = serve(3, factory, once=True, interval=0.001, step_fn=step_fn)
    assert total == 9
    assert len({id(s) for s in sessions}) == 3
    assert publish_calls and set(publish_calls) == {"worker-0"}


def test_serve_once_so_sai_quando_ninguem_mais_roda():
    """Thread ociosa não sai enquanto outra roda job (o job pode liberar outros)."""
    budget = {"n": 3}
    lock = threading.Lock()
    long_job = {"done": False}

    def step_fn(session, storage, publish):
        if threading.current_thread().name == "worker-1":
            with lock:
                first = not long_job["done"]
                long_job["done"] = True
            if first:
                time.sleep(0.3)  # job longo na thread 1; thread 0 fica ociosa nesse meio tempo
                return True, False
            return False, False
        with lock:
            if budget["n"] > 0:
                budget["n"] -= 1
                return True, False
        return False, False

    assert serve(2, FakeSession, once=True, interval=0.001, step_fn=step_fn) == 4


def test_serve_propaga_erro_da_thread():
    def step_fn(session, storage, publish):
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        serve(2, FakeSession, once=True, interval=0.001, step_fn=step_fn)


def _create(client, token):
    return client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]


def test_claims_de_sessoes_diferentes_nao_repetem_job(committed, cstorage):
    tok, uids = committed
    uid = _commit_content(tok, uids)
    with SessionLocal() as s:
        cid = s.scalar(select(Content.id).where(Content.uid == uid))
    s1, s2 = SessionLocal(), SessionLocal()
    try:
        first = claim(s1, cid)
        first.status = "done"  # prepare N só fica pronto depois do N-1 (anti-repetição de directory)
        s1.commit()
        second = claim(s2, cid)
        assert first is not None and second is not None
        assert first.id != second.id
    finally:
        s1.close()
        s2.close()


@pytest.fixture
def committed(monkeypatch, cstorage):
    """Dados commitados de verdade (marca `default`), apagados no fim."""
    email = "worker-parallel@example.com"
    s = SessionLocal()
    tok = token_for(s, email=email)
    s.commit()
    uids: list[str] = []
    try:
        yield tok, uids
    finally:
        s.close()
        with SessionLocal() as c:
            for uid in uids:
                cid = c.execute(text("select id from app_contents where uid=:u"), {"u": uid}).scalar()
                if cid is not None:
                    c.execute(text("delete from app_jobs where content_id=:c"), {"c": cid})
                    c.execute(text("delete from app_content_scenes where content_id=:c"), {"c": cid})
                    c.execute(text("delete from app_content_chapters where content_id=:c"), {"c": cid})
                    c.execute(text("delete from app_contents where id=:c"), {"c": cid})
            uid_user = c.execute(text("select id from app_users where email=:e"), {"e": email}).scalar()
            if uid_user is not None:
                c.execute(text("delete from app_api_tokens where user_id=:u"), {"u": uid_user})
                c.execute(text("delete from app_brand_users where user_id=:u"), {"u": uid_user})
                c.execute(text("delete from app_users where id=:u"), {"u": uid_user})
            c.commit()


def _commit_content(tok, uids) -> str:
    """Cria o conteúdo pela API com commit de verdade (sessão própria); uid vai para a lista de limpeza."""
    from fastapi.testclient import TestClient

    from app.core.db import get_session
    from app.main import app

    with SessionLocal() as s:
        app.dependency_overrides[get_session] = lambda: s
        try:
            r = TestClient(app).post("/contents", json=fixture("short_scenes"), headers=auth(tok))
        finally:
            app.dependency_overrides.clear()
    assert r.status_code == 201, r.text
    uids.append(r.json()["uid"])
    return uids[-1]


def test_serve_com_3_threads_renderiza_e_mux_depois_dos_renders(committed, monkeypatch, cstorage):
    tok, uids = committed
    monkeypatch.setattr(settings, "FAKE_STUDIO", True)
    uid = _commit_content(tok, uids)
    with SessionLocal() as s:
        cid = s.scalar(select(Content.id).where(Content.uid == uid))

    def step_fn(session, storage, publish):  # só jobs deste conteúdo (não pegar jobs reais do banco)
        return run_one(session, storage, content_id=cid), False

    assert serve(3, SessionLocal, once=True, interval=0.01, step_fn=step_fn, storage=LocalStorage()) == 9
    with SessionLocal() as s:
        c = s.scalar(select(Content).where(Content.uid == uid))
        assert c.status == "rendered"
        jobs = list(s.scalars(select(Job).where(Job.content_id == c.id)))
        renders = [j for j in jobs if j.type == "render_video"]
        mux = next(j for j in jobs if j.type == "mux")
        assert len(renders) == 3
        assert all(j.status == "done" for j in jobs)
        assert all(j.attempts == 1 for j in jobs)  # nenhum job pego duas vezes
        assert mux.started_at >= max(j.finished_at for j in renders)


def test_deadlock_no_claim_tenta_de_novo(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token)
    c = session.scalar(select(Content).where(Content.uid == uid))
    real = loop.ready_jobs
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OperationalError("SELECT ...", {}, pymysql.err.OperationalError(1213, "Deadlock found"))
        return real(*a, **k)

    monkeypatch.setattr(loop, "ready_jobs", flaky)
    assert claim(session, c.id) is not None
    assert calls["n"] == 2


def test_deadlock_no_commit_final_roda_o_job_de_novo(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token)
    c = session.scalar(select(Content).where(Content.uid == uid))
    real_commit = session.commit
    calls = {"n": 0}

    def flaky_commit():
        calls["n"] += 1
        if calls["n"] == 2:  # 1º = claim; 2º = fim do job
            raise OperationalError("COMMIT", {}, pymysql.err.OperationalError(1213, "Deadlock found"))
        return real_commit()

    monkeypatch.setattr(session, "commit", flaky_commit)
    assert run_one(session, LocalStorage(), content_id=c.id) is True
    monkeypatch.undo()
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare").order_by(Job.id))
    assert job.status == "done" and job.attempts == 1


def test_deadlock_esgotado_devolve_job_sem_propagar(client, session, token, cstorage, monkeypatch):
    uid = _create(client, token)
    c = session.scalar(select(Content).where(Content.uid == uid))
    calls = {"n": 0}

    def always_deadlock(session_, job_id, content_id, storage):
        calls["n"] += 1
        raise OperationalError("COMMIT", {}, pymysql.err.OperationalError(1213, "Deadlock found"))

    monkeypatch.setattr(loop, "_execute_and_settle", always_deadlock)
    assert run_one(session, LocalStorage(), content_id=c.id) is True
    assert calls["n"] == loop.DEADLOCK_TRIES
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare").order_by(Job.id))
    assert job.status == "pending"  # 1 tentativa usada: volta a pending para retry normal
    assert job.attempts == 1 and job.error.startswith("OperationalError")
