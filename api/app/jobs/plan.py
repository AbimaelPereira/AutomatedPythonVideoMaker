"""Plano de jobs de um conteúdo, dependências e refazer cena."""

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

    # intercalado por cena: o preview/render da cena i sai logo após o prepare dela (o worker pega na ordem do id);
    # o prepare segue sequencial (anti-repetição de directory exige prepare de posição menor antes: `is_ready`)
    preview = content.type == "video" and content.preview_mode != "none"
    for s in scenes:
        add("prepare", s)
        if content.type == "image":
            add("render_image", s)
            continue
        if preview:
            add("preview", s)
        add("render_video", s)
    if content.type == "image":
        return jobs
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
    """Algum job a substituir está `running`."""


def scene_types(content: Content, keep_prepare: bool = False) -> list[str]:
    """Jobs por cena no plano (mesma regra de `build_plan`)."""
    if content.type == "image":
        types = ["prepare", "render_image"]
    else:
        types = ["prepare", *(["preview"] if content.preview_mode != "none" else []), "render_video"]
    return [t for t in types if not (keep_prepare and t == "prepare")]


def _retire(session: Session, old: list[Job], new: dict[tuple[int | None, str], Job]) -> None:
    """Marca os jobs antigos `superseded`, apontando para o novo de mesma (cena, tipo) quando existir."""
    for j in old:
        n = new.get((j.scene_id, j.type))
        session.execute(update(Job).where(Job.id == j.id).values(status="superseded",
                                                                 superseded_by=n.id if n else None))
        session.refresh(j)


def _ordered_scenes(session: Session, content_id: int) -> list[Scene]:
    return list(session.scalars(select(Scene).where(Scene.content_id == content_id).order_by(Scene.position)))


def replan_scenes(
    session: Session,
    content: Content,
    scenes: list[Scene],
    *,
    keep_prepare: set[int] | frozenset[int] = frozenset(),
    removed: bool = False,
    old_right: dict[int, int | None] | None = None,
) -> list[Job]:
    """Replaneja `scenes` (position final, já gravada): substitui os jobs vigentes delas, as emendas afetadas e,
    se houver cena replanejada ou removida (`removed`), os jobs do conteúdo (`render_audio`, `concat_video`, `mux`).

    - `keep_prepare`: cenas cujo `prepare` continua (mudança só de preview; resolved mantido).
    - `old_right`: próxima cena (id) de cada cena antes da mudança; emenda da cena é refeita se o vizinho mudou.
      None = ordem atual (sem mudança de ordem).
    Levanta SceneBusy se algum job substituído está `running` (nada é gravado)."""
    ids = {s.id for s in scenes}
    content_level = content.type == "video" and (bool(ids) or removed)
    ordered = _ordered_scenes(session, content.id)
    right = {s.id: ordered[i + 1].id if i + 1 < len(ordered) else None for i, s in enumerate(ordered)}
    old_right = right if old_right is None else old_right
    affected = {
        s.id for s in ordered
        if content.type == "video" and (s.id in ids or right[s.id] in ids or old_right.get(s.id) != right[s.id])
    }
    keep = set(keep_prepare)

    old = current_jobs(session, content.id)
    victims: dict[int, Job] = {}
    for j in old:
        if j.scene_id in ids and j.type in SCENE_TYPES and not (j.type == "prepare" and j.scene_id in keep):
            victims[j.id] = j
        elif j.type == "render_transition" and j.scene_id in affected:
            victims[j.id] = j
        elif j.scene_id is None and j.type in CONTENT_TYPES and content_level:
            victims[j.id] = j
    if any(j.status == "running" for j in victims.values()):
        raise SceneBusy

    new: dict[tuple[int | None, str], Job] = {}

    def make(scene_id: int | None, type_: str) -> None:
        n = Job(content_id=content.id, scene_id=scene_id, type=type_, status="pending")
        session.add(n)
        new[(scene_id, type_)] = n

    for s in scenes:
        for t in scene_types(content, keep_prepare=s.id in keep):
            make(s.id, t)
    if content.type == "video" and transition_frames(content.settings or {}) > 0:
        for s in ordered:
            if s.id in affected and right[s.id] is not None:
                make(s.id, "render_transition")
    if content_level:
        for t in ("render_audio", "concat_video", "mux"):
            make(None, t)
    session.flush()
    _retire(session, list(victims.values()), new)
    return list(new.values())


def replan_scene(session: Session, content: Content, scene: Scene) -> list[Job]:
    """Refazer uma cena (ordem inalterada): `replan_scenes` com R = {cena}."""
    return replan_scenes(session, content, [scene])


def replan_all(session: Session, content: Content) -> list[Job]:
    """Refazer o conteúdo inteiro: supersede todos os jobs vigentes e cria o `build_plan` de novo."""
    old = current_jobs(session, content.id)
    if any(j.status == "running" for j in old):
        raise SceneBusy
    new_jobs = build_plan(content, _ordered_scenes(session, content.id))
    session.add_all(new_jobs)
    session.flush()
    _retire(session, old, {(j.scene_id, j.type): j for j in new_jobs})
    return new_jobs
