"""Executores. `prepare` é real (geradores); render chama a CLI do studio (`worker/studio.py`).
`FAKE_STUDIO=1` grava marcadores no lugar do render."""

import json
import math
import os
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.catalogs import STUDIO_FPS
from app.contents.models import Content, Scene
from app.contents.prepare import prepare_scene
from app.core.config import settings
from app.jobs.models import Job
from worker.disk import ensure_free, need_files_bytes, need_render_bytes
from worker.storage import LocalStorage
from worker.studio import run_studio


def _fake(storage: LocalStorage, key: str, job: Job) -> str:
    return storage.put(key, f"FAKE {job.type} {job.id}".encode())


def _scene_dir(content: Content, scene: Scene) -> str:
    return f"contents/{content.uid}/scenes/{scene.position:02d}"


def prepare(session: Session, job: Job, content: Content, scene: Scene, storage: LocalStorage) -> None:
    """Prepare real: gera materiais, valida o `resolved` e só então grava no banco (sem `resolved` parcial)."""
    resolved = prepare_scene(session, content, scene, storage)
    scene.resolved = resolved


def _studio_args(storage: LocalStorage, out_key: str) -> list[str]:
    return ["--storage-root", str(storage.root), "--out", str(storage.path(out_key)), "--input", "-"]


def _studio(storage: LocalStorage, content: Content, cmd: str, out_key: str, data: dict, name: str,
            extra: list[str] | None = None) -> dict:
    """Chama o studio com a entrada por stdin; `DEBUG_DUMP_INPUT=1` guarda cópia em `storage/_debug/`."""
    if settings.DEBUG_DUMP_INPUT:
        dump = storage.root / "_debug" / content.uid / f"{cmd}-{name}.json"
        dump.parent.mkdir(parents=True, exist_ok=True)
        dump.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return run_studio(cmd, _studio_args(storage, out_key) + (extra or []), stdin=data)


def _scene_frame(storage, content, scene, out_key: str, scale: float | None, t_ms: int | None = None) -> int:
    extra = ["--scale", str(scale)] if scale else []
    if t_ms is not None:
        extra += ["--t-ms", str(t_ms)]
    return _studio(storage, content, "frame", out_key, scene.resolved, f"{scene.position:02d}", extra)["elapsed_ms"]


# início, meio e fim: fração da duração e nome do PNG (o do meio é o `preview_key`)
PREVIEW_FRAMES = ((0.15, "preview-start.png"), (0.50, "preview.png"), (0.85, "preview-end.png"))


def preview_times(resolved: dict, in_frames: int) -> list[int]:
    """Instantes (ms) dos 3 PNGs do preview, fora das faixas de intro/outro/emenda (+1 quadro de margem).
    Cena curta demais para as reservas: os 3 no meio. `in_frames` = `out_frames` da cena anterior."""
    duration = resolved["scene"]["duration_ms"]
    frame_ms = 1000 / STUDIO_FPS[resolved["output"]["quality"]]
    tr = (resolved.get("settings") or {}).get("transitions") or {}
    head = max(int((tr.get("intro") or {}).get("frames") or 0), in_frames) + 1
    tail = max(int((tr.get("outro") or {}).get("frames") or 0), int(tr.get("out_frames") or 0)) + 1
    lo, hi = math.ceil(head * frame_ms), math.floor(duration - tail * frame_ms)
    if lo > hi:
        return [duration // 2] * len(PREVIEW_FRAMES)
    return [min(max(round(p * duration), lo), hi) for p, _ in PREVIEW_FRAMES]


def _scene_frames(storage, content, scene, keys: list[str], times: list[int], scale: float) -> int:
    """Uma chamada `studio frame` com N `--t-ms` + N `--out` (mesma ordem): devolve `elapsed_ms`."""
    extra = ["--scale", str(scale)]
    for t in times:
        extra += ["--t-ms", str(t)]
    for key in keys[1:]:
        extra += ["--out", str(storage.path(key))]
    return _studio(storage, content, "frame", keys[0], scene.resolved, f"{scene.position:02d}", extra)["elapsed_ms"]


def preview(session, job, content, scene, storage) -> None:
    keys = [f"{_scene_dir(content, scene)}/{name}" for _, name in PREVIEW_FRAMES]
    if settings.FAKE_STUDIO:
        for key in keys:
            _fake(storage, key, job)
        elapsed = 1
    else:
        prev = session.scalar(
            select(Scene).where(Scene.content_id == content.id, Scene.position == scene.position - 1))
        times = preview_times(scene.resolved, _out_frames(prev) if prev else 0)
        elapsed = _scene_frames(storage, content, scene, keys, times, 0.5)
    scene.preview_keys = keys
    scene.preview_key = keys[1]
    scene.preview_ms = elapsed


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
    ensure_free(storage.root, need_render_bytes(scene.resolved))
    if settings.FAKE_STUDIO:
        scene.output_key = _fake(storage, key, job)
        scene.render_ms = 1
        return
    extra = ["--transition-frames", str(_t_frames(scene))] if _t_frames(scene) > 0 else None
    out = _studio(storage, content, "render-scene", key, scene.resolved, f"{scene.position:02d}", extra)
    scene.render_ms = out["elapsed_ms"]
    scene.output_key = key


def render_transition(session, job, content, scene, storage) -> None:
    """Emenda entre `scene` (N) e N+1. Par com `out_frames == 0` (type none): done sem arquivo."""
    nxt = session.scalar(select(Scene).where(Scene.content_id == content.id, Scene.position == scene.position + 1))
    if nxt is None or _out_frames(scene) == 0:
        return
    key = _transition_key(content, scene, nxt)
    ensure_free(storage.root, need_render_bytes(scene.resolved))  # duração da emenda ~ da cena A
    if settings.FAKE_STUDIO:
        _fake(storage, key, job)
        return
    for s in (scene, nxt):
        if not s.output_key:
            raise RuntimeError(f"cena {s.position} sem output_key")
    manifest = {
        "version": 1, "type": _tr(scene)["type"], "frames": _t_frames(scene),
        "flash_frames": int(_tr(scene).get("flash_frames") or 0),  # da cena A (nível do conteúdo)
        "quality": (content.settings or {}).get("output", {}).get("quality", "medium"),
        "a": {"position": scene.position, "key": scene.output_key},
        "b": {"position": nxt.position, "key": nxt.output_key},
    }
    _studio(storage, content, "render-transition", key, manifest, f"{scene.position:02d}-{nxt.position:02d}")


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
    _studio(storage, content, "render-audio", key, manifest, "timeline")
    content.audio_key = key


def concat_video(session, job, content, scene, storage) -> None:
    key = f"contents/{content.uid}/video.mp4"
    scenes = _scenes(session, content)
    inputs = [storage.path(s.output_key) for s in scenes if s.output_key]
    inputs += [storage.path(_transition_key(content, a, b)) for a, b in zip(scenes, scenes[1:]) if _out_frames(a) > 0]
    ensure_free(storage.root, need_files_bytes(inputs))
    if settings.FAKE_STUDIO:
        content.video_key = _fake(storage, key, job)
        return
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
    _studio(storage, content, "concat", key, manifest, "concat")
    content.video_key = key


def mux(session, job, content, scene, storage) -> None:
    key = f"contents/{content.uid}/output.mp4"
    keys = [k for k in (content.video_key, content.audio_key) if k]
    ensure_free(storage.root, need_files_bytes([storage.path(k) for k in keys]))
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
