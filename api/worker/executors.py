"""Executores. `prepare` é real (geradores); render chama a CLI do studio (`worker/studio.py`).
`FAKE_STUDIO=1` grava marcadores no lugar do render."""

import json
import os
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.models import Content, Scene
from app.contents.prepare import prepare_scene, resolved_json
from app.core.config import settings
from app.jobs.models import Job
from worker.storage import LocalStorage
from worker.studio import run_studio


def _fake(storage: LocalStorage, key: str, job: Job) -> str:
    return storage.put(key, f"FAKE {job.type} {job.id}".encode())


def _scene_dir(content: Content, scene: Scene) -> str:
    return f"contents/{content.uid}/scenes/{scene.position:02d}"


def prepare(session: Session, job: Job, content: Content, scene: Scene, storage: LocalStorage) -> None:
    """Prepare real: gera materiais, valida o `resolved` e só então grava (sem `resolved` parcial)."""
    resolved = prepare_scene(session, content, scene, storage)
    storage.put(f"{_scene_dir(content, scene)}/resolved.json", resolved_json(resolved))
    scene.resolved = resolved


def _studio_args(storage: LocalStorage, out_key: str, input_path=None) -> list[str]:
    args = ["--storage-root", str(storage.root), "--out", str(storage.path(out_key))]
    return args + (["--input", str(input_path)] if input_path else [])


def _resolved_path(storage: LocalStorage, content: Content, scene: Scene):
    """`resolved.json` da cena (gravado no prepare); regrava a partir do banco se faltar."""
    key = f"{_scene_dir(content, scene)}/resolved.json"
    if not storage.exists(key):
        storage.put(key, resolved_json(scene.resolved))
    return storage.path(key)


def _scene_frame(storage, content, scene, out_key: str, scale: float | None) -> int:
    args = _studio_args(storage, out_key, _resolved_path(storage, content, scene))
    if scale:
        args += ["--scale", str(scale)]
    return run_studio("frame", args)["elapsed_ms"]


def preview(session, job, content, scene, storage) -> None:
    if settings.FAKE_STUDIO:
        scene.preview_key = _fake(storage, f"{_scene_dir(content, scene)}/preview.png", job)
        scene.preview_ms = 1
        return
    key = f"{_scene_dir(content, scene)}/preview.png"
    scene.preview_ms = _scene_frame(storage, content, scene, key, 0.5)  # t = meio da cena (default do studio)
    scene.preview_key = key


def _tr(scene: Scene) -> dict:
    return ((scene.resolved or {}).get("settings") or {}).get("transitions") or {}


def _t_frames(scene: Scene) -> int:
    return int(_tr(scene).get("frames") or 0)


def _out_frames(scene: Scene) -> int:
    return int(_tr(scene).get("out_frames") or 0)


def _transition_key(content: Content, a: Scene, b: Scene) -> str:
    return f"contents/{content.uid}/transitions/{a.position:02d}-{b.position:02d}.mp4"


def render_video(session, job, content, scene, storage) -> None:
    key = f"{_scene_dir(content, scene)}/output.mp4"
    if settings.FAKE_STUDIO:
        scene.output_key = _fake(storage, key, job)
        scene.render_ms = 1
        return
    args = _studio_args(storage, key, _resolved_path(storage, content, scene))
    if _t_frames(scene) > 0:
        args += ["--transition-frames", str(_t_frames(scene))]
    out = run_studio("render-scene", args)
    scene.render_ms = out["elapsed_ms"]
    scene.output_key = key


def render_transition(session, job, content, scene, storage) -> None:
    """Emenda entre `scene` (N) e N+1. Par com `out_frames == 0` (type none): done sem arquivo."""
    nxt = session.scalar(select(Scene).where(Scene.content_id == content.id, Scene.position == scene.position + 1))
    if nxt is None or _out_frames(scene) == 0:
        return
    key = _transition_key(content, scene, nxt)
    if settings.FAKE_STUDIO:
        _fake(storage, key, job)
        return
    for s in (scene, nxt):
        if not s.output_key:
            raise RuntimeError(f"cena {s.position} sem output_key")
    manifest = {
        "version": 1, "type": _tr(scene)["type"], "frames": _t_frames(scene),
        "quality": (content.settings or {}).get("output", {}).get("quality", "medium"),
        "a": {"position": scene.position, "key": scene.output_key},
        "b": {"position": nxt.position, "key": nxt.output_key},
    }
    jj = storage.put(key[:-4] + ".json", json.dumps(manifest, indent=1).encode())
    run_studio("render-transition", _studio_args(storage, key, storage.path(jj)))


def render_image(session, job, content, scene, storage) -> None:
    key = f"{_scene_dir(content, scene)}/output.png"
    if settings.FAKE_STUDIO:
        scene.output_key = _fake(storage, key, job)
        scene.render_ms = 1
    else:
        scene.render_ms = _scene_frame(storage, content, scene, key, None)
        scene.output_key = key
    if scene.position == 1:
        content.output_key = scene.output_key


def _scenes(session: Session, content: Content) -> list[Scene]:
    return list(session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)))


def render_audio(session, job, content, scene, storage) -> None:
    key = f"contents/{content.uid}/audio.m4a"
    if settings.FAKE_STUDIO:
        content.audio_key = _fake(storage, key, job)
        return
    scenes = _scenes(session, content)
    manifest = {
        "version": 1,
        "fps": 30,
        "overlap_frames": 0,
        "transitions": [{"after_position": s.position, "frames": _out_frames(s)} for s in scenes[:-1] if _out_frames(s) > 0],
        "scenes": [{"position": s.position, "resolved": s.resolved} for s in scenes],
    }
    tl = storage.put(f"contents/{content.uid}/timeline.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode())
    run_studio("render-audio", _studio_args(storage, key, storage.path(tl)))
    content.audio_key = key


def concat_video(session, job, content, scene, storage) -> None:
    key = f"contents/{content.uid}/video.mp4"
    if settings.FAKE_STUDIO:
        content.video_key = _fake(storage, key, job)
        return
    scenes = _scenes(session, content)
    missing = [s.position for s in scenes if not s.output_key]
    if missing:
        raise RuntimeError(f"cenas sem output_key: {missing}")
    if any(_t_frames(s) > 0 for s in scenes):
        manifest = {
            "version": 2,
            "scenes": [
                {"position": s.position, "key": s.output_key,
                 "head_frames": _out_frames(prev) if prev else 0, "tail_frames": _out_frames(s)}
                for prev, s in zip([None, *scenes], scenes)
            ],
            "transitions": [
                {"after_position": a.position, "key": _transition_key(content, a, b), "frames": _out_frames(a)}
                for a, b in zip(scenes, scenes[1:]) if _out_frames(a) > 0
            ],
        }
    else:
        manifest = {"version": 1, "overlap_frames": 0,
                    "scenes": [{"position": s.position, "key": s.output_key} for s in scenes]}
    cj = storage.put(f"contents/{content.uid}/concat.json", json.dumps(manifest, indent=1).encode())
    run_studio("concat", _studio_args(storage, key, storage.path(cj)))
    content.video_key = key


def mux(session, job, content, scene, storage) -> None:
    key = f"contents/{content.uid}/output.mp4"
    if settings.FAKE_STUDIO:
        content.output_key = _fake(storage, key, job)
        return
    run_studio(
        "mux",
        ["--video", str(storage.path(content.video_key)), "--audio", str(storage.path(content.audio_key)),
         "--out", str(storage.path(key))],
    )
    content.output_key = key


EXECUTORS: dict[str, Callable] = {
    "prepare": prepare,
    "preview": preview,
    "render_video": render_video,
    "render_transition": render_transition,
    "render_image": render_image,
    "render_audio": render_audio,
    "concat_video": concat_video,
    "mux": mux,
}


def execute(session: Session, job: Job, content: Content, scene: Scene | None, storage: LocalStorage) -> None:
    fail = {t.strip() for t in os.environ.get("FAKE_FAIL_JOB_TYPES", "").split(",") if t.strip()}
    if job.type in fail:
        raise RuntimeError(f"falha simulada em {job.type}")
    EXECUTORS[job.type](session, job, content, scene, storage)
