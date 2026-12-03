"""Plano de jobs de um conteúdo, dependências e refazer cena (docs/reestruturacao.md, "Jobs do conteúdo")."""

from collections import defaultdict

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.contents import parent_ref
from app.contents.models import Content, Scene
from app.contents.prepare import transition_frames
from app.jobs.models import Job

VIDEO_STEPS = ["prepare", "preview", "render_video", "render_transition", "render_audio", "concat_video", "mux"]
IMAGE_STEPS = ["prepare", "render_image"]
SCENE_TYPES = {"prepare", "preview", "render_video", "render_transition", "render_image"}
CONTENT_TYPES = {"render_audio", "concat_video", "mux"}

# type -> o que precisa estar `done` antes (regra em código, sem coluna)
# Fora da tabela: o `prepare` de uma thumb com referência também espera o `resolved` das cenas do pai.
DEPENDENCIES = {
    "preview": "prepare da mesma cena",
    "render_video": "prepare da mesma cena (preview_mode=approve: + preview done e approved_at da cena)",
    "render_image": "prepare da mesma cena",
    "render_transition": "render_video das cenas N e N+1 (scene_id = N)",
    "render_audio": "todos os prepare",
    "concat_video": "todos os render_video e todos os render_transition",
    "mux": "concat_video e render_audio",
}

MAX_RETRIES = 2  # tentativas automáticas além da primeira


def build_plan(content: Content, scenes: list[Scene]) -> list[Job]:
    """Jobs `pending` do conteúdo inteiro (ainda não persistidos), na ordem de execução."""
    jobs: list[Job] = []

    def add(type_: str, scene: Scene | None = None) -> None:
        jobs.append(Job(content_id=content.id, scene_id=scene.id if scene else None, type=type_, status="pending"))

    for s in scenes:
        add("prepare", s)
    if content.type == "image":
        for s in scenes:
            add("render_image", s)
        return jobs
    if content.preview_mode != "none":
        for s in scenes:
            add("preview", s)
    for s in scenes:
        add("render_video", s)
    if transition_frames(content.settings or {}) > 0:  # T > 0: uma emenda por par (N, N+1), independe do type
        for s in scenes[:-1]:
            add("render_transition", s)
    add("render_audio")
    add("concat_video")
    add("mux")
    return jobs


def current_jobs(session: Session, content_id: int) -> list[Job]:
    """Jobs vigentes (sem os substituídos)."""
    return list(
        session.scalars(
            select(Job).where(Job.content_id == content_id, Job.superseded_by.is_(None), Job.status != "superseded")
            .order_by(Job.id)
        )
    )


def is_ready(job: Job, jobs: list[Job], content: Content | None = None, scene: Scene | None = None,
             positions: dict[int, int] | None = None) -> bool:
    def done(pred) -> bool:
        return all(j.status == "done" for j in jobs if pred(j))

    t = job.type
    if t == "render_video" and content is not None and content.preview_mode == "approve":
        if scene is None or scene.approved_at is None:
            return False
        return done(lambda j: j.type in ("prepare", "preview") and j.scene_id == job.scene_id)
    if t == "prepare" and job.scene_id is not None and scene is not None:
        # anti-repetição de directory depende da ordem: prepare N só após os das cenas com position < N
        pos = positions or {}
        return done(lambda j: j.type == "prepare" and j.scene_id is not None
                    and pos.get(j.scene_id, scene.position) < scene.position)
    if t in ("preview", "render_video", "render_image"):
        return done(lambda j: j.type == "prepare" and j.scene_id == job.scene_id)
    if t == "render_transition":
        pos = positions or {}
        left = pos.get(job.scene_id)
        pair = {i for i, p in pos.items() if left is not None and p in (left, left + 1)}
        return done(lambda j: j.type == "render_video" and (j.scene_id in pair if pair else True))
    if t == "render_audio":
        return done(lambda j: j.type == "prepare")
    if t == "concat_video":
        return done(lambda j: j.type in ("render_video", "render_transition"))
    if t == "mux":
        return done(lambda j: j.type in ("concat_video", "render_audio"))
    return True  # prepare


def ready_jobs(session: Session, limit: int | None = None, content_id: int | None = None) -> list[Job]:
    """Jobs `pending` com dependências prontas, na ordem do id. Trava as linhas (SKIP LOCKED)."""
    q = select(Job).where(Job.status == "pending", Job.superseded_by.is_(None))
    if content_id is not None:
        q = q.where(Job.content_id == content_id)
    pending = list(session.scalars(q.order_by(Job.id).with_for_update(skip_locked=True)))
    cache: dict[int, list[Job]] = defaultdict(list)
    pos_cache: dict[int, dict[int, int]] = {}
    out = []
    for j in pending:
        if j.content_id not in cache:
            cache[j.content_id] = current_jobs(session, j.content_id)
        if j.content_id not in pos_cache:
            pos_cache[j.content_id] = dict(
                session.execute(select(Scene.id, Scene.position).where(Scene.content_id == j.content_id)).all())
        scene = session.get(Scene, j.scene_id) if j.scene_id else None
        content = session.get(Content, j.content_id)
        if j.type == "prepare" and content.parent_id is not None and not parent_ref.is_ready(session, content, scene):
            continue  # thumb espera o material do pai
        if is_ready(j, cache[j.content_id], content, scene, pos_cache[j.content_id]):
            out.append(j)
            if limit and len(out) >= limit:
                break
    return out


class SceneBusy(Exception):
    """Algum job a refazer está `running`."""


def replan_scene(session: Session, content: Content, scene: Scene) -> list[Job]:
    """Refazer cena: cria jobs novos (cena + dependentes do conteúdo) e marca os antigos
    `superseded` com `superseded_by` = job novo. Levanta SceneBusy se algum está `running`."""
    # emendas vizinhas: a de N-1 (N-1 -> N) e a de N (N -> N+1); scene_id da emenda = cena da esquerda
    prev_id = session.scalar(
        select(Scene.id).where(Scene.content_id == content.id, Scene.position == scene.position - 1))
    old = [
        j for j in current_jobs(session, content.id)
        if (j.scene_id == scene.id and j.type in SCENE_TYPES)
        or (j.type == "render_transition" and j.scene_id == prev_id and prev_id is not None)
        or (j.scene_id is None and j.type in CONTENT_TYPES)
    ]
    if any(j.status == "running" for j in old):
        raise SceneBusy
    new_jobs = []
    for j in old:
        n = Job(content_id=content.id, scene_id=j.scene_id, type=j.type, status="pending")
        session.add(n)
        new_jobs.append((j, n))
    session.flush()
    for j, n in new_jobs:
        session.execute(update(Job).where(Job.id == j.id).values(status="superseded", superseded_by=n.id))
        session.refresh(j)
    return [n for _, n in new_jobs]
