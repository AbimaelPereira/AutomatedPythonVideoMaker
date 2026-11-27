"""Executores falsos: gravam um arquivo com marcador e preenchem as colunas, sem render real."""

import json
import os
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.contents.models import Chapter, Content, Scene
from app.contents.settings import deep_merge
from app.jobs.models import Job
from worker.storage import LocalStorage

FAKE_DURATION_MS = 3000


def _fake(storage: LocalStorage, key: str, job: Job) -> str:
    return storage.put(key, f"FAKE {job.type} {job.id}".encode())


def _scene_dir(content: Content, scene: Scene) -> str:
    return f"contents/{content.uid}/scenes/{scene.position:02d}"


def prepare(session: Session, job: Job, content: Content, scene: Scene, storage: LocalStorage) -> None:
    chapter = session.get(Chapter, scene.chapter_id) if scene.chapter_id else None
    content_settings = {k: v for k, v in (content.settings or {}).items() if k != "output"}
    final = deep_merge(content_settings, chapter.settings if chapter else None, scene.request)
    scene.resolved = {**final, "fake": True, "duration_ms": FAKE_DURATION_MS}
    storage.put(f"{_scene_dir(content, scene)}/resolved.json", json.dumps(scene.resolved, ensure_ascii=False).encode())


def preview(session, job, content, scene, storage) -> None:
    scene.preview_key = _fake(storage, f"{_scene_dir(content, scene)}/preview.png", job)
    scene.preview_ms = 1


def render_video(session, job, content, scene, storage) -> None:
    scene.output_key = _fake(storage, f"{_scene_dir(content, scene)}/output.mp4", job)
    scene.render_ms = 1


def render_image(session, job, content, scene, storage) -> None:
    scene.output_key = _fake(storage, f"{_scene_dir(content, scene)}/output.png", job)
    scene.render_ms = 1
    if scene.position == 1:
        content.output_key = scene.output_key


def render_audio(session, job, content, scene, storage) -> None:
    content.audio_key = _fake(storage, f"contents/{content.uid}/audio.m4a", job)


def concat_video(session, job, content, scene, storage) -> None:
    content.video_key = _fake(storage, f"contents/{content.uid}/video.mp4", job)


def mux(session, job, content, scene, storage) -> None:
    content.output_key = _fake(storage, f"contents/{content.uid}/output.mp4", job)


EXECUTORS: dict[str, Callable] = {
    "prepare": prepare,
    "preview": preview,
    "render_video": render_video,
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
