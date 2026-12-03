"""Limites de texto (contrato 2026-12-03-text-limits-layout-report.md). Marca `default`."""

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.contents.models import Content
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from app.core.config import settings
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES
from tests.helpers import auth, fixture
from tests.test_motion import _body, _scene_with
from tests.test_prepare import _run
from worker.loop import drain
from worker.studio import StudioError

LIMITS = {"max_lines": 2, "min_font_size": 40, "max_height": "30%"}
KEYS = tuple(LIMITS)

TEXT_BOX = {"type": "text_box", "text": "um texto"}
REVEAL = {"type": "text_reveal", "text": "um texto"}
COUNTER = {"type": "counter", "from": 0, "to": 10}


def _els(client, session, token, els):
    _, rows = _run(client, session, token, _body(_scene_with(els, narration=False)))
    r = rows[0].resolved
    ResolvedVideoScene.model_validate(r)
    return r["scene"]["visual_elements"]


def test_limites_chegam_no_resolved(client, session, token, cstorage):
    box, reveal, px, counter = _els(client, session, token, [
        {**TEXT_BOX, **LIMITS, "font_size": 64}, {**REVEAL, **LIMITS},
        {**TEXT_BOX, "max_height": 400}, {**COUNTER, "min_font_size": 40}])
    for el in (box, reveal):
        assert {k: el[k] for k in KEYS} == LIMITS
    assert px["max_height"] == 400 and "max_lines" not in px and "min_font_size" not in px
    assert counter["min_font_size"] == 40 and "max_lines" not in counter


def test_sem_limites_sem_chaves(client, session, token, cstorage):
    for el in _els(client, session, token, [TEXT_BOX, REVEAL, COUNTER]):
        assert not set(KEYS) & set(el)


@pytest.mark.parametrize("el", [
    {**TEXT_BOX, "max_lines": 0}, {**TEXT_BOX, "max_lines": 21}, {**TEXT_BOX, "min_font_size": 5},
    {**TEXT_BOX, "min_font_size": 501}, {**TEXT_BOX, "max_height": 0}, {**TEXT_BOX, "max_height": "120%"},
    {**TEXT_BOX, "font_size": 30, "min_font_size": 31}, {**REVEAL, "font_size": 30, "min_font_size": 31},
    {**COUNTER, "font_size": 30, "min_font_size": 31}, {**REVEAL, "max_lines": 21},
    {**COUNTER, "max_lines": 1}, {**COUNTER, "max_height": 100},
    {"type": "highlight", "color": "#FFE600", "max_lines": 1},
])
def test_limite_invalido_422(client, token, el):
    body = _body(_scene_with([el], narration=False))
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(body)
    assert client.post("/contents", json=body, headers=auth(token)).status_code == 422


def test_min_font_size_acima_da_fonte_herdada_falha_no_prepare(client, session, token, cstorage):
    c, _ = _run(client, session, token, _body(_scene_with([{**TEXT_BOX, "min_font_size": 500}], narration=False)))
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    assert job.status == "failed" and "min_font_size" in job.error


def test_text_overflow_falha_sem_retry(client, session, token, cstorage, monkeypatch):
    from worker import executors

    msg = "elemento 0 (text_box): não coube com min_font_size=40 (max_lines=1: 4 linhas)"

    def run(cmd, args, stdin=None):
        raise StudioError(cmd, 2, msg, "text_overflow")

    uid = client.post("/contents", json={**fixture("short_scenes"), "preview": "approve"},
                      headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    monkeypatch.setattr(executors, "run_studio", run)
    monkeypatch.setattr(settings, "FAKE_STUDIO", False)
    drain(session, content_id=c.id)
    jobs = list(session.scalars(select(Job).where(Job.content_id == c.id, Job.type == "preview")))
    assert jobs and all(j.status == "failed" and j.attempts == MAX_RETRIES + 1 for j in jobs)
    scene = client.get(f"/contents/{uid}", headers=auth(token)).json()["scenes"][0]
    assert scene["error"] == f"studio frame exit 2: text_overflow: {msg}"
