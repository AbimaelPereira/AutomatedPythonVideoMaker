"""Limpeza do storage (`worker/cleanup.py`)."""

import os
import time

import pytest

from app.core.config import settings
from app.contents.models import Content
from app.jobs.models import Job
from tests.helpers import default_brand
from worker.cleanup import purge

OLD = time.time() - 2 * 86400


@pytest.fixture(autouse=True)
def _age(monkeypatch):
    monkeypatch.setattr(settings, "CLEANUP_MAX_AGE_H", 24)


def _content(session, uid, parent_id=None):
    c = Content(uid=uid, brand_id=default_brand(session).id, title="t", type="video", request={},
                output_key=f"contents/{uid}/final.mp4", parent_id=parent_id)
    session.add(c)
    session.flush()
    return c


def _dir(root, uid, mtime):
    d = root / "contents" / uid
    (d / "scenes").mkdir(parents=True)
    f = d / "scenes" / "a.mp4"
    f.write_bytes(b"x")
    for p in (f, d / "scenes", d):
        os.utime(p, (mtime, mtime))
    return d


def test_apaga_vencido_e_zera_chaves(session, cstorage):
    c = _content(session, "01TESTCLEANUP0000000000001")
    d = _dir(cstorage, c.uid, OLD)
    assert purge(session) == [c.uid]
    assert not d.exists()
    session.refresh(c)
    assert c.output_key is None


def test_mantem_recente_orfao_vencido_some(session, cstorage):
    novo = _dir(cstorage, "01TESTCLEANUP0000000000002", time.time())
    orfao = _dir(cstorage, "01TESTCLEANUP0000000000003", OLD)
    purge(session)
    assert novo.exists() and not orfao.exists()


def test_pula_com_job_ativo_no_filho(session, cstorage):
    pai = _content(session, "01TESTCLEANUP0000000000004")
    filho = _content(session, "01TESTCLEANUP0000000000005", parent_id=pai.id)
    session.add(Job(content_id=filho.id, type="prepare", status="pending"))
    session.flush()
    d = _dir(cstorage, pai.uid, OLD)
    assert purge(session) == []
    assert d.exists()
