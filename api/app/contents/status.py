"""Status derivados dos jobs vigentes (a coluna `status` é só cache gravado pelo worker)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.models import Chapter, Content, Scene
from app.contents.schemas import ContentStatus, Progress, SceneStatus, StepStatus
from app.jobs.models import Job
from app.jobs.plan import IMAGE_STEPS, VIDEO_STEPS, current_jobs

_STARTED = ("running", "done")


def step_status(jobs: list[Job]) -> str:
    if any(j.status == "failed" for j in jobs):
        return "failed"
    if all(j.status == "done" for j in jobs):
        return "done"
    if any(j.status == "running" for j in jobs) or any(j.status == "done" for j in jobs):
        return "running"
    return "pending"


def content_status(jobs: list[Job]) -> str:
    if not jobs:
        return "queued"
    if any(j.status == "failed" for j in jobs):
        return "failed"
    if all(j.status == "done" for j in jobs):
        return "rendered"
    prepares = [j for j in jobs if j.type == "prepare"]
    if prepares and all(j.status == "done" for j in prepares):
        if any(j.type != "prepare" and j.status in _STARTED for j in jobs):
            return "rendering"
        return "prepared"
    if any(j.status in _STARTED for j in jobs):
        return "preparing"
    return "queued"


def scene_status(jobs: list[Job]) -> str:
    """`jobs` = jobs vigentes da cena."""
    by = {j.type: j for j in jobs}
    if any(j.status == "failed" for j in jobs):
        return "failed"
    render = by.get("render_video") or by.get("render_image")
    if render is not None and render.status == "done":
        return "rendered"
    if render is not None and render.status == "running":
        return "rendering"
    if "preview" in by and by["preview"].status == "done":
        return "previewed"
    if by.get("prepare") is not None and by["prepare"].status == "done":
        return "prepared"
    if by.get("prepare") is not None and by["prepare"].status == "running":
        return "preparing"
    return "pending"


def _first_error(jobs: list[Job]) -> str | None:
    return next((j.error for j in jobs if j.status == "failed"), None)


def build_status(session: Session, content: Content) -> ContentStatus:
    jobs = current_jobs(session, content.id)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)))
    chapter_pos = {
        c.id: c.position for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))
    }
    order = IMAGE_STEPS if content.type == "image" else VIDEO_STEPS
    steps = []
    for name in order:
        js = [j for j in jobs if j.type == name]
        if js:
            steps.append(StepStatus(step=name, status=step_status(js), done=sum(j.status == "done" for j in js), total=len(js)))
    scene_out = []
    for s in scenes:
        sj = [j for j in jobs if j.scene_id == s.id]
        extra = {j.type: j.status for j in sj}
        scene_out.append(
            SceneStatus(
                position=s.position,
                chapter=chapter_pos.get(s.chapter_id),
                status=scene_status(sj),
                preview_key=s.preview_key,
                output_key=s.output_key,
                error=_first_error(sj),
                **extra,
            )
        )
    return ContentStatus(
        uid=content.uid,
        type=content.type,
        title=content.title,
        status=content_status(jobs),
        progress=Progress(done=sum(j.status == "done" for j in jobs), total=len(jobs)),
        steps=steps,
        scenes=scene_out,
        video_key=content.video_key,
        audio_key=content.audio_key,
        output_key=content.output_key,
        error=_first_error(jobs),
    )


def refresh_status(session: Session, content: Content) -> None:
    """Grava os status derivados nas colunas (cache)."""
    jobs = current_jobs(session, content.id)
    for s in session.scalars(select(Scene).where(Scene.content_id == content.id)):
        sj = [j for j in jobs if j.scene_id == s.id]
        s.status = scene_status(sj)
        s.error = _first_error(sj)
    content.status = content_status(jobs)
    content.error = _first_error(jobs)
    session.flush()
