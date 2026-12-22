"""Worker x CLI do studio: mapa de códigos (binário falso) e E2E real (marcador `studio`)."""

import json
import shlex
import shutil
import subprocess
import sys

import pytest
from sqlalchemy import select

from app.contents.models import Content, Scene
from app.core.config import settings
from app.jobs.models import Job
from app.jobs.plan import MAX_RETRIES
from tests.helpers import auth, fixture
from worker.loop import drain
from worker.studio import StudioError, run_studio, studio_argv

FAKE_BIN = """
import json, sys
cmd, code = sys.argv[1], {code}
open(__file__ + ".log", "a").write(cmd + "\\n")
if code:
    print(json.dumps({{"ok": False, "command": cmd, "code": code, "error": "x", "message": "boom"}}))
    sys.exit(code)
print(json.dumps({{"ok": True, "command": cmd, "out": "/x", "elapsed_ms": 7, "probe": {{}}}}))
"""


def _bin_with_code(tmp_path, code: int) -> str:
    w = tmp_path / f"fake_studio_{code}.py"
    w.write_text(FAKE_BIN.format(code=code))
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(w))}"


def test_run_studio_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_BIN", _bin_with_code(tmp_path, 0))
    assert run_studio("frame", ["--x"])["elapsed_ms"] == 7


ECHO_BIN = """
import json, sys
data = sys.stdin.read()
print(json.dumps({"ok": True, "command": sys.argv[1], "out": "/x", "elapsed_ms": len(data), "echo": json.loads(data)}))
"""


def test_run_studio_stdin(tmp_path, monkeypatch):
    w = tmp_path / "echo.py"
    w.write_text(ECHO_BIN)
    monkeypatch.setattr(settings, "STUDIO_BIN", f"{shlex.quote(sys.executable)} {shlex.quote(str(w))}")
    payload = {"a": "ção", "b": [1, 2]}
    assert run_studio("frame", ["--input", "-"], stdin=payload)["echo"] == payload


def test_debug_dump_input(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from worker import executors
    from worker.storage import LocalStorage

    monkeypatch.setattr(executors, "run_studio", lambda cmd, args, stdin=None: {"ok": True})
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    st = LocalStorage()
    c = SimpleNamespace(uid="abc")
    monkeypatch.setattr(settings, "DEBUG_DUMP_INPUT", False)
    executors._studio(st, c, "frame", "x.png", {"k": 1}, "01")
    assert not (tmp_path / "_debug").exists()
    monkeypatch.setattr(settings, "DEBUG_DUMP_INPUT", True)
    executors._studio(st, c, "frame", "x.png", {"k": 1}, "01")
    assert json.loads((tmp_path / "_debug" / "abc" / "frame-01.json").read_text()) == {"k": 1}


@pytest.mark.parametrize("code,retry", [(1, True), (2, False), (3, False), (4, True), (5, False)])
def test_run_studio_codigos(tmp_path, monkeypatch, code, retry):
    monkeypatch.setattr(settings, "STUDIO_BIN", _bin_with_code(tmp_path, code))
    with pytest.raises(StudioError) as e:
        run_studio("render-scene", [])
    assert str(e.value) == f"studio render-scene exit {code}: boom" and e.value.retryable is retry


def test_run_studio_binario_inexistente(monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_BIN", "/nao/existe/studio")
    with pytest.raises(StudioError) as e:
        run_studio("frame", [])
    assert e.value.code == 1 and e.value.retryable


def test_run_studio_timeout(tmp_path, monkeypatch):
    s = tmp_path / "slow.py"
    s.write_text("import time; time.sleep(30)")
    monkeypatch.setattr(settings, "STUDIO_BIN", f"{shlex.quote(sys.executable)} {shlex.quote(str(s))}")
    monkeypatch.setattr(settings, "STUDIO_TIMEOUT_S", 1)
    with pytest.raises(StudioError) as e:
        run_studio("frame", [])
    assert e.value.code == 4 and "timeout" in str(e.value)


def _drain_with_code(client, session, token, monkeypatch, tmp_path, code):
    uid = client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    monkeypatch.setattr(settings, "FAKE_STUDIO", False)
    monkeypatch.setattr(settings, "STUDIO_BIN", _bin_with_code(tmp_path, code))
    drain(session, content_id=c.id)
    return list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "failed")))


@pytest.mark.parametrize("code,no_retry", [(2, True), (3, True), (5, True), (4, False), (1, False)])
def test_job_falha_com_erro_do_studio(client, session, token, cstorage, monkeypatch, tmp_path, code, no_retry):
    """Códigos 2/3/5 falham na 1a tentativa; 1/4 usam o retry normal."""
    failed = _drain_with_code(client, session, token, monkeypatch, tmp_path, code)
    cmds = {"render_video": "render-scene", "render_audio": "render-audio"}
    assert {j.type for j in failed} >= {"render_video", "render_audio"}
    for j in failed:
        assert j.error == f"studio {cmds[j.type]} exit {code}: boom"
        assert j.attempts == MAX_RETRIES + 1
    runs = (tmp_path / f"fake_studio_{code}.py.log").read_text().split()
    n_scenes = len([j for j in failed if j.type == "render_video"])
    assert runs.count("render-scene") == n_scenes * (1 if no_retry else MAX_RETRIES + 1)


# ---------- E2E real ----------


def _have_studio() -> bool:
    return bool(
        shutil.which("ffmpeg") and shutil.which("ffprobe") and shutil.which(studio_argv()[0])
    )


def _wav(seconds: float = 2.0) -> bytes:
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-ar", "24000",
         "-ac", "1", "-f", "wav", "-"],
        capture_output=True, check=True,
    ).stdout


def _probe(path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout
    return json.loads(out)


@pytest.mark.studio
@pytest.mark.skipif(not _have_studio(), reason="studio/ffmpeg indisponível")
def test_e2e_duas_cenas_marca_default(client, session, token, cstorage, monkeypatch):
    from app.generators import tts

    monkeypatch.setattr(settings, "FAKE_STUDIO", False)
    wav = _wav()
    monkeypatch.setattr(tts, "_synth", lambda text, cfg, storage: (wav, "wav", None, None))
    body = {
        "title": "E2E studio",
        "type": "video",
        "preview": "auto",
        "output": {"ratio": "9:16", "quality": "low"},
        "settings": {
            "tts": {"provider": "edge", "voice": "pt-BR-AntonioNeural"},
            "background": {"visual": {"type": "color", "color": "#1B3A5C"}},
        },
        "scenes": [{"narration": "Primeira cena de teste."}, {"narration": "Segunda cena de teste."}],
    }
    r = client.post("/contents", json=body, headers=auth(token))
    assert r.status_code in (200, 201), r.text
    uid = r.json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    assert drain(session, content_id=c.id) == 9  # 2 prepare + 2 preview + 2 render_video + audio + concat + mux
    session.refresh(c)
    failed = list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "failed")))
    assert not failed, [j.error for j in failed]
    assert c.status == "rendered" and c.output_key == f"contents/{uid}/output.mp4"
    base = cstorage / "contents" / uid
    for rel in ["audio.m4a", "video.mp4", "output.mp4",
                "scenes/01/preview-start.png", "scenes/01/preview.png", "scenes/01/preview-end.png",
                "scenes/02/output.mp4"]:
        assert (base / rel).is_file(), rel
    for s in session.scalars(select(Scene).where(Scene.content_id == c.id)):
        assert s.preview_ms and s.render_ms and s.preview_key.endswith("preview.png")
        assert len(s.preview_keys) == 3 and s.preview_keys[1] == s.preview_key
    assert not [p for p in base.rglob("*.json") if "_cache" not in p.parts]  # cache do TTS: só em _cache/
    info = _probe(base / "output.mp4")
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert kinds["video"]["codec_name"] == "h264" and kinds["audio"]["codec_name"] == "aac"
    assert int(kinds["video"]["nb_read_frames"]) > 0
    assert abs(float(kinds["video"]["duration"]) - float(kinds["audio"]["duration"])) < 0.1


@pytest.mark.studio
@pytest.mark.skipif(not _have_studio(), reason="studio/ffmpeg indisponível")
def test_e2e_tres_cenas_duas_emendas(client, session, token, cstorage, monkeypatch):
    """Worker real: 3 cenas (duração explícita), emendas dissolve e wipeleft; duração = ΣN − 2T."""
    from app.generators import tts

    monkeypatch.setattr(settings, "FAKE_STUDIO", False)
    wav = _wav()
    monkeypatch.setattr(tts, "_synth", lambda text, cfg, storage: (wav, "wav", None, None))
    body = {
        "title": "E2E emendas",
        "type": "video",
        "preview": "none",
        "output": {"ratio": "9:16", "quality": "low"},
        "settings": {
            "tts": {"provider": "edge", "voice": "pt-BR-AntonioNeural"},
            "background": {"visual": {"type": "color", "color": "#1B3A5C"}},
            "transitions": {"type": "dissolve", "duration": 0.5,
                            "intro": {"type": "fade", "duration": 0.6, "color": "black"},
                            "outro": {"type": "fadewhite", "duration": 1.0, "color": "white"}},
        },
        "scenes": [
            {"duration": 3},
            {"duration": 3, "transitions": {"type": "wipeleft"}},
            {"duration": 2},
        ],
    }
    r = client.post("/contents", json=body, headers=auth(token))
    assert r.status_code in (200, 201), r.text
    uid = r.json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    assert drain(session, content_id=c.id) == 11  # 3 prepare + 3 render_video + 2 render_transition + audio + concat + mux
    session.refresh(c)
    failed = list(session.scalars(select(Job).where(Job.content_id == c.id, Job.status == "failed")))
    assert not failed, [j.error for j in failed]
    assert c.status == "rendered" and c.output_key == f"contents/{uid}/output.mp4"
    base = cstorage / "contents" / uid
    for rel in ["transitions/01-02.mp4", "transitions/02-03.mp4", "output.mp4"]:
        assert (base / rel).is_file(), rel
    t, ns = 15, [90, 90, 60]
    for rel in ["transitions/01-02.mp4", "transitions/02-03.mp4"]:
        assert int(_probe(base / rel)["streams"][0]["nb_read_frames"]) == t
    info = _probe(base / "output.mp4")
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert int(kinds["video"]["nb_read_frames"]) == sum(ns) - 2 * t  # 210
    assert abs(float(kinds["video"]["duration"]) - float(kinds["audio"]["duration"])) <= 1 / 30 + 1e-3
