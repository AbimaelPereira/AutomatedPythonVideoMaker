"""Checagem de disco do worker (`worker/disk.py`) e falha cedo em render/concat/mux."""

import shutil
from collections import namedtuple

import pytest
from sqlalchemy import select

from app.contents.models import Content
from app.core.config import settings
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES
from tests.helpers import auth, fixture
from worker.disk import DiskSpaceError, ensure_free, need_files_bytes, need_render_bytes
from worker.loop import drain

Usage = namedtuple("Usage", "total used free")


def test_need_render_bytes_referencia():
    resolved = {"scene": {"duration_ms": 10_000}, "output": {"quality": "high", "width": 1080, "height": 1920}}
    assert need_render_bytes(resolved) == 37_500_000


def test_need_render_bytes_escala_com_area_e_qualidade():
    base = {"scene": {"duration_ms": 10_000}, "output": {"quality": "high", "width": 1080, "height": 1920}}
    small = {"scene": {"duration_ms": 10_000}, "output": {"quality": "low", "width": 540, "height": 960}}
    assert need_render_bytes(small) == 4_687_500  # 10 s, 10 Mbps, 1/4 da área, x1.5


def test_need_files_bytes_soma_com_margem(tmp_path):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b"x" * 100)
    b.write_bytes(b"y" * 200)
    assert need_files_bytes([a, b]) == 330
    assert need_files_bytes([a, tmp_path / "ausente.mp4"]) == 110


def test_ensure_free_pouco_espaco_levanta(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "WORKER_MIN_FREE_MB", 500)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(10**12, 0, 100 * 10**6))
    with pytest.raises(DiskSpaceError, match="sem espaço em disco: precisa ~37 MB"):
        ensure_free(tmp_path, 37_000_000)


def test_ensure_free_muito_espaco_passa(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "WORKER_MIN_FREE_MB", 500)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(10**12, 0, 10**12))
    ensure_free(tmp_path, 37_000_000)


def test_ensure_free_inclui_reserva_minima(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "WORKER_MIN_FREE_MB", 500)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(10**12, 0, 540 * 10**6))
    with pytest.raises(DiskSpaceError):
        ensure_free(tmp_path, 50_000_000)  # 50 MB + 500 MB de reserva > 540 MB livres


def test_drain_sem_espaco_falha_render_sem_chamar_studio(client, session, token, cstorage, monkeypatch):
    uid = client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(10**12, 10**12, 0))
    drain(session, content_id=c.id)

    render = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "render_video").order_by(Job.id))
    assert render.status == "failed"
    assert render.attempts == MAX_RETRIES + 1
    assert render.error.startswith("sem espaço em disco")
    assert not (cstorage / "contents" / uid / "scenes" / "01" / "output.mp4").exists()
    assert c.status == "failed"
