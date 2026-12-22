"""Preview de 3 quadros (contrato 2026-12-03-preview-3-frames.md). Marca `default`."""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.contents.catalogs import STUDIO_FPS
from app.contents.models import Content, Scene
from app.core.config import settings
from tests.helpers import auth, fixture
from worker import executors
from worker.executors import preview_times
from worker.loop import drain
from worker.storage import LocalStorage


def _r(duration_ms=10000, **transitions):
    return {"output": {"quality": "low"}, "scene": {"duration_ms": duration_ms},
            "settings": {"transitions": {"frames": 0, "out_frames": 0, **transitions}}}


def test_tempos_sem_bordas():
    assert preview_times(_r(), 0) == [1500, 5000, 8500]


def test_tempos_fora_das_bordas():
    t = preview_times(_r(2000, intro={"frames": 15}, outro={"frames": 12}), 0)
    assert t == [534, 1000, 1566]  # 16 quadros no início, 13 no fim
    assert preview_times(_r(2000, out_frames=15), 15) == [534, 1000, 1466]


@pytest.mark.parametrize("in_frames,out_frames", [(6, 0), (0, 6)])
def test_cena_curta_tres_iguais(in_frames, out_frames):
    assert preview_times(_r(200, out_frames=out_frames), in_frames) == [100, 100, 100]


def test_nunca_zero():
    assert min(preview_times(_r(100), 0)) > 0


def test_fps_espelha_o_studio():
    src = Path(__file__).resolve().parents[2] / "studio" / "studio" / "quality.py"
    if not src.exists():
        pytest.skip("studio ausente")
    node = next(n for n in ast.parse(src.read_text()).body
                if isinstance(n, ast.Assign) and n.targets[0].id == "QUALITY")
    assert STUDIO_FPS == {k: v["fps"] for k, v in ast.literal_eval(node.value).items()}


def test_executor_chama_frame_uma_vez(monkeypatch, tmp_path):
    calls = []

    def run(cmd, args, stdin=None):
        calls.append((cmd, args))
        return {"ok": True, "elapsed_ms": 30}

    monkeypatch.setattr(executors, "run_studio", run)
    monkeypatch.setattr(settings, "FAKE_STUDIO", False)
    monkeypatch.setattr(settings, "DEBUG_DUMP_INPUT", False)
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    prev = SimpleNamespace(resolved=_r(out_frames=60))
    scene = SimpleNamespace(position=2, resolved=_r())
    session = SimpleNamespace(scalar=lambda q: prev)
    executors.preview(session, None, SimpleNamespace(id=1, uid="abc"), scene, LocalStorage())
    base = "contents/abc/scenes/02"
    assert scene.preview_keys == [f"{base}/preview-start.png", f"{base}/preview.png", f"{base}/preview-end.png"]
    assert scene.preview_key == f"{base}/preview.png" and scene.preview_ms == 30
    assert [c for c, _ in calls] == ["frame"]  # uma chamada para os 3 instantes
    a = calls[0][1]
    assert [a[i + 1] for i, x in enumerate(a) if x == "--t-ms"] == ["2034", "5000", "8500"]  # 61 quadros no início
    outs = [a[i + 1] for i, x in enumerate(a) if x == "--out"]
    assert len(outs) == 3 and all(o.endswith(n) for o, (_, n) in zip(outs, executors.PREVIEW_FRAMES))
    assert a[a.index("--scale") + 1] == "0.5"


def test_preview_keys_no_status_e_redo(client, session, token, cstorage):
    body = {**fixture("short_scenes"), "preview": "approve"}
    uid = client.post("/contents", json=body, headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    drain(session, content_id=c.id)
    d = client.get(f"/contents/{uid}", headers=auth(token)).json()
    for s in d["scenes"]:
        base = f"contents/{uid}/scenes/{s['position']:02d}"
        assert s["preview_keys"] == [f"{base}/preview-start.png", f"{base}/preview.png", f"{base}/preview-end.png"]
        assert s["preview_key"] == s["preview_keys"][1]
        assert all((cstorage / k).is_file() for k in s["preview_keys"])

    r = client.put(f"/contents/{uid}/scenes/2", json={"force": True}, headers=auth(token))
    assert r.status_code == 200, r.text
    s2 = r.json()["scenes"][1]
    assert s2["preview_key"] is None and s2["preview_keys"] is None
    drain(session, content_id=c.id)
    assert len(client.get(f"/contents/{uid}", headers=auth(token)).json()["scenes"][1]["preview_keys"]) == 3


def test_linha_antiga_sem_preview_keys(client, session, token, cstorage):
    uid = client.post("/contents", json=fixture("short_scenes"), headers=auth(token)).json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    scene = session.scalar(select(Scene).where(Scene.content_id == c.id, Scene.position == 1))
    scene.preview_key = "contents/x/preview.png"
    session.flush()
    s = client.get(f"/contents/{uid}", headers=auth(token)).json()["scenes"]
    assert s[0]["preview_keys"] == ["contents/x/preview.png"] and s[1]["preview_keys"] is None
