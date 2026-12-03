"""Status derivados dos jobs vigentes (a coluna `status` é só cache gravado pelo worker)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contents.models import Chapter, Content, Scene
from app.contents.schemas import ContentStatus, Progress, SceneStatus, StepStatus
from app.jobs.models import Job
from app.jobs.plan import IMAGE_STEPS, VIDEO_STEPS, current_jobs
from app.publications import service as publications
from app.publications import state as publication_state

_STARTED = ("running", "done")


def step_status(jobs: list[Job]) -> str:
    if any(j.status == "failed" for j in jobs):
        return "failed"
    if all(j.status == "done" for j in jobs):
        return "done"
    if any(j.status == "running" for j in jobs) or any(j.status == "done" for j in jobs):
        return "running"
    return "pending"


def content_status(jobs: list[Job], awaiting_approval: bool = False) -> str:
    if not jobs:
        return "queued"
    if any(j.status == "failed" for j in jobs):
        return "failed"
    if awaiting_approval and not any(j.status == "running" for j in jobs):
        return "awaiting_approval"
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


def scene_status(jobs: list[Job], awaiting_approval: bool = False) -> str:
    """`jobs` = jobs vigentes da cena. `awaiting_approval` = conteúdo em modo approve e cena sem `approved_at`."""
    by = {j.type: j for j in jobs}
    if any(j.status == "failed" for j in jobs):
        return "failed"
    if awaiting_approval and "preview" in by and by["preview"].status == "done":
        render = by.get("render_video")
        if render is None or render.status == "pending":
            return "awaiting_approval"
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


def _awaiting(content: Content, scene: Scene) -> bool:
    return content.preview_mode == "approve" and scene.approved_at is None


def _content_awaiting(content: Content, scenes: list[Scene], jobs: list[Job]) -> bool:
    return any(
        scene_status([j for j in jobs if j.scene_id == s.id], _awaiting(content, s)) == "awaiting_approval"
        for s in scenes
    )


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
                status=scene_status(sj, _awaiting(content, s)),
                approved_at=s.approved_at.isoformat() if s.approved_at else None,
                preview_key=s.preview_key,
                preview_keys=s.preview_keys or ([s.preview_key] if s.preview_key else None),
                output_key=s.output_key,
                error=_first_error(sj),
                **extra,
            )
        )
    return ContentStatus(
        uid=content.uid,
        type=content.type,
        title=content.title,
        status=content_status(jobs, _content_awaiting(content, scenes, jobs)),
        preview_mode=content.preview_mode,
        progress=Progress(done=sum(j.status == "done" for j in jobs), total=len(jobs)),
        steps=steps,
        scenes=scene_out,
        video_key=content.video_key,
        audio_key=content.audio_key,
        output_key=content.output_key,
        error=_first_error(jobs),
        parent_uid=session.scalar(select(Content.uid).where(Content.id == content.parent_id))
        if content.parent_id else None,
        children=list(session.scalars(select(Content.uid).where(Content.parent_id == content.id).order_by(Content.id))),
        publications=publications.summaries(session, content.id),
    )


def refresh_status(session: Session, content: Content) -> None:
    """Grava os status derivados nas colunas (cache)."""
    jobs = current_jobs(session, content.id)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == content.id)))
    for s in scenes:
        sj = [j for j in jobs if j.scene_id == s.id]
        s.status = scene_status(sj, _awaiting(content, s))
        s.error = _first_error(sj)
    content.status = content_status(jobs, _content_awaiting(content, scenes, jobs))
    content.error = _first_error(jobs)
    session.flush()
    publication_state.sync_content(session, content.id)
